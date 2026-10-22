"""Photo de profil : validation stricte du contenu, recadrage, suppression des métadonnées, URL signée, cache,
cloisonnement, RGPD (export, effacement) et micro-migration de la colonne."""
from __future__ import annotations

import base64
import uuid
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main as app_main
from app.core.avatars import AvatarError, avatar_key, process_avatar
from app.core.storage import get_storage
from app.db_models import UserORM


# ---------- fabrique d'images ----------

def _png(w=400, h=300, couleur=(200, 30, 30), mode="RGB") -> bytes:
    b = BytesIO()
    Image.new(mode, (w, h), couleur).save(b, "PNG")
    return b.getvalue()


def _jpeg_exif(orientation=1, marque="MarqueSecrete", w=200, h=200) -> bytes:
    """JPEG dont le coin haut-gauche (80×80) est ROUGE sur fond bleu, avec EXIF (orientation + marque d'appareil)."""
    im = Image.new("RGB", (w, h), (0, 0, 255))
    im.paste((255, 0, 0), (0, 0, 80, 80))
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x010F] = marque
    b = BytesIO()
    im.save(b, "JPEG", exif=exif, quality=95)
    return b.getvalue()


def _gif_anime() -> bytes:
    a, b = Image.new("P", (100, 100), 0), Image.new("P", (100, 100), 1)
    out = BytesIO()
    a.save(out, "GIF", save_all=True, append_images=[b], duration=100, loop=0)
    return out.getvalue()


def _webp_anime() -> bytes:
    out = BytesIO()
    Image.new("RGB", (100, 100), (255, 0, 0)).save(out, "WEBP", save_all=True, append_images=[Image.new("RGB", (100, 100), (0, 0, 255))], duration=100)
    return out.getvalue()


def _apng() -> bytes:
    out = BytesIO()
    Image.new("RGB", (100, 100), (255, 0, 0)).save(out, "PNG", save_all=True, append_images=[Image.new("RGB", (100, 100), (0, 0, 255))], duration=100)
    return out.getvalue()


def _sortie(octets: bytes) -> Image.Image:
    im = Image.open(BytesIO(octets))
    im.load()
    return im


# ---------- traitement (unitaire) ----------

def test_carre_256_webp_centre_et_sans_transparence():
    # 500×300 : bande gauche rouge (0-100), centre vert, bande droite bleue (400-500) → le recadrage centré garde le vert
    im = Image.new("RGB", (500, 300), (0, 200, 0))
    im.paste((255, 0, 0), (0, 0, 100, 300))
    im.paste((0, 0, 255), (400, 0, 500, 300))
    b = BytesIO()
    im.save(b, "PNG")
    out = _sortie(process_avatar(b.getvalue()))
    assert out.format == "WEBP" and out.size == (256, 256) and out.mode == "RGB"
    assert out.getpixel((2, 128))[1] > 150 and out.getpixel((253, 128))[1] > 150  # bords : encore du vert (rouge/bleu rognés)


def test_transparence_aplatie_sur_fond_blanc():
    out = _sortie(process_avatar(_png(300, 300, (255, 0, 0, 0), "RGBA")))
    r, g, b = out.getpixel((10, 10))
    assert min(r, g, b) > 240


def test_exif_supprime_et_orientation_appliquee():
    brut = _jpeg_exif(orientation=3)  # rotation de 180° à l'affichage : le rouge doit finir en BAS À DROITE
    assert Image.open(BytesIO(brut)).getexif().get(0x010F) == "MarqueSecrete"
    sortie = process_avatar(brut)
    out = _sortie(sortie)
    assert not out.getexif() and "exif" not in out.info and "icc_profile" not in out.info
    assert b"MarqueSecrete" not in sortie and b"Exif" not in sortie
    r_br, _, _ = out.getpixel((235, 235))
    r_tl, _, b_tl = out.getpixel((20, 20))
    assert r_br > 200 and b_tl > 200 and r_tl < 80


def test_orientation_portrait_donne_un_carre():
    out = _sortie(process_avatar(_jpeg_exif(orientation=6, w=300, h=150)))  # paysage tourné en portrait
    assert out.size == (256, 256)


@pytest.mark.parametrize(
    "octets, code",
    [
        (_gif_anime(), "format"),
        (_webp_anime(), "anime"),
        (_apng(), "anime"),
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "format"),
        (b"<html><script>alert(1)</script></html>", "format"),
        (b"", "format"),
        (b"\x89PNG\r\n\x1a\n" + b"pas vraiment une image", "format"),
        (_jpeg_exif()[:300], "format"),  # JPEG tronqué : échoue au décodage complet
        (_png(32, 32), "trop_petite"),
        (_png(5000, 100), "trop_grande"),
        (_png(4096, 4096), "trop_grande"),  # 16,7 Mpx : refusé sur l'en-tête, sans décoder
        (b"\xff\xd8\xff" + bytes(2 * 1024 * 1024), "trop_lourde"),
    ],
    ids=["gif", "webp-anime", "apng", "svg", "html", "vide", "png-faux", "jpeg-tronque", "petite", "trop-large", "megapixels", "trop-lourd"],
)
def test_refus(octets, code):
    with pytest.raises(AvatarError) as e:
        process_avatar(octets)
    assert e.value.code == code


def test_bmp_et_tiff_refuses():
    for fmt in ("BMP", "TIFF"):
        b = BytesIO()
        Image.new("RGB", (200, 200), (1, 2, 3)).save(b, fmt)
        with pytest.raises(AvatarError) as e:
            process_avatar(b.getvalue())
        assert e.value.code == "format"


# ---------- API ----------

def _eleve(email: str) -> TestClient:
    c = TestClient(app_main.app)
    assert c.post("/api/auth/mock-login", json={"email": email, "nom": email.split("@")[0]}).status_code == 200
    c.email = email  # type: ignore[attr-defined]
    return c


@pytest.fixture()
def moi(client):
    """Élève NEUF pour chaque test (la base de test est partagée : pas de photo ni de version héritées)."""
    return _eleve(f"avatar.{uuid.uuid4().hex[:8]}@test.cm")


def _envoyer(client, octets, nom="photo.png", mime="image/png"):
    return client.post("/api/me/avatar", files={"file": (nom, octets, mime)})


def test_envoi_puis_service_avec_cache_et_etag(moi):
    assert moi.get("/api/auth/me").json()["avatar_url"] is None
    assert moi.get("/api/me/profil").json()["avatar_url"] is None
    r = _envoyer(moi, _png())
    assert r.status_code == 200, r.text
    url = r.json()["avatar_url"]
    assert url.startswith("/api/avatars/") and "v=1" in url and "sig=" in url
    assert moi.get("/api/auth/me").json()["avatar_url"] == url
    assert moi.get("/api/me/profil").json()["avatar_url"] == url
    img = TestClient(app_main.app).get(url)  # SANS session : l'URL signée suffit (<img> cross-origin)
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp"
    assert "immutable" in img.headers["cache-control"] and "private" in img.headers["cache-control"]
    assert img.headers["x-content-type-options"] == "nosniff"
    assert _sortie(img.content).size == (256, 256)
    etag = img.headers["etag"]
    repete = TestClient(app_main.app).get(url, headers={"If-None-Match": etag})
    assert repete.status_code == 304 and repete.content == b""
    assert TestClient(app_main.app).get(url, headers={"If-None-Match": '"autre"'}).status_code == 200


def test_url_falsifiee_ou_perimee_refusee_sans_rien_reveler(moi):
    url = _envoyer(moi, _png()).json()["avatar_url"]
    anonyme = TestClient(app_main.app)
    base, query = url.split("?")
    uid = base.rsplit("/", 1)[1]
    sig = query.split("sig=")[1]
    assert anonyme.get(f"{base}?v=1&sig={'0' * 32}").status_code == 404  # signature fausse
    assert anonyme.get(f"{base}?v=1").status_code == 404  # sans signature
    assert anonyme.get(f"{base}?v=2&sig={sig}").status_code == 404  # version non signée
    assert anonyme.get(f"/api/avatars/{'f' * 32}?v=1&sig={sig}").status_code == 404  # signature d'un AUTRE compte
    assert anonyme.get(f"/api/avatars/{uid}").status_code == 404
    corps = anonyme.get(f"{base}?v=1&sig={'0' * 32}").json()
    inconnu = anonyme.get(f"/api/avatars/{'f' * 32}?v=1&sig={'0' * 32}").json()
    assert corps == inconnu  # même réponse : aucun indice sur l'existence d'un compte


def test_un_jeton_de_fichier_d_epreuve_ne_sert_pas_pour_un_avatar(moi):
    from app.core.signing import sign_file_id

    url = _envoyer(moi, _png()).json()["avatar_url"]
    base = url.split("?")[0]
    uid = base.rsplit("/", 1)[1]
    token, _ = sign_file_id(uid, "", "")
    assert TestClient(app_main.app).get(f"{base}?v=1&sig={token.split('.')[1][:32]}").status_code == 404


def test_remplacer_invalide_l_ancienne_url_et_supprimer_revient_aux_initiales(moi):
    u1 = _envoyer(moi, _png()).json()["avatar_url"]
    u2 = _envoyer(moi, _png(300, 300, (0, 0, 200))).json()["avatar_url"]
    anonyme = TestClient(app_main.app)
    assert "v=2" in u2 and u1 != u2
    assert anonyme.get(u1).status_code == 404 and anonyme.get(u2).status_code == 200
    uid = u2.split("?")[0].rsplit("/", 1)[1]
    assert get_storage().exists(avatar_key(uid))
    r = moi.delete("/api/me/avatar")
    assert r.status_code == 200 and r.json() == {"avatar_url": None}
    assert anonyme.get(u2).status_code == 404 and not get_storage().exists(avatar_key(uid))
    assert moi.get("/api/auth/me").json()["avatar_url"] is None
    assert moi.delete("/api/me/avatar").status_code == 200  # idempotent
    assert "v=3" in _envoyer(moi, _png()).json()["avatar_url"]  # la version ne repart pas en arrière


def test_envoi_reserve_aux_connectes(visiteur):
    assert _envoyer(visiteur, _png()).status_code == 401
    assert visiteur.delete("/api/me/avatar").status_code == 401


def test_refus_api_codes_et_messages(moi):
    r = _envoyer(moi, _gif_anime(), "x.gif", "image/gif")
    assert r.status_code == 415 and "JPEG, PNG ou WebP" in r.json()["detail"]
    assert _envoyer(moi, _webp_anime(), "x.webp", "image/webp").status_code == 415
    assert _envoyer(moi, _png(32, 32)).status_code == 422
    assert _envoyer(moi, _png(5000, 100)).status_code == 422
    r = _envoyer(moi, b"\xff\xd8\xff" + bytes(2 * 1024 * 1024))
    assert r.status_code == 413 and "2 Mo" in r.json()["detail"]
    # le type MIME déclaré n'achète rien : du HTML « image/png » est refusé sur son contenu
    assert _envoyer(moi, b"<html><script>1</script></html>", "x.png", "image/png").status_code == 415
    assert moi.get("/api/auth/me").json()["avatar_url"] is None  # rien n'a été enregistré
    en = _envoyer(moi, _gif_anime(), "x.gif", "image/gif")
    assert en.status_code == 415
    en = moi.post("/api/me/avatar", files={"file": ("x.gif", _gif_anime(), "image/gif")}, headers={"Accept-Language": "en"})
    assert en.json()["detail"] == "Unsupported format: send a JPEG, PNG or WebP photo"


def test_la_photo_stockee_n_a_aucune_metadonnee(moi):
    url = _envoyer(moi, _jpeg_exif(marque="NumeroDeSerie-42"), "p.jpg", "image/jpeg").json()["avatar_url"]
    octets = TestClient(app_main.app).get(url).content
    assert b"NumeroDeSerie-42" not in octets and not _sortie(octets).getexif()


def test_chaque_eleve_a_sa_photo_et_ne_touche_pas_celle_d_un_autre(moi):
    a = _envoyer(moi, _png(300, 300, (255, 0, 0))).json()["avatar_url"]
    autre = _eleve("autre@test.cm")
    assert autre.get("/api/auth/me").json()["avatar_url"] is None
    b = _envoyer(autre, _png(300, 300, (0, 0, 255))).json()["avatar_url"]
    anonyme = TestClient(app_main.app)
    assert a != b and anonyme.get(a).status_code == 200 and anonyme.get(b).status_code == 200
    autre.delete("/api/me/avatar")
    assert anonyme.get(a).status_code == 200 and anonyme.get(b).status_code == 404  # la photo de l'autre est intacte


def test_liste_admin_expose_la_photo(moi, admin):
    url = _envoyer(moi, _png()).json()["avatar_url"]
    lignes = {u["email"]: u for u in admin.get("/api/admin/utilisateurs").json()}
    assert lignes[moi.email]["avatar_url"] == url
    assert lignes["admin@example.com"]["avatar_url"] is None


# ---------- RGPD ----------

def test_export_contient_la_photo(moi):
    assert moi.get("/api/me/export").json()["photo_profil"] is None
    _envoyer(moi, _png())
    photo = moi.get("/api/me/export").json()["photo_profil"]
    assert photo["presente"] and photo["mime"] == "image/webp" and (photo["largeur"], photo["hauteur"]) == (256, 256)
    assert _sortie(base64.b64decode(photo["contenu_base64"])).size == (256, 256)


def test_suppression_du_compte_efface_la_photo(moi, db):
    url = _envoyer(moi, _png()).json()["avatar_url"]
    uid = url.split("?")[0].rsplit("/", 1)[1]
    assert get_storage().exists(avatar_key(uid))
    assert moi.delete("/api/me/compte").status_code == 200
    assert not get_storage().exists(avatar_key(uid))
    assert TestClient(app_main.app).get(url).status_code == 404
    assert db.get(UserORM, uid) is None


def test_suppression_par_l_admin_efface_la_photo(moi, admin, db):
    url = _envoyer(moi, _png()).json()["avatar_url"]
    uid = url.split("?")[0].rsplit("/", 1)[1]
    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 200
    assert not get_storage().exists(avatar_key(uid))


def test_suppression_du_compte_efface_aussi_les_conversations_admin_de_l_adresse(admin, db):
    """Un admin qui supprime son compte emporte ses conversations avec l'assistant (rangées par e-mail)."""
    from app.db_models import AdminAIConversationORM

    db.add(AdminAIConversationORM(email="admin@example.com", epreuve_id="x", label="L", messages_json="[]"))
    db.add(AdminAIConversationORM(email="autre.admin@test.cm", epreuve_id="x", label="L", messages_json="[]"))
    db.commit()
    assert admin.delete("/api/me/compte").status_code == 200
    db.expire_all()
    restantes = {c.email for c in db.query(AdminAIConversationORM).all()}
    assert "admin@example.com" not in restantes and "autre.admin@test.cm" in restantes


# ---------- micro-migration ----------

def test_migration_idempotente_ajoute_la_colonne_aux_anciennes_bases():
    from sqlalchemy import inspect, text

    from app.db import engine

    def colonnes():
        return {c["name"] for c in inspect(engine).get_columns("users")}

    assert "avatar_version" in colonnes()
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users DROP COLUMN avatar_version"))
        assert "avatar_version" not in colonnes()
        app_main._ensure_users_avatar_version()
        assert "avatar_version" in colonnes()
        app_main._ensure_users_avatar_version()  # idempotent : ne plante pas, n'ajoute rien
        with engine.begin() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM users WHERE avatar_version <> 0")).scalar() == 0  # défaut : 0
    finally:
        if "avatar_version" not in colonnes():
            app_main._ensure_users_avatar_version()


def test_une_ancienne_url_ne_redevient_jamais_valide_apres_suppression_puis_nouvel_envoi(moi):
    """Cache `immutable` : si la version repartait de 1, une nouvelle photo reprendrait l'URL de la première."""
    anonyme = TestClient(app_main.app)
    u1 = _envoyer(moi, _png(300, 300, (255, 0, 0))).json()["avatar_url"]
    moi.delete("/api/me/avatar")
    u2 = _envoyer(moi, _png(300, 300, (0, 0, 255))).json()["avatar_url"]
    assert u1 != u2 and "v=1" in u1 and "v=2" in u2
    assert anonyme.get(u1).status_code == 404 and anonyme.get(u2).status_code == 200


# ---------- limitation de fréquence et plafond de taille ----------

def _limite_active(monkeypatch):
    """conftest désactive les limiteurs : on réactive celui des photos, avec un compteur neuf."""
    from app.routers import me

    monkeypatch.delenv("AVATAR_RATE_LIMIT", raising=False)
    me._LIMITE_AVATAR._attempts.clear()
    return me._LIMITE_AVATAR


def test_onze_envois_en_une_heure_refuses_par_compte(moi, monkeypatch):
    limite = _limite_active(monkeypatch)
    try:
        for i in range(10):
            assert _envoyer(moi, _png(300, 300, (i * 20, 40, 90))).status_code == 200, i
        r = _envoyer(moi, _png())
        assert r.status_code == 429 and r.json()["detail"] == "Trop d'envois de photo — réessaie dans une heure"
        en = moi.post("/api/me/avatar", files={"file": ("p.png", _png(), "image/png")}, headers={"Accept-Language": "en"})
        assert en.status_code == 429 and en.json()["detail"] == "Too many photo uploads — try again in an hour"
        # le compte voisin n'est pas touché ; la suppression ne compte pas
        autre = _eleve(f"limite.{uuid.uuid4().hex[:8]}@test.cm")
        assert _envoyer(autre, _png()).status_code == 200
        assert moi.delete("/api/me/avatar").status_code == 200
    finally:
        limite._attempts.clear()


def test_les_refus_comptent_aussi(moi, monkeypatch):
    """Décoder une image coûte du CPU : sonder le décodeur avec des fichiers invalides use le quota."""
    limite = _limite_active(monkeypatch)
    try:
        for _ in range(10):
            assert _envoyer(moi, b"<html>x</html>").status_code == 415
        assert _envoyer(moi, _png()).status_code == 429  # même une photo valide est refusée : quota épuisé
    finally:
        limite._attempts.clear()


def test_le_quota_se_reconstitue_apres_une_heure(moi, monkeypatch):
    import app.core.rate_limit as rl

    limite = _limite_active(monkeypatch)
    horloge = [1000.0]
    monkeypatch.setattr(rl.time, "monotonic", lambda: horloge[0])
    try:
        for _ in range(10):
            assert _envoyer(moi, _png()).status_code == 200
        assert _envoyer(moi, _png()).status_code == 429
        horloge[0] += 3599
        assert _envoyer(moi, _png()).status_code == 429  # presque une heure : toujours bloqué
        horloge[0] += 2
        assert _envoyer(moi, _png()).status_code == 200  # fenêtre écoulée
    finally:
        limite._attempts.clear()


def test_corps_trop_gros_refuse_avant_toute_lecture(moi, visiteur):
    gros = b"\x89PNG" + bytes(3 * 1024 * 1024)
    r = moi.post("/api/me/avatar", files={"file": ("x.png", gros, "image/png")})
    assert r.status_code == 413 and "2 Mo" in r.json()["detail"]
    en = moi.post("/api/me/avatar", files={"file": ("x.png", gros, "image/png")}, headers={"Accept-Language": "en"})
    assert en.status_code == 413 and en.json()["detail"] == "Photo too large (2 MB maximum)"
    # refusé AVANT l'authentification : un visiteur ne peut pas faire lire un gros corps au serveur
    assert visiteur.post("/api/me/avatar", files={"file": ("x.png", gros, "image/png")}).status_code == 413
    assert moi.get("/api/auth/me").json()["avatar_url"] is None


def test_un_fichier_a_la_limite_passe_le_plafond_de_corps(moi):
    """2 Mo de fichier + enveloppe multipart restent sous le plafond de corps ; c'est alors la route qui tranche."""
    limite = b"\xff\xd8\xff" + bytes(2 * 1024 * 1024 - 3)
    r = moi.post("/api/me/avatar", files={"file": ("x.jpg", limite, "image/jpeg")})
    assert r.status_code == 415  # 2 Mo pile : pas « trop lourd », mais pas une image décodable

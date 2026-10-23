"""Mémoire des conversations de l'assistant admin : plusieurs conversations par épreuve, identifiant choisi par le
client, suppression explicite, brouillon d'épreuve non enregistrée transféré à la première sauvegarde, cloisonnement
entre admins et fin de la troncature silencieuse à 20 messages."""
from __future__ import annotations

import uuid
from datetime import timedelta

from conftest import evenements_sse

from app.db import utc_now
from app.db_models import AdminAIConversationORM


def _cid() -> str:
    return uuid.uuid4().hex


def _brouillon() -> str:
    return f"brouillon-{uuid.uuid4().hex}"


def _ask(client, question, epreuve_id, conversation_id=None, historique=None):
    payload = {"question": question, "epreuve_id": epreuve_id, "epreuve": {"matiere": "M"}, "historique": historique or []}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return evenements_sse(client.post("/api/admin/assistant/ask", json=payload))


def _done(events):
    fins = [e for e in events if e["type"] == "done"]
    assert fins, events
    return fins[0]["conversation"]


def _base(conv):
    return [{"role": m["role"], "content": m["content"], "ts": m["ts"]} for m in conv["messages"]]


def _liste(client, epreuve_id):
    r = client.get(f"/api/admin/assistant/conversations/{epreuve_id}")
    assert r.status_code == 200, r.text
    return r.json()["conversations"]


def _par_id(client, cid):
    r = client.get(f"/api/admin/assistant/conv/{cid}")
    assert r.status_code == 200
    return r.json()["conversation"]


# ---------- plusieurs conversations par épreuve ----------

def test_deux_conversations_sur_la_meme_epreuve_sans_se_melanger(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    a, b = _cid(), _cid()
    ca = _done(_ask(admin, "Question de la conversation A", "multi-1", a))
    cb = _done(_ask(admin, "Question de la conversation B", "multi-1", b))
    assert ca["id"] == a and cb["id"] == b and a != b
    # on poursuit A : B n'est pas touchée
    _ask(admin, "Suite de A", "multi-1", a, historique=_base(ca))
    assert [m["content"] for m in _par_id(admin, a)["messages"] if m["role"] == "user"] == ["Question de la conversation A", "Suite de A"]
    assert [m["content"] for m in _par_id(admin, b)["messages"] if m["role"] == "user"] == ["Question de la conversation B"]


def test_liste_triee_par_activite_recente_avec_titre_et_sans_messages(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    a, b = _cid(), _cid()
    ca = _done(_ask(admin, "Première discussion : corrige les fautes du sujet 1", "multi-liste", a))
    _done(_ask(admin, "Seconde discussion", "multi-liste", b))
    liste = _liste(admin, "multi-liste")
    assert [c["id"] for c in liste] == [b, a]  # la plus récemment active d'abord
    assert liste[1]["label"] == "Première discussion : corrige les fautes du sujet 1"
    assert liste[0]["nb_messages"] == 2 and "messages" not in liste[0]
    # poursuivre A la remet en tête
    _ask(admin, "Encore A", "multi-liste", a, historique=_base(ca))
    assert [c["id"] for c in _liste(admin, "multi-liste")] == [a, b]


def test_titre_tronque_a_60_caracteres_sur_une_ligne(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    cid = _cid()
    _done(_ask(admin, "mot " * 40 + "\nautre ligne", "multi-titre", cid))
    label = _liste(admin, "multi-titre")[0]["label"]
    assert len(label) <= 60 and label.endswith("…") and "\n" not in label


def test_creation_idempotente_une_relance_ne_cree_pas_de_doublon(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    cid = _cid()
    _ask(admin, "Même question", "multi-idem", cid)
    _ask(admin, "Même question", "multi-idem", cid)  # relance après coupure : même charge utile (historique vide)
    assert len(_liste(admin, "multi-idem")) == 1
    users = [m for m in _par_id(admin, cid)["messages"] if m["role"] == "user"]
    assert len(users) == 1  # réconciliation : le résidu de la première tentative n'est pas dupliqué


def test_sans_conversation_id_comportement_historique_la_plus_recente(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    a, b = _cid(), _cid()
    _done(_ask(admin, "A", "multi-compat", a))
    cb = _done(_ask(admin, "B", "multi-compat", b))
    conv = _done(_ask(admin, "Sans identifiant", "multi-compat", None, historique=_base(cb)))
    assert conv["id"] == b  # la plus récemment CRÉÉE, comme avant
    assert len(_liste(admin, "multi-compat")) == 2


# ---------- suppression explicite ----------

def test_suppression_par_identifiant_ne_touche_que_celle_ci(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    a, b = _cid(), _cid()
    _done(_ask(admin, "A", "multi-del", a))
    _done(_ask(admin, "B", "multi-del", b))
    r = admin.delete(f"/api/admin/assistant/conv/{a}")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert [c["id"] for c in _liste(admin, "multi-del")] == [b]
    assert _par_id(admin, a) is None
    assert admin.delete(f"/api/admin/assistant/conv/{a}").json() == {"ok": True}  # idempotent


def test_ancienne_route_de_suppression_retire_la_plus_recente_seulement(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    a, b = _cid(), _cid()
    _done(_ask(admin, "A", "multi-legacy-del", a))
    _done(_ask(admin, "B", "multi-legacy-del", b))
    assert admin.delete("/api/admin/assistant/conversation/multi-legacy-del").status_code == 200
    assert len(_liste(admin, "multi-legacy-del")) == 1


# ---------- plus aucune perte silencieuse ----------

def test_historique_long_conserve_integralement(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    cid = _cid()
    historique = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"message {i}", "ts": utc_now().isoformat()} for i in range(30)]
    conv = _done(_ask(admin, "Question 31", "multi-long", cid, historique=historique))
    contenus = [m["content"] for m in conv["messages"]]
    assert len(contenus) == 32 and contenus[0] == "message 0" and contenus[29] == "message 29"  # avant : tronqué à 20


def test_conversation_pleine_refusee_explicitement(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    historique = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x", "ts": utc_now().isoformat()} for i in range(199)]
    r = admin.post("/api/admin/assistant/ask", json={"question": "Q", "epreuve_id": "multi-pleine", "conversation_id": _cid(), "historique": historique})
    assert r.status_code == 409 and "Conversation pleine" in r.json()["detail"]
    en = admin.post("/api/admin/assistant/ask", headers={"Accept-Language": "en"}, json={"question": "Q", "epreuve_id": "multi-pleine", "conversation_id": _cid(), "historique": historique})
    assert en.status_code == 409 and en.json()["detail"] == "Conversation full: start a new conversation."
    # et on ne dépasse jamais le plafond côté validation
    trop = historique + [{"role": "user", "content": "x"}] * 2
    assert admin.post("/api/admin/assistant/ask", json={"question": "Q", "epreuve_id": "multi-pleine", "historique": trop}).status_code == 422


# ---------- cloisonnement entre admins ----------

def _conv_d_un_autre(db, epreuve_id="multi-autre", messages="[]"):
    conv = AdminAIConversationORM(email="autre.admin@test.cm", epreuve_id=epreuve_id, label="Secrète", messages_json=messages)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def test_un_admin_ne_lit_ni_ne_supprime_ni_ne_poursuit_la_conversation_d_un_autre(admin, db):
    autre = _conv_d_un_autre(db, messages='[{"role":"user","content":"secret","ts":"2026-01-01T00:00:00+00:00"}]')
    assert _par_id(admin, autre.id) is None
    assert _liste(admin, "multi-autre") == []
    assert admin.delete(f"/api/admin/assistant/conv/{autre.id}").json() == {"ok": True}
    db.expire_all()
    assert db.get(AdminAIConversationORM, autre.id) is not None  # toujours là
    r = admin.post("/api/admin/assistant/ask", json={"question": "Q", "epreuve_id": "multi-autre", "conversation_id": autre.id})
    assert r.status_code == 404
    db.expire_all()
    assert "secret" in db.get(AdminAIConversationORM, autre.id).messages_json and db.get(AdminAIConversationORM, autre.id).label == "Secrète"


def test_routes_conversations_reservees_aux_admins(client, eleve):
    for methode, url in (
        ("get", "/api/admin/assistant/conversations/x"),
        ("get", f"/api/admin/assistant/conv/{_cid()}"),
        ("delete", f"/api/admin/assistant/conv/{_cid()}"),
    ):
        assert getattr(eleve, methode)(url).status_code in (401, 403), url
    assert eleve.post("/api/admin/assistant/conv/transfer", json={"de": _brouillon(), "vers": "x"}).status_code in (401, 403)


# ---------- brouillon d'épreuve non enregistrée ----------

def test_brouillon_persiste_puis_transfere_a_la_premiere_sauvegarde(admin, epreuve_gratuite, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    brouillon = _brouillon()
    a, b = _cid(), _cid()
    _done(_ask(admin, "Idée pour le sujet", brouillon, a))
    _done(_ask(admin, "Autre idée", brouillon, b))
    assert len(_liste(admin, brouillon)) == 2  # persistées AVANT que l'épreuve existe
    r = admin.post("/api/admin/assistant/conv/transfer", json={"de": brouillon, "vers": epreuve_gratuite})
    assert r.status_code == 200 and r.json() == {"transferred": 2}
    assert _liste(admin, brouillon) == []
    assert {c["id"] for c in _liste(admin, epreuve_gratuite)} == {a, b}
    assert _par_id(admin, a)["epreuve_id"] == epreuve_gratuite
    # idempotent : relancer ne transfère rien
    assert admin.post("/api/admin/assistant/conv/transfer", json={"de": brouillon, "vers": epreuve_gratuite}).json() == {"transferred": 0}


def test_transfert_valide_ses_entrees_et_ne_touche_que_ses_conversations(admin, epreuve_gratuite, db):
    brouillon = _brouillon()
    autre = _conv_d_un_autre(db, epreuve_id=brouillon)
    r = admin.post("/api/admin/assistant/conv/transfer", json={"de": brouillon, "vers": epreuve_gratuite})
    assert r.json() == {"transferred": 0}  # le brouillon d'un autre admin n'est pas à moi
    db.expire_all()
    assert db.get(AdminAIConversationORM, autre.id).epreuve_id == brouillon
    assert admin.post("/api/admin/assistant/conv/transfer", json={"de": brouillon, "vers": "epreuve-inconnue"}).status_code == 404
    # `de` doit être un identifiant de brouillon : on ne déplace jamais les conversations d'une épreuve réelle
    for de in ("epr-001", "brouillon-court", epreuve_gratuite):
        assert admin.post("/api/admin/assistant/conv/transfer", json={"de": de, "vers": epreuve_gratuite}).status_code == 422


def test_identifiant_de_brouillon_reserve_et_strict(admin):
    r = admin.post("/api/admin/assistant/ask", json={"question": "Q", "epreuve_id": "brouillon-pas-valide"})
    assert r.status_code == 422
    r = admin.post("/api/admin/assistant/ask", json={"question": "Q", "epreuve_id": "x", "conversation_id": "pas-un-hex"})
    assert r.status_code == 422


def test_brouillons_abandonnes_purges_apres_30_jours(admin, db, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    vieux, recent, reel = _brouillon(), _brouillon(), "epr-reel-ancien"
    for ep in (vieux, recent, reel):
        _done(_ask(admin, "Q", ep, _cid()))
    ancien = utc_now() - timedelta(days=31)
    for ep in (vieux, reel):
        db.query(AdminAIConversationORM).filter(AdminAIConversationORM.epreuve_id == ep).update({"updated_at": ancien})
    db.commit()
    assert _liste(admin, vieux) == []  # purgé à la consultation d'un brouillon
    assert len(_liste(admin, reel)) == 1  # une épreuve réelle n'est JAMAIS purgée
    assert len(_liste(admin, recent)) == 1


# ---------- plusieurs brouillons : isolation, liste, adoption ----------

def test_liste_de_tous_les_brouillons_de_l_admin(admin, db, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    b1, b2, reel = _brouillon(), _brouillon(), "epr-pas-un-brouillon"
    a, b, c = _cid(), _cid(), _cid()
    _done(_ask(admin, "Première épreuve abandonnée", b1, a))
    _done(_ask(admin, "Seconde épreuve en cours", b2, b))
    _done(_ask(admin, "Épreuve réelle", reel, c))
    autre = _conv_d_un_autre(db, epreuve_id=_brouillon())  # le brouillon d'un autre admin n'apparaît jamais
    r = admin.get("/api/admin/assistant/brouillons")
    assert r.status_code == 200
    ids = [x["id"] for x in r.json()["conversations"]]
    assert ids.index(b) < ids.index(a)  # la plus récemment active d'abord
    assert c not in ids and autre.id not in ids
    assert {x["epreuve_id"] for x in r.json()["conversations"] if x["id"] in (a, b)} == {b1, b2}


def test_brouillons_reserves_aux_admins(eleve):
    assert eleve.get("/api/admin/assistant/brouillons").status_code in (401, 403)


def test_poursuivre_un_ancien_brouillon_l_adopte_dans_l_epreuve_en_cours(admin, epreuve_gratuite, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    ancien, courant = _brouillon(), _brouillon()
    a, b = _cid(), _cid()
    ca = _done(_ask(admin, "Idée sur l'ancienne épreuve", ancien, a))
    _done(_ask(admin, "Idée sur la nouvelle", courant, b))
    # le transfert d'un brouillon ne touche QUE lui : l'ancien reste où il est
    assert admin.post("/api/admin/assistant/conv/transfer", json={"de": courant, "vers": epreuve_gratuite}).json() == {"transferred": 1}
    assert len(_liste(admin, ancien)) == 1 and _par_id(admin, b)["epreuve_id"] == epreuve_gratuite
    # on poursuit l'ancienne conversation depuis un NOUVEAU brouillon : elle est adoptée
    nouveau = _brouillon()
    _ask(admin, "Suite de l'ancienne idée", nouveau, a, historique=_base(ca))
    assert _par_id(admin, a)["epreuve_id"] == nouveau
    assert [c["id"] for c in _liste(admin, nouveau)] == [a] and _liste(admin, ancien) == []
    # première sauvegarde de cette nouvelle épreuve : la conversation adoptée la suit
    assert admin.post("/api/admin/assistant/conv/transfer", json={"de": nouveau, "vers": epreuve_gratuite}).json() == {"transferred": 1}
    assert {c["id"] for c in _liste(admin, epreuve_gratuite)} == {a, b}


def test_une_conversation_d_une_epreuve_reelle_n_est_jamais_deplacee(admin, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    cid = _cid()
    c = _done(_ask(admin, "Sur l'épreuve A", "epr-reelle-A", cid))
    _ask(admin, "Posée depuis un autre contexte", "epr-reelle-B", cid, historique=_base(c))
    assert _par_id(admin, cid)["epreuve_id"] == "epr-reelle-A"  # pas d'adoption hors brouillon

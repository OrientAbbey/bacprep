# Journal des modifications

## 2026-10 — Révision sécurité, performance, UX et nouvelles fonctions

### Sécurité
- Connexion admin : exige une session Google dont l'email est admin **et** `ADMIN_TOKEN`
  (l'email du corps de requête est ignoré). Le formulaire n'a plus de champ e-mail.
- Rate-limit : `True-Client-IP` (forgeable) n'est plus lu ; `TRUSTED_IP_HEADER` configurable ;
  `GET /api/admin/diagnostic/ip` pour vérifier le réglage après déploiement.
- Assistant IA : plafonds quotidiens par utilisateur et globaux (table `llm_usage`),
  réponses dans la langue de l'interface, niveau réel de l'épreuve dans le prompt.
- CSP en `report-only` (`CSP_ENFORCE=true` pour l'appliquer), endpoint `/api/csp-report`.
- Webhook de paiement : confirmation atomique, montant obligatoire.
- Journaux : `?token=` et e-mails masqués. WebSocket : vérification de l'`Origin`.
- Alerte admin et bouton de simulation masqué si `DEMO_MODE` hors développement.

### Fonctions
- Interface FR/EN (socle léger, anglais chargé à la demande) : header, footer, accueil,
  connexion, abonnement, catalogue, « Mes données », pages légales, 404.
- Formules d'abonnement gérées depuis l'admin (onglet « Formules ») : créer, modifier,
  masquer, supprimer (archivage si déjà achetée). Prix et durée copiés à l'achat ;
  la validité court depuis le paiement.
- Catalogue regroupé par matière (années en pastilles) + `GET /api/epreuves/groupes`.
- Assistant admin global (panneau flottant, tous les onglets) : lecture automatique,
  modifications proposées puis confirmées par un clic (jeton signé à usage unique).
- Profil : export JSON et suppression de compte en libre-service.
- Pages `/confidentialite` et `/conditions` (modèle de départ à faire valider).

### Performance
- Cache mémoire des documents Markdown, écritures limitées sur `/auth/me` et la consultation,
  index composites, recherche échappée, `/api/health/deep`, cache `immutable` des assets.
- Pages lourdes en lazy (première charge ≈ 243 → ≈ 136 ko gzip), polices KaTeX woff2 seules,
  écran explicatif au réveil du serveur gratuit.

### UI / UX
- Polices IBM Plex / Source Serif réellement chargées (auto-hébergées), contraste de l'or corrigé.
- Favicon, manifest, aperçus de partage (titre/description injectés côté serveur), sitemap.
- Barre latérale de l'admin « Épreuves » : hauteur plafonnée, défilement interne, regroupement par matière.

### Qualité / DevOps
- CI GitHub Actions (pytest, ruff, pip-audit, vitest, build, gitleaks), Dependabot.
- `pytest.ini`, dépendances de dev séparées, documents déplacés dans `docs/`.

### Vérifié en conditions réelles (complément)
- Suite backend (313 tests) sur **PostgreSQL 16**, rejouable ; migration d'une base créée par l'ancien code
  (abonnement existant conservé, formules/colonne/index créés).
- **Playwright** (Chromium bureau + mobile) sur PostgreSQL : 52 vérifications — parcours FR/EN, catalogue,
  lecteur, paywall, abonnement, profil, admin, assistants (via un faux LLM compatible OpenAI), 0 erreur JS,
  0 violation CSP. Même parcours sur un **stockage S3** (moto) : 22 objets écrits.
- **axe-core** : 0 violation grave sur 12 écrans × (bureau, mobile).
- Corrigés grâce à ces tests : labels de connexion non reliés aux champs, badge « 9 » pour un compte neuf,
  contraste de l'or, `tablist` invalide, chunk `markdown` préchargé (première charge ≈ 98 ko gzip).
- Traduction FR/EN étendue : catalogue, filtres, consentement, notifications, dialogues, lecteur, signalement.
- Assistant élève : consigne de périmètre (épreuve et matière uniquement).

### Non réalisé (voir docs/DEPLOIEMENT_REVISION.md)
- Paiement réel (volontairement repoussé).
- Non traduits en anglais : console admin (outil d'exploitation, en français), reste du profil, panneau de
  l'assistant élève, notes, chronomètre, listes déroulantes, messages d'erreur renvoyés par le serveur.

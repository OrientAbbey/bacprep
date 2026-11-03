# Alternatives gratuites pour l'IA de BacPrep — étude du 02/11/2026

> Périmètre : **uniquement du gratuit**. 22 offres examinées (dont Groq, OpenRouter et OrcaRouter déjà étudiés).
> Rien n'est branché dans l'application. **Aucun appel réel n'a pu être fait** (le bac à sable n'a accès à aucun de ces services et je n'ai
> aucune clé) : tout vient de documentations officielles lues via des tiers, de comparatifs récents et de listes tenues à jour.
> Les limites changent sans préavis : revérifier avec un compte réel avant de s'engager.

## 1. En résumé

1. **Il n'existe pas de palier gratuit assez large pour servir tous les élèves.** Les limites gratuites sont en *jetons*, pas seulement en requêtes
   (voir §3). Il faut prévoir un petit budget dès que l'usage dépasse un pilote.
2. **Les 4 offres gratuites permanentes réellement utilisables en production pour des élèves** (conditions compatibles, hors contraintes
   de mineurs à valider) : **Groq**, **Cloudflare Workers AI**, **OpenRouter (`:free`, après réglage de confidentialité)**, **Z.AI (modèles Flash)**
   — avec des réserves détaillées plus bas.
3. **À écarter pour les élèves** : Cerebras (pas de gratuit renouvelable), GitHub Models (retiré le 30/07/2026), SiliconFlow (identité « nom réel »
   chinoise), Cohere (essai interdit en production), SambaNova (20 requêtes/jour), NVIDIA (prototypage seulement), Gemini (conditions sur les
   mineurs), Mistral (entraîne sur les données gratuites, API réservée aux professionnels), Alibaba/Together/Fireworks/Novita (crédits ou payant).
4. **Pour l'administration** (contenu = épreuves, manipulé par un adulte, sans données d'élèves) presque tout est utilisable : Z.AI
   `GLM-4.6V-Flash` (vision gratuite), Alibaba (90 jours), NVIDIA, OrcaRouter, OVHcloud.
5. **Proposition** : cascade Groq → Cloudflare → OpenRouter, avec réduction des images envoyées, cache des réponses et plafonds par élève (§6).

## 2. Fiabilité des informations

| Niveau | Signification | Exemples |
|---|---|---|
| ● Officiel | lu sur la doc/les conditions du fournisseur (directement ou cité mot pour mot par un comparatif daté) | Groq, OpenRouter, Cloudflare, Cohere, Mistral (aide) |
| ◐ Tiers récent | comparatifs ou listes < 60 jours, plusieurs sources concordantes | OVHcloud, Z.AI, NVIDIA, SambaNova |
| ○ Tiers faible / conflictuel | sources qui se contredisent ou anciennes | Ollama Cloud, Hugging Face, Scaleway, ModelScope, LLM7, Pollinations |

Sources de référence principales : *Free LLM APIs: every free tier, its limits and its data terms* (developersdigest.tech, vérifié le 18/10/2026,
17 fournisseurs, avec citations littérales), *Top 8 Free AI APIs in October 2026* (apidog, 22/10), les dépôts `mnfst/awesome-free-llm-apis`,
`nejib1/Free-LLM`, `ClawLabsAI/free-ai-models` (mis à jour quotidiennement), et les documentations officielles citées dans chaque fiche.
Des listes encore diffusées sont **périmées** : « Cerebras 1 M de jetons/jour gratuit », « Mistral 1 milliard de jetons/mois », « GitHub Models gratuit ».

## 3. Ce que cela implique pour BacPrep (calculs d'ordre de grandeur, **mes estimations**, non mesurées)

Le Tuteur envoie : consigne + contexte (jusqu'à 4 000 caractères ≈ 1 760 jetons avec la consigne) + question, et reçoit ~700 jetons (hypothèse).
Une image coûte 2 048 jetons chez Groq (doc officielle).

| Question | Jetons ≈ | Questions/jour sous 200 000 jetons/jour | Passe sous 8 000 jetons/min ? |
|---|---|---|---|
| texte seul | 2 500 | ~80 | oui (~3 par minute) |
| 1 image | 4 500 | ~44 | oui (~1 par minute) |
| 3 images (plafond actuel) | 8 600 | ~23 | **non : une seule requête dépasse la limite** |

Groq publie pour `gpt-oss-120b` : 30 requêtes/min, 1 000 requêtes/jour, **8 000 jetons/min, 200 000 jetons/jour** par modèle (source ●). Le goulot est
donc le jeton, pas la requête. Avec les 3 modèles de la cascade actuelle, on atteint de l'ordre de **200 à 250 questions par jour**, sans images.

Conséquences : (1) limiter à 1 image par question tant qu'on est sur le gratuit de Groq ; (2) mettre en cache les réponses répétitives
(même épreuve, même passage, même question) ; (3) plafonner par élève (ex. 10 questions/jour) ; (4) prévoir un budget payant dès que l'usage monte.
Prix indicatifs d'un modèle économique (catalogues tiers) : de l'ordre de 0,2 $ par million de jetons ⇒ 1 000 questions de 3 000 jetons ≈ 0,6 $.

## 4. Tableau de synthèse

Légende « Élèves ? » : ✅ utilisable · ⚠️ avec réserves · ❌ à éviter. « Admin ? » : usage par un administrateur (pas de données d'élèves).

| # | Offre | Type de gratuit | Limites (gratuit) | Vision | Entraîne sur vos données ? (gratuit) | Prod. autorisée | Élèves ? | Admin ? |
|---|---|---|---|---|---|---|---|---|
| 1 | **Groq** | permanent | 30 RPM, 1 000 RPD, **8K TPM, 200K TPD** par modèle | oui (Qwen3.8-27B) | non (Services Agreement) | oui | ✅ principal | ✅ |
| 2 | **Cloudflare Workers AI** | permanent | 10 000 « neurons »/jour partagés ; échec au-delà | oui (Llama 3.2 Vision, Gemma…) | non | oui | ✅ secours | ✅ |
| 3 | **OpenRouter `:free`** | permanent | 20 RPM ; 50 RPD (1 000 RPD après 10 $ cumulés) | selon modèle | **dépend de l'hébergeur** ; réglage de compte | oui | ⚠️ | ✅ |
| 4 | **Z.AI (GLM Flash)** | permanent | non publiées ; **1 requête simultanée** | oui (GLM-4.6V-Flash) | non (sauf consentement) | oui | ⚠️ | ✅ |
| 5 | **OrcaRouter `-free`** | permanent, best-effort | tuned live ; plafond de prompt non publié | selon modèle | inconnu pour les hôtes en amont | oui | ❌ pour l'instant | ✅ |
| 6 | **OVHcloud AI Endpoints** (FR) | anonyme permanent | 2 RPM par IP et par modèle ; 429 fréquents | oui (Qwen3.8-27B, Qwen3.5…) | non précisé (UE, RGPD) | oui | ❌ (trop limité) | ✅ |
| 7 | **Mistral** | permanent | non publiées (console) | oui | **OUI par défaut** (opt-out) | API réservée aux pros depuis 08/2026 | ❌ | ⚠️ |
| 8 | **NVIDIA API catalog** | permanent (prototypage) | 40 RPM par clé | oui (Qwen 3.5…) | non conservé après session | **non** (prototypage seulement) | ❌ | ✅ |
| 9 | **Alibaba Model Studio (Qwen)** | crédit 90 j | 1 M jetons/modèle, Singapour | oui | non (sauf consentement) | — | ❌ | ✅ pilote |
| 10 | **Ollama Cloud** | **plus de plan Free** (31/08/2026) | — | — | non (promesse) | — | ❌ | ❌ |
| 11 | **Kilo Gateway** | permanent | 200 req/h par IP, modèles par défaut seulement | — | non précisé | — | ❌ | ⚠️ |
| 12 | **Vercel AI Gateway** | crédit mensuel ~5 $ | selon crédit | selon modèle | selon fournisseur | oui | ⚠️ | ✅ |
| 13 | **Hugging Face Inference Providers** | gratuit = 0,10 $/mois ou 0 (sources divergent) | — | — | dépend de l'hébergeur | — | ❌ | ❌ |
| 14 | **ModelScope** | permanent (Chine) | 500 req/j/modèle, 2 000/j (tiers) ; vérif. téléphone | — | non précisé | — | ❌ | ❌ |
| 15 | **LLM7.io** | permanent, sans clé | ~60/h sans jeton ; jusqu'à 5 M jetons/j avec jeton (tiers) | — | non précisé | — | ❌ | ❌ |
| 16 | **Pollinations** | anonyme | ~1 requête/15 s | — | non précisé | — | ❌ | ❌ |
| 17 | **Cerebras** | **crédit unique 5 $ (30 j), carte requise** | 5 RPM | oui | non | — | ❌ | ❌ |
| 18 | **SambaNova** | gratuit sans paiement | **20 requêtes/jour** | — | non précisé | — | ❌ | ❌ |
| 19 | **Cohere** | clé d'essai | 1 000 appels/mois | — | non précisé | **interdite** | ❌ | ⚠️ RAG/rerank |
| 20 | **Gemini API** | permanent | publiées dans AI Studio | oui | **oui** hors UE ; app pour mineurs interdite par les conditions | — | ❌ | ❌ |
| 21 | **GitHub Models** | **retiré 30/07/2026** | — | — | — | — | ❌ | ❌ |
| 22 | **SiliconFlow** | permanent | — | — | non précisé | — | ❌ (identité chinoise) | ❌ |
| — | Together AI | **aucun** (5 $ minimum) | — | — | — | — | ❌ | ❌ |
| — | Fireworks, Novita, DeepInfra, Scaleway | crédits uniques (~0,5–5 $, 1 M jetons) ou gratuit réduit à 2 modèles | — | — | — | — | ❌ | ❌ |

## 5. Fiches (points décisifs et sources)

**1. Groq — principal actuel.** Limites publiées par modèle (30 RPM, 1 000 RPD, 8K TPM, 200K TPD pour `openai/gpt-oss-120b`) ; les mêmes ordres de grandeur sont donnés pour
`qwen/qwen3.8-27b` (texte + image) et `gpt-oss-20b`. Ne pas utiliser les données pour l'entraînement : *Services Agreement*. Journalisation possible jusqu'à 30 jours
pour examen d'abus (tiers). *Réserve* : 8K TPM ⇒ une requête avec 3 images échoue. Sources : console.groq.com/docs/rate-limits ; developersdigest.tech (18/10) ; ClawLabsAI/free-ai-models.

**2. Cloudflare Workers AI — meilleur candidat de secours.** 10 000 « neurons » gratuits par jour, partagés par tous les modèles, remise à zéro à 00:00 UTC ; au-delà, les appels *échouent* (aucune facturation sur
le plan gratuit). Modèles gratuits : gpt-oss 20B/120B, Qwen3.8-27B, Llama 3.3 70B, Llama 3.2 11B Vision, Gemma, GLM-4.7-Flash, Mistral Small 3.1. Contextes variables (24K à 128K).
Endpoint compatible OpenAI : `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1`. Pas de carte bancaire. Ne s'entraîne pas sur vos données (developersdigest). *À mesurer* : combien de questions BacPrep
tient dans 10 000 neurons (dépend du modèle) ; les très gros modèles sont payants. Sources : doc Cloudflare (PR cloudflare-docs), toolfreebie (test du 11/10), developersdigest.

**3. OpenRouter `:free`.** Limites officielles : 20 requêtes/min ; 50 requêtes/jour tant que le compte a moins de 10 crédits achetés, 1 000/jour au-delà (seuil cumulé sur la vie du compte). Les politiques de données
dépendent de l'hébergeur : sur 12 à 19 modèles gratuits listés, une moitié tourne chez des hôtes marqués « peuvent entraîner » ; un réglage de compte (séparé gratuit/payant) évite de router vers eux. `qwen/qwen3.8-27b:free` est
chez un hôte à **rétention nulle** (comparatif du 05/10). Un seul hôte par modèle gratuit, liste changeante. *À vérifier avec un vrai compte* : disponibilité du réglage sur votre plan ; images acceptées ou non sur ce modèle.

**4. Z.AI (GLM).** Gratuits en permanence sur l'API : GLM-4.7-Flash, GLM-4.5-Flash (retrait annoncé), **GLM-4.6V-Flash (vision)** ; **1 requête simultanée** par modèle ; débit non publié ; ne s'entraîne pas
sur les données de l'API sauf consentement (developersdigest). Endpoint `https://api.z.ai/api/paas/v4`. *Signaux contradictoires* : la fenêtre gratuite du « GLM Coding Plan » a pris fin le 07/10/2026 (catalogue
d'outils de code), alors que la page tarifs de l'API garde ces modèles à 0 $. Société chinoise : à considérer pour des données d'élèves. Idéal pour **décrire des figures côté admin** (vision gratuite).

**5. OrcaRouter.** Voir l'étude précédente : limites tunées en direct, plafond de prompt par requête petit et non publié, exigence d'un compte GitHub ancien, pas de capacité garantie ; politiques de données des
hôtes gratuits non établies. Utile pour l'administration et les pilotes (Qwen3.8-27B).

**6. OVHcloud AI Endpoints (France).** Palier anonyme permanent (aucune clé) : 2 requêtes/min par IP et par modèle ; un test quotidien du 23/09/2026 a reçu des 429 sur 4 appels espacés. L'IP de Render est partagée : pire. Modèles
hébergés en UE (Qwen3.8-27B vision, Qwen3.5, gpt-oss, Llama 3.3 70B). **Mistral Small 3.2 sera retiré le 04/11/2026.** Intéressant *si* on passe un jour au payant (avec clé : 400 RPM/projet/modèle) pour la souveraineté des données.

**7. Mistral.** Palier gratuit existant mais : API et Studio réservés aux clients professionnels depuis le 05/08/2026 ; en mode gratuit Mistral **peut entraîner** sur vos entrées/sorties (désactivable) ; les crédits
mensuels de 10 $ ont été retirés le 07/10/2026 ; limites visibles seulement dans la console. Entreprise française, bonne qualité en français.

**8. NVIDIA.** 40 requêtes/min par clé, 100+ modèles (Qwen 3.5 multimodal, DeepSeek, Llama 4, GLM…), vérification SMS ; conditions : « prototypage, recherche, développement et test seulement » — pas de service en production.
Contenu non conservé après chaque session (conditions d'essai). Bon pour un **pilote OCR/vision** par l'admin.

**9. Alibaba Model Studio.** 1 M de jetons par modèle pendant 90 jours (Singapour), puis facturation automatique **sauf** si « Free Quota Only » est activé (désactivé par défaut). Téléphone requis. Pilote de 90 jours possible.

**10. Ollama Cloud.** Le plan « Free » n'existe plus depuis le 31/08/2026 (palier à 0 $ sans usage inclus) selon la source la plus récente ; d'anciennes listes le donnent encore. Promesse « aucune journalisation ».

**11–16. Kilo Gateway, Vercel AI Gateway, Hugging Face, ModelScope, LLM7.io, Pollinations.** Petits plafonds, limites non publiées, modèles qui changent chaque semaine, ou conditions sans garantie sur les données. Seul Vercel
(≈5 $ de crédit mensuel renouvelé, routage vers de nombreux fournisseurs) mérite un second regard si l'on veut un filet payant à petit prix.

**17. Cerebras.** La doc officielle dit qu'il **n'existe pas de palier gratuit renouvelable** : crédit unique de 5 $ pendant 30 jours, avec moyen de paiement.

**18. SambaNova.** Sans moyen de paiement lié : 20 req/min, **20 requêtes/jour**, 200K jetons/jour par modèle ; tout paiement lié bascule vers le payant.

**19. Cohere.** Clé d'essai : 1 000 appels/mois, Chat 20/min ; **interdite en production et usage commercial**. Utile pour tester Rerank/Embed en RAG.

**20. Gemini.** Conditions : interdit dans une application « susceptible d'être utilisée par des moins de 18 ans » ; le palier gratuit réutilise les contenus (hors UE/Suisse/UK). **Désactivé par défaut dans BacPrep.**

**21–22. GitHub Models, SiliconFlow.** Retiré (30/07/2026) ; identité « nom réel » depuis le 15/05/2026.

## 6. Proposition

**A. Pour les élèves (gratuit, par ordre d'appel) :**
1. **Groq** (déjà intégré). Réduire à **1 image** par question tant que c'est le gratuit ; plafonner par élève ; mettre en cache.
2. **Cloudflare Workers AI** : second fournisseur compatible OpenAI (ne s'entraîne pas sur les données). À ajouter au code : un fournisseur « OpenAI-compatible » configurable (URL, clé, modèles).
3. **OpenRouter `:free`** en troisième, après avoir coché dans le compte « refuser les hôtes qui entraînent », avec 10 $ d'achat unique pour lever la limite à 1 000 requêtes/jour.
4. **Un modèle payant bon marché** comme dernier recours (quelques dollars par mois) pour ne jamais renvoyer d'erreur à un élève.

**B. Pour l'administration (aucun élève concerné) :** descriptions de figures avec **Z.AI GLM-4.6V-Flash** ou Groq vision ; pilote OCR avec **Alibaba (90 jours)**, **NVIDIA** ou **OrcaRouter**.

**C. Avant toute diffusion large :** lever la réserve sur les mineurs pour chaque fournisseur retenu (leurs conditions s'appliquent même si le compte est au nom d'un adulte) et l'écrire dans la politique de confidentialité.

## 7. Ce qui n'a pas été vérifié

- Aucun appel réel, donc ni qualité en français, ni latence, ni disponibilité réelle des modèles gratuits.
- Le nombre de questions BacPrep par jour sur Cloudflare (dépend du coût en neurons du modèle choisi).
- Les conditions complètes de chaque fournisseur pour les **utilisateurs finaux mineurs** (seulement l'âge du titulaire du compte pour la plupart).
- Les offres que les listes marquent « sans limites publiées » (Z.AI, ModelScope, Kilo, LLM7, Pollinations).
- Mes estimations de §3 reposent sur ~3,2 caractères par jeton, 700 jetons de réponse et l'absence d'historique.

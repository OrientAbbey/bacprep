/** Dictionnaire FRANÇAIS = source de vérité. Clés plates `zone.texte`.
 *  Variables : `{nom}`. Pluriels : `cle_one` / `cle_other` + variable `n`. */
export const fr = {
  "lang.label": "Langue",
  "lang.fr": "Français",
  "lang.en": "English",

  "common.retry": "Réessayer",
  "common.loading": "Chargement…",
  "common.cancel": "Annuler",
  "common.save": "Enregistrer",
  "common.close": "Fermer",
  "common.back_home": "← Retour à l'accueil",

  "nav.brand": "Copies & Corrigés",
  "nav.home": "Accueil",
  "nav.subscription": "Abonnement",
  "nav.admin": "Admin",
  "nav.login": "Connexion",
  "nav.profile_of": "Profil de {nom}",
  "nav.my_profile": "Mon profil",
  "nav.notifications": "Notifications",
  "nav.navigation": "Navigation",
  "nav.open_menu": "Ouvrir le menu",
  "nav.close_menu": "Fermer le menu",
  "nav.menu": "Menu",
  "nav.toggle_theme": "Changer de thème",
  "nav.search_placeholder": "Rechercher…",
  "nav.search_exam_placeholder": "Rechercher une épreuve…",
  "nav.search_label": "Recherche globale",
  "footer.text": "Copies & Corrigés — Épreuves et corrigés du secondaire camerounais (6e → Terminale)",

  "login.title": "Copies & Corrigés",
  "login.subtitle": "Connecte-toi pour ouvrir les épreuves et tes abonnements.",
  "login.loading_config": "Chargement de la configuration",
  "login.server_unreachable": "Impossible de contacter le serveur. Vérifie ta connexion.",
  "login.name": "Nom",
  "login.name_placeholder": "ex. Franck Albert",
  "login.email": "E-mail",
  "login.email_placeholder": "ex. franck.albert@exemple.com",
  "login.submit": "Se connecter",
  "login.demo_notice": "Mode démonstration — aucun mot de passe requis.",
  "login.failed": "Connexion impossible. Vérifie les champs et réessaie.",

  "home.tagline": "Épreuves et corrigés du secondaire camerounais — de la 6e à la Terminale : séquences, compositions, BEPC, Probatoire, BAC et examens blancs.",
  "home.search_placeholder": "Rechercher dans tout le catalogue (matière, série, examen…)",
  "home.search_button": "Rechercher",
  "home.guest_hint_before": "Consultation libre du catalogue —",
  "home.guest_hint_link": "se connecter",
  "home.guest_hint_after": "pour ouvrir les épreuves.",
  "home.recent": "Consultées récemment",
  "home.recent_all": "Tout voir dans ton profil",
  "home.levels": "Niveaux",
  "home.level_pick_class": "Niveau {niveau} — choisis ta classe",
  "home.what_to_browse": "Que souhaitez-vous consulter ?",
  "home.back_to_levels": "Revenir à la sélection des niveaux",
  "home.levels_error": "Impossible de charger les niveaux. Vérifiez votre connexion puis réessayez.",
  "home.exam_count_one": "{n} épreuve",
  "home.exam_count_other": "{n} épreuves",
  "home.no_exam_class": "Aucune épreuve publiée pour cette classe pour l'instant",
  "home.soon": "Bientôt",
  "home.level_unavailable": "Ce niveau n'est pas encore disponible",
  "home.soon_available": "Bientôt disponible",
  "home.published_count_one": "{n} épreuve publiée",
  "home.published_count_other": "{n} épreuves publiées",
  "home.open_level": "Consulter le niveau {niveau}",

  "notfound.title": "Page introuvable",
  "notfound.text": "Cette page n'existe pas ou a été déplacée.",
} as const;

type RawKey = keyof typeof fr;
/** Clés utilisables avec `t()` : les clés brutes + la base des pluriels
 *  (`home.exam_count` pour `home.exam_count_one` / `_other`). */
export type TranslationKey = RawKey extends infer K ? (K extends `${infer B}_${"one" | "other"}` ? B | K : K) : never;
export type Dictionary = Record<RawKey, string>;

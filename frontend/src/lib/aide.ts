import type { TranslationKey } from "../i18n/fr";
import type { OngletAdmin } from "../pages/admin/AdminNav";

/** Contenu des pages d'aide : des sections (titre + points), typées par les clés i18n (une clé absente ne compile pas ;
 *  le test de parité vérifie l'anglais). Les sections admin liées à un onglet portent `onglet` : un test vérifie que
 *  CHAQUE onglet de la console est documenté. */
export interface SectionAide {
  id: string;
  titre: TranslationKey;
  items: TranslationKey[];
  onglet?: OngletAdmin;
}

export const AIDE_UTILISATEUR: SectionAide[] = [
  { id: "start", titre: "help.start.title", items: ["help.start.1", "help.start.2", "help.start.3"] },
  { id: "read", titre: "help.read.title", items: ["help.read.1", "help.read.2", "help.read.3", "help.read.4", "help.read.5", "help.read.6", "help.read.7"] },
  { id: "tutor", titre: "help.tutor.title", items: ["help.tutor.1", "help.tutor.2", "help.tutor.3", "help.tutor.4"] },
  { id: "notes", titre: "help.notes.title", items: ["help.notes.1", "help.notes.2"] },
  { id: "timer", titre: "help.timer.title", items: ["help.timer.1", "help.timer.2", "help.timer.3"] },
  { id: "plans", titre: "help.plans.title", items: ["help.plans.1", "help.plans.2"] },
  { id: "profile", titre: "help.profile.title", items: ["help.profile.1", "help.profile.2"] },
  { id: "invite", titre: "help.invite.title", items: ["help.invite.1"] },
  { id: "settings", titre: "help.settings.title", items: ["help.settings.1", "help.settings.2"] },
  { id: "problem", titre: "help.problem.title", items: ["help.problem.1"] },
];

export const AIDE_ADMIN: SectionAide[] = [
  { id: "access", titre: "helpadm.access.title", items: ["helpadm.access.1", "helpadm.access.2"] },
  { id: "nav", titre: "helpadm.nav.title", items: ["helpadm.nav.1", "helpadm.nav.2"] },
  { id: "epreuves", titre: "helpadm.epreuves.title", items: ["helpadm.epreuves.1", "helpadm.epreuves.2", "helpadm.epreuves.3", "helpadm.epreuves.4", "helpadm.epreuves.5", "helpadm.epreuves.6", "helpadm.epreuves.7", "helpadm.epreuves.8"], onglet: "epreuves" },
  { id: "import", titre: "helpadm.import.title", items: ["helpadm.import.1", "helpadm.import.2"], onglet: "import" },
  { id: "sauvegardes", titre: "helpadm.sauvegardes.title", items: ["helpadm.sauvegardes.1", "helpadm.sauvegardes.2"], onglet: "sauvegardes" },
  { id: "gabarits", titre: "helpadm.gabarits.title", items: ["helpadm.gabarits.1", "helpadm.gabarits.2"], onglet: "gabarits" },
  { id: "formules", titre: "helpadm.formules.title", items: ["helpadm.formules.1"], onglet: "formules" },
  { id: "parametres", titre: "helpadm.parametres.title", items: ["helpadm.parametres.1"], onglet: "parametres" },
  { id: "notifications", titre: "helpadm.notifications.title", items: ["helpadm.notifications.1"], onglet: "notifications" },
  { id: "journal", titre: "helpadm.journal.title", items: ["helpadm.journal.1"], onglet: "journal" },
  { id: "utilisateurs", titre: "helpadm.utilisateurs.title", items: ["helpadm.utilisateurs.1"], onglet: "utilisateurs" },
  { id: "signalements", titre: "helpadm.signalements.title", items: ["helpadm.signalements.1"], onglet: "signalements" },
];

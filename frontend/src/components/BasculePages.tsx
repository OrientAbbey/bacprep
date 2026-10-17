import { BookOpen } from "lucide-react";
import { useT } from "../i18n/I18nProvider";

/** Bouton « Pages » : bascule entre toutes les pages à la suite (défilement) et la lecture page par page. */
export function BasculePages({ pagine, onChange }: { pagine: boolean; onChange: (pagine: boolean) => void }) {
  const t = useT();
  return (
    <button
      type="button"
      aria-pressed={pagine}
      onClick={() => onChange(!pagine)}
      title={pagine ? t("viewer.paged_off_title") : t("viewer.paged_on_title")}
      className={`flex h-9 items-center gap-1.5 rounded-full border border-ink-soft/20 px-3 text-sm font-semibold shadow-md backdrop-blur ${
        pagine ? "bg-ink text-paper" : "bg-paper-raised/90 text-ink hover:bg-highlight-soft"
      }`}
    >
      <BookOpen size={14} strokeWidth={1.75} aria-hidden="true" />
      {t("viewer.paged_toggle")}
    </button>
  );
}

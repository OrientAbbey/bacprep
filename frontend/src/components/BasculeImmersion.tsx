import { Maximize2, Minimize2 } from "lucide-react";
import { useT } from "../i18n/I18nProvider";

/** Bouton « Immersion » : masque l'en-tête, le pied de page et le bloc de métadonnées pour rendre la place à la lecture. */
export function BasculeImmersion({ actif, onChange }: { actif: boolean; onChange: (actif: boolean) => void }) {
  const t = useT();
  const Icone = actif ? Minimize2 : Maximize2;
  return (
    <button
      type="button"
      aria-pressed={actif}
      onClick={() => onChange(!actif)}
      title={actif ? t("viewer.immersion_off_title") : t("viewer.immersion_on_title")}
      className={`flex h-9 items-center gap-1.5 rounded-full border border-ink-soft/20 px-3 text-sm font-semibold shadow-md backdrop-blur ${
        actif ? "bg-ink text-paper" : "bg-paper-raised/90 text-ink hover:bg-highlight-soft"
      }`}
    >
      <Icone size={14} strokeWidth={1.75} aria-hidden="true" />
      {t("viewer.immersion_toggle")}
    </button>
  );
}

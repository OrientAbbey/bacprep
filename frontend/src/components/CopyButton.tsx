import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useT } from "../i18n/I18nProvider";
import { copierTexte } from "../lib/clipboard";

/** Bouton « Copier » d'un message : copie le TEXTE SOURCE (Markdown) avec ses espaces et retours à la ligne,
 *  pas le rendu. Le résultat (copié / échec) est annoncé et disparaît après 2 s. */
export function CopyButton({ text }: { text: string }) {
  const t = useT();
  const [etat, setEtat] = useState<"repos" | "ok" | "echec">("repos");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);

  async function copier() {
    const ok = await copierTexte(text);
    setEtat(ok ? "ok" : "echec");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setEtat("repos"), 2000);
  }

  return (
    <button
      type="button"
      onClick={() => void copier()}
      title={t("copy.aria")}
      aria-label={t("copy.aria")}
      className="relative inline-flex items-center gap-1 font-mono-tag text-[10px] text-slate hover:text-ink after:absolute after:-inset-x-2 after:-inset-y-[3px] after:content-['']"
    >
      {etat === "ok" ? <Check size={11} strokeWidth={2.25} aria-hidden="true" className="text-valide" /> : <Copy size={11} strokeWidth={1.75} aria-hidden="true" />}
      <span aria-live="polite">{etat === "ok" ? t("copy.copied") : etat === "echec" ? t("copy.failed") : t("copy.copy")}</span>
    </button>
  );
}

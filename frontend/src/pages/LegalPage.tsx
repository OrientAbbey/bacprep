import { useT } from "../i18n/I18nProvider";

/** Pages légales courtes (confidentialité, conditions). Texte de départ,
 *  traduit FR/EN ; à faire valider avant diffusion publique. */
export function LegalPage({ kind }: { kind: "privacy" | "terms" }) {
  const t = useT();
  return (
    <article className="mx-auto max-w-2xl space-y-4">
      <h1 className="font-serif-brand text-2xl">{t(kind === "privacy" ? "legal.privacy_title" : "legal.terms_title")}</h1>
      <p className="rounded-md bg-highlight-soft px-3 py-2 text-xs text-ink-soft">{t("legal.draft_notice")}</p>
      <p className="text-sm leading-relaxed text-ink">{t(kind === "privacy" ? "legal.privacy_body" : "legal.terms_body")}</p>
    </article>
  );
}

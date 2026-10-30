import { Check, Link2, Mail, MessageCircle, MessageSquare, Send, Share2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n/I18nProvider";
import type { TranslationKey } from "../i18n/fr";
import { copierTexte } from "../lib/clipboard";
import { type CanalInvitation, liensPartage, lienSite } from "../lib/invitation";
import { useModalFocus } from "../lib/useModalFocus";

const ICONES: Record<CanalInvitation, typeof Mail> = { whatsapp: MessageCircle, facebook: Share2, telegram: Send, sms: MessageSquare, email: Mail };
const LIBELLES: Record<CanalInvitation, TranslationKey> = {
  whatsapp: "invite.whatsapp",
  facebook: "invite.facebook",
  telegram: "invite.telegram",
  sms: "invite.sms",
  email: "invite.email",
};

/** Fenêtre « Inviter des amis » : partage natif du téléphone quand il existe, sinon liens WhatsApp / Facebook / Telegram /
 *  SMS / e-mail, et copie du lien. On partage toujours l'accueil du site. */
export function InviterModal({ onClose }: { onClose: () => void }) {
  const t = useT();
  const dialogRef = useModalFocus<HTMLDivElement>({ open: true, onClose });
  const url = lienSite(window.location.origin);
  const texte = t("invite.message");
  const liens = liensPartage(url, texte, t("invite.email_subject"));
  const peutPartager = typeof navigator !== "undefined" && typeof navigator.share === "function";
  const [copie, setCopie] = useState<"repos" | "ok" | "echec">("repos");
  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (minuteur.current && clearTimeout(minuteur.current)), []);

  async function copier() {
    setCopie((await copierTexte(url)) ? "ok" : "echec");
    if (minuteur.current) clearTimeout(minuteur.current);
    minuteur.current = setTimeout(() => setCopie("repos"), 2500);
  }

  async function partagerNatif() {
    try {
      await navigator.share({ title: t("invite.email_subject"), text: texte, url });
    } catch {
      /* annulé par l'utilisateur (AbortError) ou refusé : rien à signaler */
    }
  }

  const bouton =
    "flex min-h-[44px] items-center gap-2 rounded-lg border border-ink-soft/20 bg-paper px-3 text-sm font-medium text-ink hover:bg-highlight-soft";

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/50 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      {/* `role="dialog"` sur l'élément qui porte la référence : useModalFocus compare les deux pour décider qui reçoit Échap. */}
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={t("invite.title")}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-lg border border-ink-soft/15 bg-paper-raised p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 className="font-serif-brand text-lg">{t("invite.title")}</h2>
          <button type="button" onClick={onClose} aria-label={t("invite.close")} className="rounded p-1 text-slate hover:bg-highlight-soft hover:text-ink">
            <X size={18} strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
        <p className="mt-2 text-sm text-ink-soft">{t("invite.intro")}</p>

        {peutPartager && (
          <button type="button" onClick={() => void partagerNatif()} className="mt-4 flex min-h-[44px] w-full items-center justify-center gap-2 rounded-full bg-ink px-4 text-sm font-medium text-paper hover:opacity-90">
            <Share2 size={16} strokeWidth={1.75} aria-hidden="true" />
            {t("invite.native")}
          </button>
        )}

        <ul className="mt-4 grid grid-cols-2 gap-2">
          {liens.map((l) => {
            const Icone = ICONES[l.canal];
            const nom = t(LIBELLES[l.canal]);
            return (
              <li key={l.canal}>
                <a
                  href={l.href}
                  {...(l.externe ? { target: "_blank", rel: "noopener noreferrer", "aria-label": `${nom}${t("invite.opens_new")}` } : {})}
                  className={bouton}
                >
                  <Icone size={16} strokeWidth={1.75} aria-hidden="true" />
                  {nom}
                </a>
              </li>
            );
          })}
        </ul>

        <label htmlFor="invite-lien" className="mt-4 block font-mono-tag text-[10px] text-ink-soft">
          {t("invite.link_label")}
        </label>
        <div className="mt-1 flex gap-2">
          <input id="invite-lien" readOnly value={url} onFocus={(e) => e.currentTarget.select()} className="min-h-[44px] min-w-0 flex-1 rounded-[2px] border border-ink-soft/25 bg-paper px-3 text-sm" />
          <button type="button" onClick={() => void copier()} className={bouton}>
            {copie === "ok" ? <Check size={16} strokeWidth={2.25} aria-hidden="true" className="text-valide" /> : <Link2 size={16} strokeWidth={1.75} aria-hidden="true" />}
            {t("invite.copy")}
          </button>
        </div>
        <p role="status" aria-live="polite" className="mt-1 min-h-[1.25rem] font-mono-tag text-[10px] text-slate">
          {copie === "ok" ? t("invite.copied") : copie === "echec" ? t("invite.copy_failed") : ""}
        </p>
      </div>
    </div>
  );
}

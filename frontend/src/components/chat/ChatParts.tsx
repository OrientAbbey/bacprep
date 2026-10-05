import { Bot, Clock, Send } from "lucide-react";
import type React from "react";
import { useT } from "../../i18n/I18nProvider";
import { getInitials } from "../../lib/initials";

/** Hauteur maximale (px) de la zone de saisie avant défilement interne. */
export const INPUT_MAX_HEIGHT_PX = 120;

/** Avatar rond : initiales de l'utilisateur, icône robot pour l'assistant. Tokens de couleur adaptatifs
 *  (jamais de fixe) pour rester lisible dans les deux thèmes. */
export function Avatar({ role, nom }: { role: "user" | "assistant"; nom: string }) {
  return (
    <div
      aria-hidden="true"
      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
        role === "user" ? "bg-ink font-mono-tag text-[10px] font-semibold text-paper" : "bg-highlight text-highlight-ink"
      }`}
    >
      {role === "user" ? getInitials(nom) : <Bot size={14} strokeWidth={2} />}
    </div>
  );
}

/** Champ de question + bouton d'envoi, communs aux assistants élève et admin. Zone de TEXTE → rayon
 *  `rounded-[2px]` (le `rounded-2xl` est réservé aux bulles). Pendant une réponse, l'envoi reste possible :
 *  la question part en file d'attente, signalée au-dessus du champ. */
export function MessageComposer({
  inputRef,
  input,
  onChange,
  onKeyDown,
  onSend,
  queueCount,
  placeholder,
  ariaLabel,
}: {
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  input: string;
  onChange: (value: string) => void;
  onKeyDown: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void;
  onSend: () => void;
  queueCount: number;
  placeholder: string;
  ariaLabel: string;
}) {
  const t = useT();
  return (
    <div className="border-t border-ink-soft/15 bg-paper">
      {queueCount > 0 && (
        <p role="status" className="flex items-center gap-1.5 px-3 pt-2 font-mono-tag text-[10px] text-slate">
          <Clock size={11} strokeWidth={1.75} aria-hidden="true" />
          {t("assistant.queued", { n: queueCount })}
        </p>
      )}
      <div className="flex items-end gap-2 p-3">
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          aria-label={ariaLabel}
          rows={1}
          style={{ maxHeight: INPUT_MAX_HEIGHT_PX }}
          className="min-h-[44px] flex-1 resize-none overflow-y-auto rounded-[2px] border border-ink-soft/20 bg-paper-raised px-4 py-2.5 text-sm text-ink outline-none placeholder:text-slate"
        />
        <button
          type="button"
          onClick={onSend}
          disabled={!input.trim()}
          aria-label={t("common.send")}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full verrou-highlight disabled:opacity-40"
        >
          <Send size={18} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

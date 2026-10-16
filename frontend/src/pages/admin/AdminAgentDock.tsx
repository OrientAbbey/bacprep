import { useEffect, useRef, useState } from "react";
import { Bot, Send, X } from "lucide-react";
import { api, ApiError } from "../../api/client";
import { useToast } from "../../components/Toast";
import { authHeaders, purgerSessionExpiree } from "./shared";
import { useT } from "../../i18n/I18nProvider";
import { CopyButton } from "../../components/CopyButton";

interface Action {
  token: string;
  outil: string;
  resume: string;
}
interface Message {
  role: "user" | "assistant";
  content: string;
  actions?: Action[];
  /** Jetons déjà traités (confirmés ou ignorés) — la carte disparaît. */
  traitees?: string[];
}
interface Reponse {
  reponse: string;
  actions: Action[];
  navigation: string | null;
}

/** Assistant de la console, flottant et disponible sur TOUS les onglets.
 *  Il répond aux questions (lecture automatique côté serveur) et PROPOSE des
 *  actions : rien ne s'exécute sans un clic sur « Confirmer ». */
export function AdminAgentDock({
  token,
  onglet,
  onNaviguer,
  onActionFaite,
}: {
  token: string;
  onglet: string;
  onNaviguer: (onglet: string) => void;
  onActionFaite: () => void;
}) {
  const t = useT();
  const { showToast } = useToast();
  const [ouvert, setOuvert] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [saisie, setSaisie] = useState("");
  const [attente, setAttente] = useState(false);
  const bas = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bas.current?.scrollIntoView({ block: "end" });
  }, [messages, ouvert]);

  async function envoyer() {
    const texte = saisie.trim();
    if (!texte || attente) return;
    const historique = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((m) => [...m, { role: "user", content: texte }]);
    setSaisie("");
    setAttente(true);
    try {
      const r = await api.post<Reponse>("/api/admin/assistant/global", { message: texte, onglet, historique }, authHeaders(token));
      setMessages((m) => [...m, { role: "assistant", content: r.reponse || "…", actions: r.actions }]);
      if (r.navigation) onNaviguer(r.navigation);
    } catch (err) {
      if (purgerSessionExpiree(err)) return;
      const detail = err instanceof ApiError && err.status === 429 ? t("adm_dock.limite_d_utilisation_atteinte_reessaie") : t("adm_dock.l_assistant_est_momentanement_indisponible");
      setMessages((m) => [...m, { role: "assistant", content: detail }]);
    } finally {
      setAttente(false);
    }
  }

  function marquer(index: number, tokenAction: string) {
    setMessages((ms) => ms.map((m, i) => (i === index ? { ...m, traitees: [...(m.traitees ?? []), tokenAction] } : m)));
  }

  async function confirmer(index: number, a: Action) {
    try {
      await api.post("/api/admin/assistant/confirm", { token: a.token }, authHeaders(token));
      marquer(index, a.token);
      showToast(`Fait : ${a.resume}`, "success");
      onActionFaite();
    } catch (err) {
      if (purgerSessionExpiree(err)) return;
      showToast(err instanceof ApiError && err.status === 409 ? t("adm_dock.cette_action_a_deja_ete") : t("adm_dock.l_action_a_echoue_ou"), "error");
      marquer(index, a.token);
    }
  }

  if (!ouvert)
    return (
      <button
        type="button"
        onClick={() => setOuvert(true)}
        aria-label={t("adm_dock.ouvrir_l_assistant_de_la")}
        className="fixed bottom-4 left-4 z-40 flex min-h-[44px] items-center gap-2 rounded-full bg-ink px-4 text-sm font-medium text-paper shadow-lg"
      >
        <Bot size={16} strokeWidth={1.75} aria-hidden="true" />
        {t("adm_dock.assistant_console")}
      </button>
    );

  return (
    <section
      role="dialog"
      aria-label={t("adm_dock.assistant_de_la_console")}
      className="fixed bottom-4 left-4 z-40 flex h-[min(34rem,calc(100vh-2rem))] w-[min(24rem,calc(100vw-2rem))] flex-col rounded-lg border border-ink-soft/20 bg-paper-raised shadow-xl"
    >
      <header className="flex items-center justify-between border-b border-ink-soft/15 px-3 py-2">
        <p className="flex items-center gap-2 font-serif-brand text-sm">
          <Bot size={15} strokeWidth={1.75} aria-hidden="true" /> {t("adm_dock.assistant_de_la_console")}
        </p>
        <button type="button" onClick={() => setOuvert(false)} aria-label={t("assistant.fermer_l_assistant")} className="flex h-8 w-8 items-center justify-center rounded-full hover:bg-highlight-soft">
          <X size={16} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </header>

      <div className="flex-1 space-y-3 overflow-y-auto p-3 text-sm" aria-live="polite">
        {messages.length === 0 && (
          <p className="text-xs text-ink-soft">
            {t("adm_dock.pose_une_question_combien_de")}
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <p className={`inline-block max-w-full whitespace-pre-wrap rounded-lg px-3 py-2 text-left ${m.role === "user" ? "bg-ink text-paper" : "bg-paper"}`}>
              {m.content}
            </p>
            {m.role === "assistant" && m.content.trim() && <div className="mt-0.5"><CopyButton text={m.content} /></div>}
            {m.actions?.filter((a) => !m.traitees?.includes(a.token)).map((a) => (
              <div key={a.token} className="mt-2 rounded-lg border border-highlight/50 bg-highlight-soft p-2 text-left text-xs">
                <p className="font-medium">{t("adm_dock.action_proposee")}</p>
                <p className="mt-0.5">{a.resume}</p>
                <div className="mt-2 flex gap-2">
                  <button type="button" onClick={() => void confirmer(i, a)} className="min-h-[36px] rounded-full bg-ink px-4 text-paper">
                    {t("common.confirm")}
                  </button>
                  <button type="button" onClick={() => marquer(i, a.token)} className="min-h-[36px] rounded-full border border-ink-soft/30 px-4">
                    {t("adm_dock.ignorer")}
                  </button>
                </div>
              </div>
            ))}
          </div>
        ))}
        {attente && <p className="text-xs text-slate">{t("adm_dock.l_assistant_reflechit")}</p>}
        <div ref={bas} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void envoyer();
        }}
        className="flex items-center gap-2 border-t border-ink-soft/15 p-2"
      >
        <input
          value={saisie}
          onChange={(e) => setSaisie(e.target.value)}
          maxLength={2000}
          placeholder={t("adm_dock.ta_question_ou_ta_demande")}
          aria-label={t("adm_dock.message_a_l_assistant")}
          className="min-h-[44px] min-w-0 flex-1 rounded-full border border-ink-soft/25 bg-paper px-3 text-sm"
        />
        <button type="submit" disabled={attente || !saisie.trim()} aria-label={t("common.send")} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink text-paper disabled:opacity-50">
          <Send size={16} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </form>
    </section>
  );
}

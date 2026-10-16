import { Avatar, INPUT_MAX_HEIGHT_PX, MessageComposer } from "../../components/chat/ChatParts";
import { Bot, Check, Pencil, Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { assistantSignature, ASSISTANT_TITRE, type Message } from "../../components/AssistantPanel";
import { MarkdownContent } from "../../components/MarkdownContent";
import { dateLongue, heureCourte } from "../../lib/dates";
import { streamAdminAsk, type AdminConversation, type AdminStreamEvent } from "../../lib/streaming";
import { streamWithRetry } from "../../lib/streamWithRetry";
import {
  buildAdminAskPayload,
  extraireModifications,
  resumeEpreuveName,
  type AdminEpreuveSnapshot,
  type ModificationsEpreuve,
} from "../../lib/adminAssistant";
import { useT } from "../../i18n/I18nProvider";
import { CopyButton } from "../../components/CopyButton";


/**
 * Tiroir droit de l'assistant du back-office, ouvert depuis l'onglet
 * Épreuves. Deux modes :
 * - PERSISTÉ (`epreuveId` fourni — épreuve déjà enregistrée) : la
 *   conversation « roulante » de CET admin sur ce dossier est rechargeée à
 *   l'ouverture (`GET /api/admin/assistant/conversation/{id}`), réécrite à
 *   chaque `done` du flux, et « Nouvelle conversation » la purge côté
 *   serveur (`DELETE`).
 * - ÉPHÉMÈRE (épreuve pas encore enregistrée) : la liste des messages vit
 *   dans l'état du composant, perdue à la fermeture ; rien n'est stocké.
 *
 * Le formulaire d'édition est resnapshotté à CHAQUE envoi : la prop `form`
 * (réactualisée par EpreuvesPanel à chaque frappe) est lue au moment de
 * l'appel de l'envoi — jamais un instantané figé au moment de l'ouverture.
 *
 * Fonctionnalités communes aux deux assistants : streaming SSE avec
 * RECONNEXION AUTOMATIQUE (le flux est relancé tel quel, délai croissant,
 * si la connexion s'interrompt sans `done`), horodatage HH:MM des messages
 * (date complète au survol), file d'attente (envoyer pendant une réponse
 * met la question en attente), édition inline d'une question + régénération
 * depuis ce point, et relance de la dernière question en un clic.
 */
export function AdminAssistantPanel({
  form,
  statut,
  epreuveId,
  onClose,
  onAppliquer,
}: {
  /** Formulaire d'édition COURANT (hors `statut`, porté par la prop éponyme). */
  form: Omit<AdminEpreuveSnapshot, "statut">;
  statut: string;
  /** Id de l'épreuve EN SAUVEGARDE : la conversation est persistée côté
   * serveur. Absent = mode éphémère (rien n'est stocké). */
  epreuveId?: string;
  onClose: () => void;
  /** Applique au formulaire d'édition une modification proposée par
   * l'assistant (blocs `modification-sujet`, `modification-corrige`,
   * `modification-form`). */
  onAppliquer: (modifications: ModificationsEpreuve) => void;
}) {
  const t = useT();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [erreurStream, setErreurStream] = useState<string | null>(null);
  const [queue, setQueue] = useState<string[]>([]);
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [enChargement, setEnChargement] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Ref miroir de `messages` : les effects de file d'attente / reconnexion
  // doivent lire l'état le plus récent, jamais une closure figée.
  const messagesRef = useRef<Message[]>([]);
  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  // Annulation de l'échange en cours + frame de fragments en attente, à
  // nettoyer au démontage (même raison que l'assistant élève).
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Mode PERSISTÉ : recharge la conversation roulante de CET admin sur cette
  // épreuve au montage (id, labels, horodatages inclus) — le tiroir rouvre
  // exactement là où on l'avait laissé.
  useEffect(() => {
    if (!epreuveId) return;
    let annule = false;
    setEnChargement(true);
    void (async () => {
      try {
        const { conversation } = await api.get<{ conversation: AdminConversation | null }>(
          `/api/admin/assistant/conversation/${epreuveId}`
        );
        if (annule) return;
        if (conversation) {
          setMessages(
            conversation.messages.map((m) => ({
              role: m.role === "assistant" ? "assistant" : "user",
              content: m.content,
              ts: m.ts,
            }))
          );
        }
      } catch {
        // Conversation introuvable ou serveur injoignable : panneau vide,
        // la première question recréera la conversation côté serveur.
      } finally {
        if (!annule) setEnChargement(false);
      }
    })();
    return () => {
      annule = true;
    };
  }, [epreuveId]);

  // Échap ferme le tiroir (même ergonomie que le panneau de l'élève).
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Focus du champ de saisie dès l'ouverture — la frappe immédiate répond
  // sans clic supplémentaire.
  useEffect(() => {
    const raf = requestAnimationFrame(() => inputRef.current?.focus());
    return () => cancelAnimationFrame(raf);
  }, []);

  // Descente automatique du fil à chaque renvoi/nouvel arrivage.
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  // Le champ de saisie grandit avec son contenu (jusqu'à une hauteur
  // maximale, au-delà de laquelle il devient défilable).
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, INPUT_MAX_HEIGHT_PX)}px`;
  }, [input]);

  function nouvelleConversation() {
    if (sending) return;
    setMessages([]);
    setErreurStream(null);
    setQueue([]);
    // Mode persisté : purge côté serveur (le prochain envoi recrée une
    // conversation vierge). BEST-EFFORT : un échec réseau n'empêche pas
    // d'effacer l'écran — mais alors ne réapparaîtra pas la conversation
    // à la prochaine ouverture du tiroir.
    if (epreuveId) {
      void api.del(`/api/admin/assistant/conversation/${epreuveId}`).catch(() => undefined);
    }
    requestAnimationFrame(() => inputRef.current?.focus());
  }

  /** Soumission depuis le champ de saisie : si une réponse est déjà en
   * cours, la question part en FILE D'ATTENTE (envoyée automatiquement dès
   * la fin de la réponse en cours) au lieu d'être ignorée. */
  function submitQuestion() {
    const text = input.trim();
    if (!text) return;
    if (sending) {
      setQueue((q) => [...q, text]);
      setInput("");
      return;
    }
    setInput("");
    void applyExchange(text, messagesRef.current);
  }

  // Dépilement automatique de la file d'attente.
  useEffect(() => {
    if (sending || queue.length === 0) return;
    const [prochaine, ...restantes] = queue;
    setQueue(restantes);
    void applyExchange(prochaine, messagesRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sending, queue]);

  /** Exécute UN échange complet (question → réponse streamée). `base` =
   * l'état des messages AVANT la question. Rejoignable automatiquement :
   * si le flux s'interrompt SANS `done`, la charge utile FIGÉE du premier
   * envoi (instantané du formulaire inclus) est relancée telle quelle
   * après un délai croissant, jusqu'à 3 tentatives. Les erreurs
   * applicatives du flux et les 4xx ne sont pas relancées. */
  async function applyExchange(question: string, base: Message[]) {
    if (sending) return;
    const payload = buildAdminAskPayload({ ...form, statut }, base, question, epreuveId);
    const nowIso = new Date().toISOString();

    setMessages([...base, { role: "user", content: question, ts: nowIso }, { role: "assistant", content: "", ts: nowIso }]);
    setSending(true);
    setErreurStream(null);

    // Échange annulable : quitter la page admin pendant une réponse stoppait
    // la boucle de réécriture d'état et laissait le serveur produire un
    // échange sans personne pour le recevoir.
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const { signal } = controller;

    const outcome = await streamWithRetry<AdminStreamEvent>({
      signal,
      open: (onEvent, sig) => streamAdminAsk(payload, onEvent, sig),
      onChunk: (fragment) =>
        setMessages((prev) => {
          const messages = [...prev];
          const last = messages[messages.length - 1];
          messages[messages.length - 1] = { ...last, content: last.content + fragment };
          return messages;
        }),
      onRetry: (tentative) => {
        // Nouvelle tentative : toute réponse partielle est remise à zéro.
        setMessages((prev) => [...prev.slice(0, -1), { role: "assistant", content: "", ts: new Date().toISOString() }]);
        setReconnectAttempt(tentative);
      },
      // Mode persisté : le serveur renvoie la conversation mise à jour ; ses messages (ts inclus) sont la
      // source de vérité et remplacent l'état local.
      onDone: (event) => {
        if (!event.conversation) return;
        setMessages(
          event.conversation.messages.map((m) => ({
            role: m.role === "assistant" ? "assistant" : "user",
            content: m.content,
            ts: m.ts,
          }))
        );
      },
    });

    // Annulation (démontage) : ni erreur affichée, ni `sending` remis à faux.
    if (outcome.status === "aborted") return;
    if (abortRef.current === controller) abortRef.current = null;
    setReconnectAttempt(0);
    setSending(false);
    if (outcome.status === "error") setErreurStream(outcome.message);
  }

  /** Réessaye la DERNIÈRE réponse : retire le dernier échange et renvoie
   * la même question. */
  function retryLast() {
    if (sending) return;
    const msgs = messagesRef.current;
    const dernier = msgs[msgs.length - 1];
    if (!dernier || dernier.role !== "assistant") return;
    const question = msgs[msgs.length - 2];
    if (!question || question.role !== "user") return;
    void applyExchange(question.content, msgs.slice(0, -2));
  }

  /** Édition d'une question + régénération à partir de ce point : la
   * conversation est tronquée avant le message édité, qui est renvoyé tel
   * quel. */
  function regenerateFrom(index: number, contenu: string) {
    if (sending) return;
    const msgs = messagesRef.current;
    if (!msgs[index] || msgs[index].role !== "user") return;
    void applyExchange(contenu, msgs.slice(0, index));
  }

  function onInputKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    // Entrée seule envoie (ou met en file d'attente) ; Maj+Entrée insère
    // un saut de ligne.
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion();
    }
  }

  return (
    <>
      {/* Fond assombri : un clic dessus ferme le tiroir. */}
      <div className="fixed inset-0 z-40 bg-ink/25" onClick={onClose} aria-hidden="true" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={ASSISTANT_TITRE}
        className="fixed inset-y-0 right-0 z-50 flex w-[min(420px,100vw)] flex-col bg-paper-raised text-ink shadow-xl"
      >
        <div className="border-b border-ink-soft/15 bg-paper px-4 pt-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="font-serif-brand text-sm leading-tight">{ASSISTANT_TITRE}</h2>
              <p className="font-mono-tag text-[10px] text-slate">
                {assistantSignature()} · back-office · {epreuveId ? t("adm_ai.discussion_enregistree") : t("adm_ai.ephemere_rien_n_est_enregistre")}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                onClick={nouvelleConversation}
                disabled={messages.length === 0 || sending}
                title={t("adm_ai.nouvelle_conversation_efface_l_echange")}
                className="relative flex h-8 items-center gap-1 rounded-full border border-ink-soft/25 px-2.5 font-mono-tag text-[10px] text-ink-soft after:absolute after:-inset-1.5 after:rounded-full after:content-[''] disabled:opacity-40"
              >
                <Plus size={12} strokeWidth={2} aria-hidden="true" />
                {t("adm_ai.nouvelle_conversation")}
              </button>
              <button
                type="button"
                onClick={onClose}
                title={t("assistant.fermer_l_assistant")}
                aria-label={t("assistant.fermer_l_assistant")}
                className="relative p-1 text-ink-soft hover:text-ink after:absolute after:-inset-[9px] after:content-['']"
              >
                <X size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>
          </div>
          {/* Bandeau contexte : rappelle QUELLE épreuve est snapshottée
              (le contenu réel est renvoyé à chaque envoi, jamais figé). */}
          <p className="mt-1.5 pb-2 font-mono-tag text-[10px] text-ink-soft">
            {t("adm_ai.contexte_epreuve_en_cours_resumeepreuvename", { resumeEpreuveName: resumeEpreuveName({ ...form, statut }) })}
          </p>
        </div>

        <div
          ref={scrollRef}
          role="log"
          aria-label={t("assistant.discussion_avec_v0", { v0: ASSISTANT_TITRE })}
          className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4"
        >
          {enChargement && (
            <div className="pt-6 text-center">
              <p className="text-sm text-slate">{t("adm_ai.chargement_de_la_discussion")}</p>
            </div>
          )}

          {messages.length === 0 && !sending && !enChargement && (
            <div className="pt-6 text-center">
              <Bot size={28} strokeWidth={1.5} aria-hidden="true" className="mx-auto text-slate" />
              <p className="mt-2 text-sm font-medium">{t("assistant.pose_ta_premiere_question")}</p>
              <p className="mt-1 text-xs text-slate">
                {t("adm_ai.reprends_un_exercice_verifie_le")}
              </p>
            </div>
          )}

          {messages.map((m, i) => {
            // Bulle d'assistant pré-créée VIDE pendant le streaming :
            // masquée, l'indicateur « génère… » la remplace.
            if (m.role === "assistant" && m.content === "" && sending && i === messages.length - 1) return null;
            const estDernier = i === messages.length - 1;
            return (
              <ChatBubble
                key={`${m.role}-${i}`}
                m={m}
                // Les boutons « Appliquer » n'apparaissent qu'une fois la
                // réponse terminée (le bloc de modification doit être complet).
                onAppliquer={
                  m.role === "assistant" && estDernier && !sending ? onAppliquer : undefined
                }
                estDernier={estDernier}
                enCours={sending}
                onEditer={m.role === "user" && !sending ? (contenu) => regenerateFrom(i, contenu) : undefined}
                onRegenerer={
                  m.role === "assistant" && !sending && estDernier ? retryLast : undefined
                }
              />
            );
          })}

          {sending &&
            messages[messages.length - 1]?.role === "assistant" &&
            messages[messages.length - 1]?.content === "" && (
              <div className="flex items-end gap-2">
                <Avatar role="assistant" nom={assistantSignature()} />
                <p className="text-sm text-slate">
                  {reconnectAttempt > 0
                    ? `Connexion instable — reconnexion (${reconnectAttempt}/3)…`
                    : t("adm_ai.generating", { nom: assistantSignature() })}
                </p>
              </div>
            )}

          {erreurStream && (
            <p
              role="status"
              className="rounded-lg border border-correction/30 bg-correction-soft px-3 py-2 text-sm text-correction"
            >
              {erreurStream}
            </p>
          )}
        </div>

        <MessageComposer
          inputRef={inputRef}
          input={input}
          onChange={setInput}
          onKeyDown={onInputKeyDown}
          onSend={submitQuestion}
          queueCount={queue.length}
          placeholder={t("adm_ai.pose_ta_question_sur_l")}
          ariaLabel={t("adm_ai.question_a_v0", { v0: ASSISTANT_TITRE })}
        />
      </div>
    </>
  );
}

/** Bulle de message : avatar + auteur + horodatage (HH:MM, date complète
 * au survol) + contenu Markdown (rounded-2xl réservé aux bulles par le
 * référentiel). Pour une réponse d'assistant terminée, des boutons
 * « Appliquer » apparaissent sous la bulle si elle contient des blocs de
 * modification (`modification-sujet`, `modification-corrige`,
 * `modification-form`) — un clic remplit la zone de texte ou les champs de
 * métadonnées du formulaire. Les questions de l'admin sont éditables
 * (« Modifier ») et la dernière réponse peut être relancée (« Réessayer »). */
function ChatBubble({
  m,
  onAppliquer,
  estDernier,
  enCours,
  onEditer,
  onRegenerer,
}: {
  m: Message;
  onAppliquer?: (modifications: ModificationsEpreuve) => void;
  estDernier: boolean;
  enCours: boolean;
  onEditer?: (contenu: string) => void;
  onRegenerer?: () => void;
}) {
  const t = useT();
  const isUser = m.role === "user";
  const [editing, setEditing] = useState(false);
  const [editValue, setEditValue] = useState(m.content);
  // Les blocs de modification restent visibles dans le Markdown rendu
  // (aperçu) ; les boutons ne s'affichent que s'il y a un bloc exploitable.
  const modifs = m.role === "assistant" ? extraireModifications(m.content) : {};
  const applicable =
    Boolean(onAppliquer) &&
    (modifs.sujet !== undefined || modifs.corrige !== undefined || modifs.form !== undefined);

  const heure = heureCourte(m.ts);
  const titreDate = dateLongue(m.ts);

  function demarrerEdition() {
    setEditValue(m.content);
    setEditing(true);
  }

  function validerEdition() {
    const contenu = editValue.trim();
    if (!contenu) return;
    setEditing(false);
    onEditer?.(contenu);
  }

  return (
    <div className={`flex items-end gap-2 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
      <Avatar role={m.role} nom={isUser ? "Admin" : assistantSignature()} />
      <div className="min-w-0 max-w-[78%]">
        <p className={`mb-0.5 flex items-center gap-1.5 font-mono-tag text-[10px] text-slate ${isUser ? "flex-row-reverse" : ""}`}>
          <span>{isUser ? "Admin" : assistantSignature()}</span>
          {heure && (
            <span title={titreDate ?? undefined} className="text-slate/70">
              {heure}
            </span>
          )}
        </p>
        {editing ? (
          <div className="rounded-2xl border border-ink-soft/15 bg-paper px-3 py-2">
            <textarea
              value={editValue}
              onChange={(e) => setEditValue(e.target.value)}
              rows={3}
              aria-label={t("assistant.modifier_ta_question")}
              className="w-full resize-y rounded-[2px] border border-ink-soft/20 bg-paper-raised px-3 py-2 text-sm text-ink outline-none"
            />
            <div className="mt-2 flex items-center gap-2">
              <button
                type="button"
                onClick={validerEdition}
                disabled={!editValue.trim()}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-full bg-valide px-4 text-xs font-medium text-paper disabled:opacity-40"
              >
                <Check size={12} strokeWidth={2.5} aria-hidden="true" />
                {t("assistant.valider")}
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-full border border-ink-soft/25 px-4 text-xs text-ink-soft hover:text-ink"
              >
                {t("common.cancel")}
              </button>
            </div>
          </div>
        ) : (
          <div
            className={`rounded-2xl px-3 py-2 ${
              isUser ? "bg-highlight-soft text-ink" : "border border-ink-soft/15 bg-paper text-ink"
            }`}
          >
            <MarkdownContent content={m.content} variant="chat" />
          </div>
        )}
        {!editing && m.content.trim() && (
          <div className="mb-1 mt-0.5 flex flex-wrap gap-x-3">
            <CopyButton text={m.content} />
          </div>
        )}
        {!editing && applicable && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {modifs.sujet !== undefined && (
              <button
                type="button"
                onClick={() => onAppliquer!({ sujet: modifs.sujet })}
                className="flex min-h-[44px] items-center gap-1 rounded-full bg-valide px-3 text-xs font-medium text-paper"
              >
                <Check size={12} strokeWidth={2.5} aria-hidden="true" />
                {t("adm_ai.appliquer_au_sujet")}
              </button>
            )}
            {modifs.corrige !== undefined && (
              <button
                type="button"
                onClick={() => onAppliquer!({ corrige: modifs.corrige })}
                className="flex min-h-[44px] items-center gap-1 rounded-full bg-valide px-3 text-xs font-medium text-paper"
              >
                <Check size={12} strokeWidth={2.5} aria-hidden="true" />
                {t("adm_ai.appliquer_au_corrige")}
              </button>
            )}
            {modifs.form !== undefined && (
              <button
                type="button"
                onClick={() => onAppliquer!({ form: modifs.form })}
                className="flex min-h-[44px] items-center gap-1 rounded-full bg-valide px-3 text-xs font-medium text-paper"
              >
                <Check size={12} strokeWidth={2.5} aria-hidden="true" />
                {t("adm_ai.appliquer_au_formulaire")}
              </button>
            )}
          </div>
        )}
        {!editing && (
          <div className="mt-0.5 flex flex-wrap gap-x-3">
            {isUser && onEditer && (
              <button
                type="button"
                onClick={demarrerEdition}
                title={t("assistant.modifier_ta_question_et_regenerer")}
                className="relative inline-flex items-center gap-1 font-mono-tag text-[10px] text-slate hover:text-ink after:absolute after:-inset-[10px] after:content-['']"
              >
                <Pencil size={11} strokeWidth={1.75} aria-hidden="true" />
                {t("profile.modifier")}
              </button>
            )}
            {!isUser && estDernier && onRegenerer && !enCours && (
              <button
                type="button"
                onClick={onRegenerer}
                title={t("assistant.relancer_la_meme_question")}
                className="relative inline-flex items-center gap-1 font-mono-tag text-[10px] text-slate hover:text-ink after:absolute after:-inset-[10px] after:content-['']"
              >
                <RotateCcw size={11} strokeWidth={1.75} aria-hidden="true" />
                {t("common.retry")}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

import { Avatar, INPUT_MAX_HEIGHT_PX, MessageComposer } from "../../components/chat/ChatParts";
import { Bot, Check, Pencil, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
  conversationPleine,
  estBrouillon,
  nouvelIdConversation,
  type ConversationResume,
  type ModificationFormulaire,
  type ModificationsEpreuve,
} from "../../lib/adminAssistant";
import {
  afficherEdits,
  ecrireAuto,
  extraireEdits,
  lireAuto,
  resumerStats,
  type BlocEdit,
  type CibleEdit,
  type EditAppliquee,
  type ResultatApplication,
} from "../../lib/editsAssistant";
import { useT } from "../../i18n/I18nProvider";
import { CopyButton } from "../../components/CopyButton";


/** Clé d'un message dans `appliques` : rang + texte (le serveur peut renvoyer le même texte à un autre rang). */
const cleMessage = (index: number, contenu: string) => `${index}:${contenu.trim()}`;

/**
 * Tiroir droit de l'assistant du back-office, ouvert depuis l'onglet
 * Épreuves. TOUT est mémorisé côté serveur, par admin :
 * - une épreuve a PLUSIEURS conversations (liste déroulante) ; la plus
 *   récemment active est rouverte à l'ouverture ; « Nouvelle conversation »
 *   n'efface RIEN (l'ancienne reste dans la liste) ; la suppression est
 *   explicite (bouton dédié, avec confirmation) ;
 * - une épreuve pas encore enregistrée a un identifiant de BROUILLON réservé
 *   (`contexteId`) : ses conversations sont déjà persistées et suivent
 *   l'épreuve à sa première sauvegarde (transfert fait par le parent) ;
 * - l'identifiant d'une conversation est tiré ICI (création idempotente côté
 *   serveur : une relance après coupure réseau ne crée pas de doublon).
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
  contexteId,
  dossier,
  sujetActif,
  onClose,
  onAppliquer,
  onAppliquerEdits,
  onAnnuler,
}: {
  /** Formulaire d'édition COURANT (hors `statut`, porté par la prop éponyme). */
  form: Omit<AdminEpreuveSnapshot, "statut">;
  statut: string;
  /** Où ranger les conversations : l'id de l'épreuve enregistrée, sinon l'identifiant de BROUILLON réservé de
   * l'épreuve en cours de création (jamais vide : tout est persisté). */
  contexteId: string;
  onClose: () => void;
  /** Change quand l'éditeur passe à une AUTRE épreuve (pas à la première sauvegarde de la même) : la conversation
   * en cours est alors abandonnée. */
  dossier: number;
  /** `index` du sujet affiché dans l'éditeur (cible d'une modification sans numéro de sujet). */
  sujetActif: number;
  /** Applique au formulaire d'édition une modification proposée par l'assistant sous l'ancienne forme (blocs
   * `modification-sujet`, `modification-corrige`, `modification-form`) : appliquée seulement sur clic. */
  onAppliquer: (modifications: ModificationsEpreuve) => ResultatApplication | null;
  /** Applique directement des blocs `edit …` (hunks SEARCH/REPLACE) et, le cas échéant, un bloc
   * `modification-form`. Renvoie ce qui a été fait (résumé, échecs, identifiant d'annulation). */
  onAppliquerEdits: (blocs: BlocEdit[], formulaire?: ModificationFormulaire) => ResultatApplication;
  /** Annule une application (restaure les textes d'avant) — « modifie » si le contenu a changé depuis. */
  onAnnuler: (id: string) => "ok" | "modifie" | "inconnu";
}) {
  const t = useT();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [erreurStream, setErreurStream] = useState<string | null>(null);
  const [queue, setQueue] = useState<string[]>([]);
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [enChargement, setEnChargement] = useState(false);
  // Conversations de ce contexte (la plus récemment active d'abord) et conversation affichée. Une conversation
  // vierge a déjà son identifiant ; elle n'apparaît dans la liste qu'une fois la première question envoyée.
  const [conversations, setConversations] = useState<ConversationResume[]>([]);
  // Conversations des AUTRES brouillons de cet admin (épreuves abandonnées) : consultables et adoptables depuis une
  // nouvelle épreuve, mais jamais mêlées à celles du brouillon en cours (la première sauvegarde ne transfère que lui).
  const [autresBrouillons, setAutresBrouillons] = useState<ConversationResume[]>([]);
  const [convId, setConvId] = useState(nouvelIdConversation);
  const convIdRef = useRef(convId);
  const changerConversation = (id: string) => {
    convIdRef.current = id;
    setConvId(id);
  };
  // Application automatique des modifications proposées (réglage mémorisé) ; coupée = boutons « Appliquer ».
  const [auto, setAuto] = useState(lireAuto);
  // Ce qui a été appliqué, par message de l'assistant de CETTE session (clé : rang + texte). Un message rechargé
  // depuis l'historique n'y figure jamais : il n'est donc jamais réappliqué automatiquement.
  const [appliques, setAppliques] = useState<Record<string, { resultat: ResultatApplication; etat: "applique" | "annule" | "impossible" }>>({});
  // Tiroir non modal sur grand écran : l'éditeur reste visible et utilisable pendant que l'assistant le modifie.
  const [grandEcran, setGrandEcran] = useState(() => window.matchMedia("(min-width: 768px)").matches);
  const tiroirRef = useRef<HTMLDivElement>(null);
  const autoRef = useRef(auto);
  const appliquerEditsRef = useRef(onAppliquerEdits);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Ref miroir de `messages` : les effects de file d'attente / reconnexion
  // doivent lire l'état le plus récent, jamais une closure figée.
  const messagesRef = useRef<Message[]>([]);
  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);
  // Les callbacks du parent sont relus au moment de l'application (fin du flux), jamais une closure figée.
  useEffect(() => {
    autoRef.current = auto;
    appliquerEditsRef.current = onAppliquerEdits;
  });
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 768px)");
    const maj = () => setGrandEcran(mq.matches);
    mq.addEventListener("change", maj);
    return () => mq.removeEventListener("change", maj);
  }, []);

  // Annulation de l'échange en cours + frame de fragments en attente, à
  // nettoyer au démontage (même raison que l'assistant élève).
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Autre épreuve (ou « Nouvelle épreuve ») pendant que le tiroir est ouvert — possible depuis qu'il n'est plus modal
  // sur grand écran : on repart d'une conversation vide, sans jamais mêler le contexte de deux épreuves. La première
  // sauvegarde d'une épreuve (même dossier, identifiant attribué) garde, elle, la conversation en cours.
  const dossierPrecedent = useRef(dossier);
  useEffect(() => {
    if (dossierPrecedent.current === dossier) return;
    dossierPrecedent.current = dossier;
    abortRef.current?.abort();
    abortRef.current = null;
    changerConversation(nouvelIdConversation());
    setMessages([]);
    setAppliques({});
    setQueue([]);
    setErreurStream(null);
    setReconnectAttempt(0);
    setSending(false);
  }, [dossier]);

  const versMessages = (c: AdminConversation): Message[] =>
    c.messages.map((m) => ({ role: m.role === "assistant" ? "assistant" : "user", content: m.content, ts: m.ts }));

  // Au montage et quand le contexte change (autre épreuve, ou brouillon → épreuve à la première sauvegarde) :
  // liste des conversations de CET admin. On garde la conversation affichée si elle y figure (cas du transfert à
  // la première sauvegarde) ; sinon on rouvre la plus récemment active — le tiroir reprend là où on l'a laissé.
  useEffect(() => {
    let annule = false;
    setEnChargement(true);
    void (async () => {
      try {
        const { conversations: liste } = await api.get<{ conversations: ConversationResume[] }>(
          `/api/admin/assistant/conversations/${contexteId}`
        );
        if (annule) return;
        setConversations(liste);
        if (estBrouillon(contexteId)) {
          const { conversations: tous } = await api.get<{ conversations: ConversationResume[] }>("/api/admin/assistant/brouillons");
          if (annule) return;
          setAutresBrouillons(tous.filter((c) => c.epreuve_id !== contexteId));
        } else {
          setAutresBrouillons([]);
        }
        const garder = liste.some((c) => c.id === convIdRef.current) && messagesRef.current.length > 0;
        if (!garder && liste.length > 0 && messagesRef.current.length === 0) {
          const { conversation } = await api.get<{ conversation: AdminConversation | null }>(`/api/admin/assistant/conv/${liste[0].id}`);
          if (annule || !conversation) return;
          changerConversation(conversation.id);
          setMessages(versMessages(conversation));
        }
      } catch {
        // Serveur injoignable : panneau vide, la première question créera la conversation.
      } finally {
        if (!annule) setEnChargement(false);
      }
    })();
    return () => {
      annule = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contexteId]);

  // Échap ferme le tiroir (même ergonomie que le panneau de l'élève).
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      // Non modal (grand écran) : Échap pressé dans un champ de l'éditeur derrière (le tiroir n'en est pas le
      // propriétaire) ne doit pas fermer l'assistant ; depuis le tiroir ou la page, il le ferme.
      const cible = e.target as HTMLElement | null;
      if (grandEcran && cible && !tiroirRef.current?.contains(cible) && cible.closest?.("input, textarea, select, [contenteditable='true']")) return;
      onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, grandEcran]);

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

  /** Repart d'une page blanche SANS rien supprimer : la conversation en cours reste dans la liste. */
  function nouvelleConversation() {
    if (sending) return;
    changerConversation(nouvelIdConversation());
    setMessages([]);
    setAppliques({});
    setErreurStream(null);
    setQueue([]);
    requestAnimationFrame(() => inputRef.current?.focus());
  }

  /** Ouvre une conversation de la liste (ses messages sont relus sur le serveur). */
  async function ouvrirConversation(id: string) {
    if (sending || id === convIdRef.current) return;
    try {
      const { conversation } = await api.get<{ conversation: AdminConversation | null }>(`/api/admin/assistant/conv/${id}`);
      if (!conversation) {
        setConversations((l) => l.filter((c) => c.id !== id));
        setAutresBrouillons((l) => l.filter((c) => c.id !== id));
        return;
      }
      changerConversation(conversation.id);
      setMessages(versMessages(conversation));
      setAppliques({});
      setErreurStream(null);
      setQueue([]);
    } catch {
      setErreurStream(t("adm_ai.conversation_illisible"));
    }
  }

  /** Suppression EXPLICITE (confirmée) de la conversation affichée ; on rouvre alors la suivante, ou une page blanche. */
  async function supprimerConversation() {
    const courante = [...conversations, ...autresBrouillons].find((c) => c.id === convIdRef.current);
    if (sending || !courante) return;
    if (!window.confirm(t("adm_ai.supprimer_confirmation", { titre: courante.label }))) return;
    try {
      await api.del(`/api/admin/assistant/conv/${courante.id}`);
    } catch {
      setErreurStream(t("adm_ai.suppression_impossible"));
      return;
    }
    const restantes = conversations.filter((c) => c.id !== courante.id);
    setConversations(restantes);
    setAutresBrouillons((l) => l.filter((c) => c.id !== courante.id));
    if (restantes.length > 0) {
      changerConversation("");
      await ouvrirConversation(restantes[0].id);
    } else {
      nouvelleConversation();
    }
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
    // Le serveur refuse au-delà de 200 messages : on le dit AVANT d'envoyer (et de perdre la question).
    if (conversationPleine(base.length)) {
      setErreurStream(t("adm_ai.conversation_pleine"));
      return;
    }
    const payload = buildAdminAskPayload({ ...form, statut, sujetActif }, base, question, contexteId, convIdRef.current);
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

    let texteRecu = ""; // réponse complète de CET échange : seule source d'une application automatique
    const outcome = await streamWithRetry<AdminStreamEvent>({
      signal,
      open: (onEvent, sig) => streamAdminAsk(payload, onEvent, sig),
      onChunk: (fragment) => {
        texteRecu += fragment;
        setMessages((prev) => {
          const messages = [...prev];
          const last = messages[messages.length - 1];
          messages[messages.length - 1] = { ...last, content: last.content + fragment };
          return messages;
        });
      },
      onRetry: (tentative) => {
        // Nouvelle tentative : toute réponse partielle est remise à zéro.
        texteRecu = "";
        setMessages((prev) => [...prev.slice(0, -1), { role: "assistant", content: "", ts: new Date().toISOString() }]);
        setReconnectAttempt(tentative);
      },
      // Mode persisté : le serveur renvoie la conversation mise à jour ; ses messages (ts inclus) sont la
      // source de vérité et remplacent l'état local.
      onDone: (event) => {
        const c = event.conversation;
        if (!c) return;
        setMessages(versMessages(c));
        // La liste suit sans rechargement : cette conversation passe en tête (la plus récemment active).
        setConversations((liste) => [
          { id: c.id, epreuve_id: contexteId, label: c.label, nb_messages: c.messages.length, created_at: c.created_at ?? null, updated_at: c.updated_at ?? null },
          ...liste.filter((x) => x.id !== c.id),
        ]);
        // Une conversation d'un ancien brouillon poursuivie ici est ADOPTÉE par l'épreuve en cours (côté serveur).
        setAutresBrouillons((l) => l.filter((x) => x.id !== c.id));
      },
    });

    // Annulation (démontage) : ni erreur affichée, ni `sending` remis à faux.
    if (outcome.status === "aborted") return;
    if (abortRef.current === controller) abortRef.current = null;
    setReconnectAttempt(0);
    setSending(false);
    if (outcome.status === "error") setErreurStream(outcome.message);
    // Réponse TERMINÉE (jamais pendant le flux, jamais une réponse tronquée par une erreur) : application directe.
    if (outcome.status === "done" && autoRef.current) {
      const blocs = extraireEdits(texteRecu);
      const formulaire = extraireModifications(texteRecu).form;
      if (blocs.length > 0 || formulaire) {
        const resultat = appliquerEditsRef.current(blocs, formulaire);
        setAppliques((prev) => ({ ...prev, [cleMessage(base.length + 1, texteRecu)]: { resultat, etat: "applique" } }));
      }
    }
  }

  /** Application manuelle (réglage automatique coupé, ou ancien format de bloc) : mémorise le résultat du message. */
  function appliquerManuellement(index: number, contenu: string, faire: () => ResultatApplication | null) {
    const resultat = faire();
    if (resultat) setAppliques((prev) => ({ ...prev, [cleMessage(index, contenu)]: { resultat, etat: "applique" } }));
  }

  function annuler(cle: string, id: string) {
    const r = onAnnuler(id);
    setAppliques((prev) => ({ ...prev, [cle]: { ...prev[cle], etat: r === "ok" ? "annule" : "impossible" } }));
  }

  function changerAuto(valeur: boolean) {
    setAuto(valeur);
    ecrireAuto(valeur);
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
      {/* Fond assombri (petit écran seulement) : un clic dessus ferme le tiroir. Sur grand écran le tiroir n'est PAS
          modal : l'éditeur reste visible et utilisable pendant que l'assistant le modifie. */}
      {!grandEcran && <div className="fixed inset-0 z-40 bg-ink/25" onClick={onClose} aria-hidden="true" />}
      <div
        ref={tiroirRef}
        role="dialog"
        aria-modal={!grandEcran}
        aria-label={ASSISTANT_TITRE}
        className="fixed inset-y-0 right-0 z-50 flex w-[min(420px,100vw)] flex-col bg-paper-raised text-ink shadow-xl"
      >
        <div className="border-b border-ink-soft/15 bg-paper px-4 pt-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="font-serif-brand text-sm leading-tight">{ASSISTANT_TITRE}</h2>
              <p className="font-mono-tag text-[10px] text-slate">
                {assistantSignature()} · back-office · {t("adm_ai.discussion_enregistree")}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                onClick={nouvelleConversation}
                disabled={messages.length === 0 || sending}
                title={t("adm_ai.nouvelle_conversation_aide")}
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
          <p className="mt-1.5 font-mono-tag text-[10px] text-ink-soft">
            {t("adm_ai.contexte_epreuve_en_cours_resumeepreuvename", { resumeEpreuveName: resumeEpreuveName({ ...form, statut }, t("adm_ai.epreuve_en_cours")) })}
          </p>
          {/* Mémoire : toutes les conversations de cette épreuve (ou de son brouillon), la plus récente d'abord. */}
          <div className="flex items-center gap-1.5 pb-1">
            <select
              aria-label={t("adm_ai.conversations")}
              value={[...conversations, ...autresBrouillons].some((c) => c.id === convId) ? convId : ""}
              onChange={(e) => e.target.value && void ouvrirConversation(e.target.value)}
              disabled={sending || conversations.length + autresBrouillons.length === 0}
              className="min-h-[44px] min-w-0 flex-1 rounded-[2px] border border-ink-soft/25 bg-paper px-2 text-xs text-ink disabled:opacity-60"
            >
              {![...conversations, ...autresBrouillons].some((c) => c.id === convId) && (
                <option value="">
                  {conversations.length + autresBrouillons.length === 0 ? t("adm_ai.aucune_conversation") : t("adm_ai.nouvelle_conversation_option")}
                </option>
              )}
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} · {c.updated_at ? new Date(c.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : ""}
                </option>
              ))}
              {autresBrouillons.length > 0 && (
                <optgroup label={t("adm_ai.brouillons_precedents")}>
                  {autresBrouillons.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} · {c.updated_at ? new Date(c.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : ""}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            <button
              type="button"
              onClick={() => void supprimerConversation()}
              disabled={sending || ![...conversations, ...autresBrouillons].some((c) => c.id === convId)}
              title={t("adm_ai.supprimer_conversation")}
              aria-label={t("adm_ai.supprimer_conversation")}
              className="relative flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-ink-soft/25 text-ink-soft hover:text-correction disabled:opacity-40"
            >
              <Trash2 size={15} strokeWidth={1.75} aria-hidden="true" />
            </button>
          </div>
          <label
            title={t("adm_ai.application_auto_aide")}
            className="flex min-h-[44px] cursor-pointer items-center gap-2 text-xs text-ink-soft"
          >
            <input
              type="checkbox"
              role="switch"
              checked={auto}
              onChange={(e) => changerAuto(e.target.checked)}
              className="h-4 w-4 shrink-0 accent-ink"
            />
            {t("adm_ai.application_auto")}
          </label>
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
            const cle = cleMessage(i, m.content);
            const app = m.role === "assistant" ? appliques[cle] : undefined;
            // Boutons « Appliquer » : seulement sur la dernière réponse, une fois terminée (blocs complets).
            const manuel = m.role === "assistant" && estDernier && !sending;
            return (
              <ChatBubble
                key={`${m.role}-${i}`}
                m={m}
                resultat={app?.resultat}
                etatApplication={app?.etat}
                onAnnulerApplication={app ? () => annuler(cle, app.resultat.id) : undefined}
                onAppliquerEdits={
                  manuel ? (blocs, formulaire) => appliquerManuellement(i, m.content, () => onAppliquerEdits(blocs, formulaire)) : undefined
                }
                onAppliquer={manuel ? (modifs) => appliquerManuellement(i, m.content, () => onAppliquer(modifs)) : undefined}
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
  onAppliquerEdits,
  resultat,
  etatApplication,
  onAnnulerApplication,
  estDernier,
  enCours,
  onEditer,
  onRegenerer,
}: {
  m: Message;
  onAppliquer?: (modifications: ModificationsEpreuve) => void;
  onAppliquerEdits?: (blocs: BlocEdit[], formulaire?: ModificationFormulaire) => void;
  resultat?: ResultatApplication;
  etatApplication?: "applique" | "annule" | "impossible";
  onAnnulerApplication?: () => void;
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
    (modifs.sujet !== undefined || modifs.corrige !== undefined || (modifs.form !== undefined && !resultat));
  // Blocs `edit …` complets (hunks SEARCH/REPLACE) : appliqués automatiquement ; ce bouton sert au repli manuel.
  const blocsEdit = useMemo(() => (m.role === "assistant" ? extraireEdits(m.content) : []), [m.role, m.content]);
  const editsApplicables =
    Boolean(onAppliquerEdits) && !resultat && (blocsEdit.some((b) => !b.incomplet) || modifs.form !== undefined);
  const titreEdit = (cible: CibleEdit, rang: number | null, _n: number, incomplet: boolean) =>
    (rang === null
      ? t(cible === "sujet" ? "adm_ai.edit_sujet_affiche" : "adm_ai.edit_corrige_affiche")
      : t(cible === "sujet" ? "adm_ai.edit_sujet" : "adm_ai.edit_corrige", { rang })) +
    (incomplet ? ` ${enCours ? t("adm_ai.edit_en_cours") : t("adm_ai.edit_incomplete")}` : "");
  // Les marqueurs SEARCH/REPLACE bruts sont remplacés par un diff lisible (la copie, elle, garde le texte exact).
  const contenuAffiche = useMemo(
    () => (m.role === "assistant" && blocsEdit.length ? afficherEdits(m.content, titreEdit) : m.content),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [m.role, m.content, blocsEdit, enCours]
  );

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
            <span title={titreDate ?? undefined} className="text-slate">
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
            <MarkdownContent content={contenuAffiche} variant="chat" />
          </div>
        )}
        {!editing && m.content.trim() && (
          <div className="mb-1 mt-0.5 flex flex-wrap gap-x-3">
            <CopyButton text={m.content} />
          </div>
        )}
        {!editing && resultat && (
          <ResumeApplication resultat={resultat} etat={etatApplication ?? "applique"} onAnnuler={onAnnulerApplication} />
        )}
        {!editing && editsApplicables && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => onAppliquerEdits!(blocsEdit, modifs.form)}
              className="flex min-h-[44px] items-center gap-1 rounded-full bg-valide px-3 text-xs font-medium text-paper"
            >
              <Check size={12} strokeWidth={2.5} aria-hidden="true" />
              {t("adm_ai.appliquer_modifications")}
            </button>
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
            {modifs.form !== undefined && !resultat && (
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

/** Sous un message : ce que l'assistant a modifié (lignes ajoutées/retirées par texte), les modifications qui n'ont
 *  pas pu être appliquées (par hunk) et le bouton Annuler. */
function ResumeApplication({
  resultat,
  etat,
  onAnnuler,
}: {
  resultat: ResultatApplication;
  etat: "applique" | "annule" | "impossible";
  onAnnuler?: () => void;
}) {
  const t = useT();
  const cible = (e: Pick<EditAppliquee, "cible">) => t(e.cible === "sujet" ? "adm_ai.cible_sujet" : "adm_ai.cible_corrige");
  const echecs = resultat.edits.flatMap((e) =>
    e.echecs.map((x) => {
      const ou = { cible: cible(e), rang: e.rang, n: x.hunk };
      const cle = x.erreur === "introuvable" ? "adm_ai.echec_introuvable" : x.erreur === "ambigu" ? "adm_ai.echec_ambigu" : "adm_ai.echec_search_vide";
      return t(cle, { ...ou, occ: x.occurrences ?? 0 });
    })
  );
  for (const ig of resultat.ignores) {
    echecs.push(ig.motif === "incomplet" ? t("adm_ai.echec_incomplet") : t("adm_ai.echec_rang", { rang: ig.rang ?? 0 }));
  }
  const modifies = resultat.edits.filter((e) => e.apres !== e.avant);
  return (
    <div className="mt-1.5 space-y-1 rounded-lg border border-ink-soft/15 bg-paper px-3 py-2 text-xs" data-testid="assistant-resume">
      {etat === "annule" ? (
        <p className="text-ink-soft">{t("adm_ai.annule")}</p>
      ) : (
        <>
          {modifies.map((e) => (
            <p key={`${e.index}-${e.cible}`} className="flex items-center gap-1 text-ink">
              <Check size={12} strokeWidth={2.5} aria-hidden="true" className="shrink-0 text-valide" />
              {t("adm_ai.applique_edit", { cible: cible(e), rang: e.rang, stats: resumerStats(e.plus, e.moins) })}
            </p>
          ))}
          {resultat.champs.length > 0 && (
            <p className="flex items-center gap-1 text-ink">
              <Check size={12} strokeWidth={2.5} aria-hidden="true" className="shrink-0 text-valide" />
              {t("adm_ai.applique_formulaire", { champs: resultat.champs.join(", ") })}
            </p>
          )}
          {!resultat.modifie && echecs.length === 0 && <p className="text-ink-soft">{t("adm_ai.aucun_changement")}</p>}
        </>
      )}
      {etat === "applique" &&
        echecs.map((m, i) => (
          <p key={i} className="text-correction">
            {m}
          </p>
        ))}
      {etat === "impossible" && <p className="text-correction">{t("adm_ai.annulation_impossible")}</p>}
      {etat !== "annule" && resultat.modifie && onAnnuler && (
        <button
          type="button"
          onClick={onAnnuler}
          className="relative inline-flex min-h-[44px] items-center gap-1 font-mono-tag text-[10px] text-slate hover:text-ink"
        >
          <RotateCcw size={11} strokeWidth={1.75} aria-hidden="true" />
          {t("adm_ai.annuler")}
        </button>
      )}
    </div>
  );
}

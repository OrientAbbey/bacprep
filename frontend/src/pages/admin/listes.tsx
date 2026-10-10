import { useCallback, useEffect, useRef, useState } from "react";
import { Search } from "lucide-react";
import { api } from "../../api/client";
import { Skeleton } from "../../components/Skeleton";
import { Spinner } from "../../components/Spinner";
import { useT } from "../../i18n/I18nProvider";
import { authHeaders, purgerSessionExpiree } from "./shared";

type Params = Record<string, string | number | boolean | undefined | null>;

/** Liste paginée côté serveur (`limit`/`offset`) qui se recharge quand les filtres changent. La recherche
 *  textuelle est différée de 300 ms (une requête par pause de frappe, pas par touche) et une réponse arrivée
 *  trop tard pour des filtres périmés est ignorée. `aSuite` = la dernière page était pleine. */
export function useListePaginee<T>({
  chemin,
  params,
  token,
  taillePage = 50,
}: {
  chemin: string;
  params: Params;
  token: string;
  taillePage?: number;
}) {
  const [items, setItems] = useState<T[] | null>(null);
  const [erreur, setErreur] = useState(false);
  const [enCours, setEnCours] = useState(false);
  const [aSuite, setASuite] = useState(false);
  const jeton = useRef(0);

  const cle = JSON.stringify(params);
  const [cleActive, setCleActive] = useState(cle);
  useEffect(() => {
    const id = setTimeout(() => setCleActive(cle), 300);
    return () => clearTimeout(id);
  }, [cle]);

  const charger = useCallback(
    async (offset: number) => {
      const mon = ++jeton.current;
      setEnCours(true);
      setErreur(false);
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(JSON.parse(cleActive) as Params)) if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
      qs.set("limit", String(taillePage));
      qs.set("offset", String(offset));
      try {
        const page = await api.get<T[]>(`${chemin}?${qs}`, authHeaders(token));
        if (mon !== jeton.current) return; // filtres changés entre-temps
        setItems((prev) => (offset === 0 || !prev ? page : [...prev, ...page]));
        setASuite(page.length === taillePage);
      } catch (err) {
        if (mon !== jeton.current) return;
        if (!purgerSessionExpiree(err)) setErreur(true);
      } finally {
        if (mon === jeton.current) setEnCours(false);
      }
    },
    [chemin, cleActive, taillePage, token]
  );

  useEffect(() => {
    void charger(0);
  }, [charger]);

  return {
    items,
    erreur,
    enCours,
    aSuite,
    recharger: () => charger(0),
    chargerPlus: () => charger(items?.length ?? 0),
  };
}

/** Barre de filtres : champ de recherche + filtres (enfants) + résumé du nombre d'éléments affichés. */
export function BarreFiltres({
  q,
  onQ,
  etiquette,
  children,
  resume,
}: {
  q: string;
  onQ: (v: string) => void;
  etiquette: string;
  children?: React.ReactNode;
  resume?: string;
}) {
  const t = useT();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative min-w-[12rem] flex-1">
        <Search size={15} strokeWidth={1.75} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate" />
        <input
          type="search"
          value={q}
          onChange={(e) => onQ(e.target.value)}
          maxLength={60}
          aria-label={etiquette}
          placeholder={t("adm_list.search")}
          className="min-h-[40px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised pl-9 pr-3 text-sm"
        />
      </div>
      {children}
      {resume && <p className="ml-auto font-mono-tag text-[10px] text-slate">{resume}</p>}
    </div>
  );
}

export function FiltreSelect({
  etiquette,
  valeur,
  onChange,
  options,
}: {
  etiquette: string;
  valeur: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <select
      aria-label={etiquette}
      value={valeur}
      onChange={(e) => onChange(e.target.value)}
      className="min-h-[40px] rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

/** Zone à HAUTEUR FIXE : la liste défile à l'intérieur, la page garde une longueur stable. Focusable au clavier. */
export function ZoneDefilante({ etiquette, children }: { etiquette: string; children: React.ReactNode }) {
  return (
    <div
      role="region"
      aria-label={etiquette}
      tabIndex={0}
      className="max-h-[min(60vh,36rem)] min-h-[6rem] space-y-3 overflow-y-auto overscroll-contain rounded-lg pr-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-highlight"
    >
      {children}
    </div>
  );
}

export function PiedListe({ aSuite, enCours, onPlus }: { aSuite: boolean; enCours: boolean; onPlus: () => void }) {
  const t = useT();
  if (!aSuite) return null;
  return (
    <div className="flex justify-center pt-1">
      <button
        type="button"
        onClick={onPlus}
        disabled={enCours}
        className="flex min-h-[40px] items-center gap-2 rounded-full border border-ink-soft/25 px-5 text-sm disabled:opacity-60"
      >
        {enCours && <Spinner />}
        {t("adm_list.load_more")}
      </button>
    </div>
  );
}

export function ListeSqueleton() {
  return (
    <div className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
      {Array.from({ length: 5 }).map((_, i) => (
        <Skeleton key={i} className={`h-4 ${i % 2 === 0 ? "w-full" : "w-2/3"}`} />
      ))}
    </div>
  );
}

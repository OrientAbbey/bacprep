import { useEffect, useRef, useState } from "react";
import { FileUp } from "lucide-react";
import { api, ApiError } from "../../api/client";
import { ImportJob } from "../../api/types";
import { useToast } from "../../components/Toast";
import { Stat } from "./StatsPanel";
import { authHeaders } from "./shared";
import { useT, currentLocale } from "../../i18n/I18nProvider";
import { Rich } from "../../components/Rich";

/** Zone d'import massif : upload d'un dossier compressé (.zip) organisé
 * {annee}/{classe}/{matiere}/*.md, traitement en tâche de fond par le même
 * moteur que le script CLI `python -m app.scripts.importer`, puis rapport
 * détaillé (créées, doublons, métadonnées manquantes, erreurs). */
export function ImportPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const logsRef = useRef<HTMLPreElement>(null);

  // Défilement automatique de la console de logs vers la dernière ligne
  // tant que le job est en cours.
  useEffect(() => {
    if (job?.status === "pending" || job?.status === "running") {
      logsRef.current?.scrollTo({ top: logsRef.current.scrollHeight });
    }
  }, [job?.logs?.length, job?.status]);

  async function loadJobs() {
    try {
      const list = await api.get<ImportJob[]>("/api/admin/import/jobs", authHeaders(token));
      setJobs(list);
    } catch {
      /* silencieux : la liste est un confort, pas un besoin critique */
    }
  }

  useEffect(() => {
    loadJobs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Polling du job en cours tant qu'il n'est pas terminé.
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "error") return;
    const timer = setInterval(async () => {
      try {
        const fresh = await api.get<ImportJob>(`/api/admin/import/jobs/${job.id}`, authHeaders(token));
        setJob(fresh);
        if (fresh.status === "done" || fresh.status === "error") loadJobs();
      } catch {
        /* retente au prochain tick */
      }
    }, 1500);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.id, job?.status]);

  async function startImport() {
    if (!file) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await api.upload<{ job_id: string }>("/api/admin/import", fd, authHeaders(token));
      setJob({
        id: res.job_id,
        filename: file.name,
        status: "pending",
        created_at: new Date().toISOString(),
        finished_at: null,
        report: {},
        logs: [],
      });
      showToast(t("adm_import.import_lance_traitement_en_cours"), "success");
    } catch (err) {
      if (err instanceof ApiError) showToast(t("adm_import.import_refuse_stringify", { stringify: JSON.stringify(err.detail) }), "error");
      else showToast(t("adm_import.echec_de_l_envoi_de"), "error");
    } finally {
      setUploading(false);
    }
  }

  const report = job?.report;

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
        <h2 className="font-serif-brand text-lg">{t("adm_import.importer_un_dossier_d_epreuves")}</h2>
        <p className="mt-1 text-sm text-ink-soft">
          {t("adm_import.compresse_un_dossier_organise_puis")}
        </p>
        <pre className="mt-2 overflow-x-auto rounded-lg bg-paper p-3 font-mono text-xs text-ink-soft">
{t("adm_import.mon_dossier_2023_terminale_mathematiques")}
        </pre>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-ink-soft">
          <li>Uniquement des fichiers Markdown (<code>{t("adm_import.md")}</code>) et des images — pas de PDF.</li>
          <li>
            Nom de fichier contenant <code>{t("adm_import.corrige")}</code> → corrigé, sinon sujet. La série est extraite
            du nom (<code>{t("adm_import.serie_d")}</code>, <code>{t("adm_import.bac_d")}</code>…).
          </li>
          <li>
            {t("adm_import.les_doublons_contenu_identique_sont")}
          </li>
          <li>Les épreuves importées arrivent en <strong>{t("adm_import.brouillon")}</strong> : à relire puis publier.</li>
          <li>
            Alternative en ligne de commande sur le serveur :{" "}
            <code>{t("adm_import.python_m_app_scripts_importer")}</code>.
          </li>
        </ul>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="cursor-pointer">
            <span className="flex min-h-[40px] items-center gap-2 rounded-full border border-ink-soft/25 px-4 text-sm hover:border-highlight/50">
              <FileUp size={16} strokeWidth={1.75} aria-hidden="true" />
              {file ? file.name : t("adm_import.choisir_une_archive_zip")}
            </span>
            <input
              type="file"
              accept=".zip"
              className="hidden"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <button
            onClick={startImport}
            disabled={!file || uploading}
            className="min-h-[44px] rounded-full bg-ink px-5 text-sm text-paper disabled:opacity-50"
          >
            {uploading ? t("adm_import.sending") : t("adm_import.start")}
          </button>
        </div>
      </div>

      {job && (
        <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
          <div className="flex items-center justify-between">
            <h3 className="font-serif-brand text-lg">
              Job <span className="font-mono-tag text-xs">{job.id.slice(0, 8)}</span> — {job.filename}
            </h3>
            <span
              className={`rounded-full px-3 py-1 font-mono-tag text-[10px] ${
                job.status === "done"
                  ? "bg-valide-soft text-valide"
                  : job.status === "error"
                  ? "bg-correction-soft text-correction"
                  : "bg-highlight-soft text-ink"
              }`}
            >
              {job.status === "pending" && "En attente…"}
              {job.status === "running" && "Traitement en cours…"}
              {job.status === "done" && t("adm_import.termine")}
              {job.status === "error" && "Erreur"}
            </span>
          </div>

          {report && (job.status === "done" || job.status === "error") && (
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label={t("adm_import.fichiers_analyses")} value={String(report.analyses ?? 0)} />
              <Stat label={t("adm_import.epreuves_creees")} value={String(report.epreuves_creees ?? 0)} />
              <Stat label={t("adm_import.images_importees")} value={String(report.images_importees ?? 0)} />
              <Stat label={t("adm_import.doublons_ignores")} value={String(report.doublons?.length ?? 0)} />
            </div>
          )}

          {/* Console de journal en direct : lignes accumulées par la tâche
              de fond (polling 1,5 s), affichées pendant l'exécution ET
              conservées après la fin pour relecture. Défilement auto vers
              la dernière ligne tant que le job tourne. */}
          {job.logs && job.logs.length > 0 && (
            <pre
              ref={logsRef}
              className="mt-4 max-h-48 overflow-y-auto rounded-lg bg-margin p-3 font-mono text-xs leading-relaxed text-margin-text"
              aria-label={t("adm_import.journal_d_execution_de_l")}
            >
              {job.logs.map((ligne, i) => (
                <span key={i} className={ligne.startsWith("ERREUR") ? "text-correction" : undefined}>
                  {ligne}
                  {"\n"}
                </span>
              ))}
            </pre>
          )}

          {report?.metadonnees_manquantes && report.metadonnees_manquantes.length > 0 && (
            <div className="mt-4">
              <p className="font-mono-tag text-[10px] text-correction">{t("adm_import.metadonnees_insuffisantes")}</p>
              <ul className="mt-1 list-disc pl-5 text-xs text-ink-soft">
                {report.metadonnees_manquantes.map((m, i) => (
                  <li key={i}>
                    <Rich text={t("adm_import.c_fichier_c_manquant_join", { fichier: m.fichier, join: m.manquants.join(", ") })} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {report?.erreurs && report.erreurs.length > 0 && (
            <div className="mt-4">
              <p className="font-mono-tag text-[10px] text-correction">{t("adm_import.erreurs")}</p>
              <ul className="mt-1 list-disc pl-5 text-xs text-ink-soft">
                {report.erreurs.map((e, i) => (
                  <li key={i}>
                    <code>{e.fichier}</code> — {e.erreur}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {report?.references_non_reecrites && report.references_non_reecrites.length > 0 && (
            <div className="mt-4">
              <p className="font-mono-tag text-[10px] text-correction">
                {t("adm_import.references_d_images_non_reecrites")}
              </p>
              <p className="mt-1 text-xs text-ink-soft">
                {t("adm_import.ces_images_resteront_cassees_a")}
              </p>
              <ul className="mt-1 list-disc pl-5 text-xs text-ink-soft">
                {report.references_non_reecrites.map((r, i) => (
                  <li key={i}>
                    <Rich text={t("adm_import.c_fichier_c_image_nb", { fichier: r.fichier, image: r.image, nb: r.nb, document: r.document })} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {report?.contenus_partages && report.contenus_partages.length > 0 && (
            <div className="mt-4">
              <p className="font-mono-tag text-[10px] text-slate">{t("adm_import.contenus_partages")}</p>
              <p className="mt-1 text-xs text-ink-soft">
                {t("adm_import.ces_fichiers_ont_ete_importes")}
              </p>
              <ul className="mt-1 max-h-40 list-disc overflow-y-auto pl-5 text-xs text-ink-soft">
                {report.contenus_partages.map((c, i) => (
                  <li key={i}>
                    <Rich text={t("adm_import.c_fichier_c_identique_dans", { fichier: c.fichier, length: c.deja_dans.length })} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {report?.creees && report.creees.length > 0 && (
            <div className="mt-4">
              <p className="font-mono-tag text-[10px] text-ink-soft">{t("adm_import.fichiers_importes")}</p>
              <ul className="mt-1 max-h-40 list-disc overflow-y-auto pl-5 text-xs text-ink-soft">
                {report.creees.map((c, i) => (
                  <li key={i}>
                    <code>{c.fichier}</code>
                    {c.epreuve_id ? t("adm_import.epreuve_epreuve_id_cible", { epreuve_id: c.epreuve_id ?? "", cible: c.cible ?? "" }) : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {jobs.length > 0 && (
        <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
          <h3 className="font-serif-brand text-lg">{t("adm_import.imports_precedents")}</h3>
          <ul className="mt-2 divide-y divide-ink-soft/10 text-sm">
            {jobs.map((j) => (
              <li key={j.id} className="flex items-center justify-between py-2">
                <span>
                  {j.filename || j.id.slice(0, 8)}{" "}
                  <span className="font-mono-tag text-[10px] text-slate">
                    {new Date(j.created_at).toLocaleString(currentLocale())}
                  </span>
                </span>
                <span
                  className={`font-mono-tag text-[10px] ${
                    j.status === "done" ? "text-valide" : j.status === "error" ? "text-correction" : "text-slate"
                  }`}
                >
                  {j.status}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
import { currentLocale } from "../i18n/I18nProvider";

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 31_536_000],
  ["month", 2_592_000],
  ["week", 604_800],
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
  ["second", 1],
];

/**
 * Formate une date ISO en expression relative courte dans la langue active
 * ("il y a 5 minutes" / "5 minutes ago"…)
 * via `Intl.RelativeTimeFormat` (stdlib, ~15 lignes au lieu de 60).
 */
export function formatRelativeTime(isoDate: string): string {
  const then = new Date(isoDate);
  if (Number.isNaN(then.getTime())) return "";

  const rtf = new Intl.RelativeTimeFormat(currentLocale(), { numeric: "auto" });
  const diffSec = Math.floor((then.getTime() - Date.now()) / 1000);

  for (const [unit, secs] of UNITS) {
    const value = Math.round(diffSec / secs);
    if (Math.abs(value) >= 1 || unit === "second") {
      return rtf.format(value, unit);
    }
  }
  return "";
}
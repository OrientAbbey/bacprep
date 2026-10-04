import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/** KaTeX déclare chaque police en woff2 + woff + ttf. Tous les navigateurs
 *  actuels lisent le woff2 : on retire les deux autres formats du CSS pour que
 *  le build n'embarque pas ~800 ko de polices jamais téléchargées. */
function katexWoff2Only(): Plugin {
  return {
    name: "katex-woff2-only",
    enforce: "pre",
    transform(code, id) {
      if (!id.endsWith("katex.min.css")) return null;
      return code
        .replace(/,url\([^)]*\.woff\) format\("woff"\)/g, "")
        .replace(/,url\([^)]*\.ttf\) format\("truetype"\)/g, "");
    },
  };
}

export default defineConfig({
  plugins: [katexWoff2Only(), react(), tailwindcss()],
  server: {
    port: 5173,
  },
  build: {
    rolldownOptions: {
      output: {
        // Découpage manuel des dépendances lourdes, limité aux
        // dépendances RÉELLEMENT présentes dans le graphe statique de
        // l'entrée.
        //
        // Contrainte mesurée, pas théorique : Vite émet un
        // <link rel="modulepreload"> pour chaque chunk manuel qu'il rattache
        // à l'entrée, donc le navigateur le télécharge immédiatement. Les
        // groupes qui ne servent qu'à une route lazy doivent donc rester
        // DANS le chunk lazy. Concrètement, `recharts` n'est atteint que par
        // StatsPanel → ImportPanel → AdminPage, lui-même en React.lazy : le
        // mettre dans un groupe `charts` faisait passer le premier rendu de
        // 787 kB à 1136 kB, soit 359 kB de graphiques téléchargés par chaque
        // élève alors qu'aucun ne les verra. D'où l'absence de groupe ici.
        //
        // Bénéfice conservé : le chunk applicatif tombe de 787 kB à ~165 kB,
        // et les vendors deviennent des fichiers cacheables séparément — une
        // modification du code applicatif n'invalide plus 900 kB de cache.
        //
        // L'ordre des tests est significatif : `katex` passe AVANT
        // `markdown`, car `rehype-katex` correspondrait aux deux motifs.
        // Groupes `codeSplitting` (Rolldown) — `manualChunks` est déprécié et converti
        // en UN SEUL groupe, où le runtime JSX de React (requis partout) tombait dans
        // « markdown », chunk alors préchargé dès l'accueil. La priorité tranche les
        // chevauchements : katex > react > markdown > icônes.
        codeSplitting: {
          groups: [
            { name: "katex", test: /[\\/]node_modules[\\/]katex[\\/]/, priority: 40 },
            {
              name: "react-vendor",
              test: /[\\/]node_modules[\\/](react|react-dom|scheduler|react-router|react-router-dom|@remix-run|use-sync-external-store)[\\/]/,
              priority: 30,
            },
            { name: "markdown", test: /[\\/]node_modules[\\/](react-markdown|remark-[\\w-]+|rehype-[\\w-]+|micromark[\\w-]*|mdast-util-[\\w-]+|hast-util-[\\w-]+|unist-util-[\\w-]+|unified|bail|trough|vfile[\\w-]*|devlop|longest-streak|markdown-table|character-entities[\\w-]*|decode-named-character-reference|property-information|space-separated-tokens|comma-separated-tokens|html-url-attributes|zwitch|trim-lines|web-namespaces|is-plain-obj|extend)[\\/]/, priority: 20 },
            { name: "icons", test: /[\\/]node_modules[\\/]lucide-react[\\/]/, priority: 10 },
          ],
        },
      },
    },
  },
});

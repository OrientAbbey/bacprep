// Applique le thème sombre AVANT le premier rendu (évite le flash blanc).
// Fichier externe (et non inline) pour rester compatible avec la CSP.
(function () {
  try {
    var stored = localStorage.getItem("theme");
    var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    var dark = stored ? stored === "dark" : prefersDark;
    if (dark) document.documentElement.classList.add("dark");
  } catch (e) {}
})();

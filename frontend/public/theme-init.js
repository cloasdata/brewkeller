(function () {
  try {
    var p =
      localStorage.getItem("brewkeller_palette") ||
      localStorage.getItem("brewforge_palette") ||
      "mono";
    document.documentElement.setAttribute("data-palette", p);
    var t =
      localStorage.getItem("brewkeller_theme") ||
      localStorage.getItem("brewforge_theme") ||
      "system";
    var dark =
      t === "dark" ||
      (t === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    if (dark) document.documentElement.classList.add("dark");
  } catch (e) {}
})();

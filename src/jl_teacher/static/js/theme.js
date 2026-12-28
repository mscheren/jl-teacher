// Light/dark theme. Follows the system setting until the user picks a theme with the toggle; the choice is kept in
// localStorage. A classic script loaded in <head> (not a module, which would run deferred) so that the theme is set
// before the first paint and a stored dark theme does not flash light.

(() => {
  const STORAGE_KEY = "jl-teacher-theme";
  const { toLight, toDark } = document.documentElement.dataset;
  const system = window.matchMedia("(prefers-color-scheme: dark)");

  function stored() {
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch {
      return null;  // storage blocked (e.g. privacy settings): follow the system
    }
  }

  function store(value) {
    try {
      if (value === null) localStorage.removeItem(STORAGE_KEY);
      else localStorage.setItem(STORAGE_KEY, value);
    } catch {
      // storage blocked: the choice only lasts until the page is reloaded
    }
  }

  const systemTheme = () => (system.matches ? "dark" : "light");
  let choice = stored();
  /** @returns {NodeListOf<HTMLElement>} */
  const toggles = () => document.querySelectorAll(".theme-toggle");  // sidebar and, on phones, top bar
  const current = () => choice ?? systemTheme();

  function apply() {
    const theme = current();
    document.documentElement.dataset.theme = theme;
    const label = theme === "dark" ? toLight : toDark;
    for (const button of toggles()) {
      button.title = label;
      button.setAttribute("aria-label", label);
    }
  }

  /** Switch to the other theme. Choosing the system theme again removes the stored choice. */
  function toggle() {
    const next = current() === "dark" ? "light" : "dark";
    choice = next === systemTheme() ? null : next;
    store(choice);
    apply();
  }

  apply();
  system.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    for (const button of toggles()) button.addEventListener("click", toggle);
    apply();
  });
})();

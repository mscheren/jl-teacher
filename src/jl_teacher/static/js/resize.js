// Resizable sidebar: drag the separator, or focus it and use the arrow keys (Home/End for the limits). A double
// click restores the default width. The chosen width is kept in localStorage.

const STORAGE_KEY = "jl-teacher-sidebar-width";
const DEFAULT_WIDTH = 270;
const MIN_WIDTH = 200;
const MAX_WIDTH = 520;  // also never more than half the window
const KEY_STEP = 20;

const $ = (id) => document.getElementById(id);

function storedWidth() {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY));
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;  // storage blocked (e.g. privacy settings): use the default width
  }
}

function storeWidth(width) {
  try {
    if (width === null) localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, String(width));
  } catch {
    // storage blocked: the width only lasts until the page is reloaded
  }
}

const maxWidth = () => Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, Math.floor(window.innerWidth / 2)));
const clamp = (width) => Math.round(Math.min(maxWidth(), Math.max(MIN_WIDTH, width)));

/**
 * Wire up the separator between the sidebar and the main area.
 * The width is applied as the CSS variable --sidebar-width.
 */
export function initSidebarResize() {
  const sidebar = document.querySelector(".sidebar");
  const separator = $("sidebar-resizer");
  let width = clamp(storedWidth() ?? DEFAULT_WIDTH);

  function apply(value) {
    width = clamp(value);
    document.documentElement.style.setProperty("--sidebar-width", `${width}px`);
    separator.setAttribute("aria-valuenow", String(width));
    separator.setAttribute("aria-valuemax", String(maxWidth()));
  }

  separator.setAttribute("aria-valuemin", String(MIN_WIDTH));
  apply(width);

  separator.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const left = sidebar.getBoundingClientRect().left;
    separator.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing");
    const move = (moveEvent) => apply(moveEvent.clientX - left);
    const end = () => {
      separator.removeEventListener("pointermove", move);
      separator.removeEventListener("pointerup", end);
      separator.removeEventListener("pointercancel", end);
      document.body.classList.remove("resizing");
      storeWidth(width);
    };
    separator.addEventListener("pointermove", move);
    separator.addEventListener("pointerup", end);
    separator.addEventListener("pointercancel", end);
  });

  separator.addEventListener("keydown", (event) => {
    const next = {
      ArrowLeft: width - KEY_STEP,
      ArrowRight: width + KEY_STEP,
      Home: MIN_WIDTH,
      End: maxWidth(),
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    apply(next);
    storeWidth(width);
  });

  separator.addEventListener("dblclick", () => {
    apply(DEFAULT_WIDTH);
    storeWidth(null);
  });

  // A smaller window lowers the maximum; the stored width is kept for when the window grows again
  window.addEventListener("resize", () => apply(storedWidth() ?? DEFAULT_WIDTH));
}

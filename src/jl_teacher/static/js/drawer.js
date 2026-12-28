// Off-canvas sidebar of the phone layout (mobile.css). On desktop the sidebar is always visible and this is idle.

import { isNarrow, onLayoutChange } from "./device.js";
import { $, all } from "./dom.js";

const isOpen = () => document.body.classList.contains("drawer-open");

function setOpen(open) {
  document.body.classList.toggle("drawer-open", open);
  $("drawer-toggle").setAttribute("aria-expanded", String(open));
  all(".main")[0].inert = open;  // no focus or taps behind the drawer
}

/**
 * Close the drawer.
 * @returns {boolean} Whether it was open.
 */
export function closeDrawer() {
  if (!isOpen()) return false;
  setOpen(false);
  $("drawer-toggle").focus();
  return true;
}

/** Wire up the drawer with the sidebar of the phone layout. */
export function initDrawer() {
  $("drawer-toggle").addEventListener("click", () => {
    if (closeDrawer()) return;
    setOpen(true);
    $("feature-menu").querySelector("a")?.focus();
  });
  $("drawer-backdrop").addEventListener("click", closeDrawer);
  $("sidebar").addEventListener("click", ({ target }) => { if (target.closest("a[href^='#']")) closeDrawer(); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeDrawer(); });
  onLayoutChange(() => { if (!isNarrow() && isOpen()) setOpen(false); });
}

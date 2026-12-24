// Off-canvas sidebar of the phone layout (mobile.css). On desktop the sidebar is always visible and this is idle.

import { isNarrow, onLayoutChange } from "./device.js";

const $ = (id) => document.getElementById(id);
const isOpen = () => document.body.classList.contains("drawer-open");

function setOpen(open) {
  document.body.classList.toggle("drawer-open", open);
  $("drawer-toggle").setAttribute("aria-expanded", String(open));
  document.querySelector(".main").inert = open;  // no focus or taps behind the drawer
}

/** Close the drawer. Returns whether it was open. */
export function closeDrawer() {
  if (!isOpen()) return false;
  setOpen(false);
  $("drawer-toggle").focus();
  return true;
}

export function initDrawer() {
  $("drawer-toggle").addEventListener("click", () => {
    if (closeDrawer()) return;
    setOpen(true);
    $("feature-menu").querySelector("a")?.focus();
  });
  $("drawer-backdrop").addEventListener("click", closeDrawer);
  $("sidebar").addEventListener("click", (event) => { if (event.target.closest("a[href^='#']")) closeDrawer(); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeDrawer(); });
  onLayoutChange(() => { if (!isNarrow() && isOpen()) setOpen(false); });
}

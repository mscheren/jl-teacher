// Kanji details on demand: a floating box on hover and keyboard focus, or a bottom sheet on tap without hover.

import { canHover } from "./device.js";
import { kanjiDetails } from "./kanji-details.js";
import { openSheet } from "./sheet.js";

const tooltip = () => document.getElementById("kanji-tooltip");
const MARGIN = 10;

function position(box, anchor) {
  const rect = anchor.getBoundingClientRect();
  const width = box.offsetWidth;
  const height = box.offsetHeight;
  let left = rect.left + rect.width / 2 - width / 2;
  left = Math.max(MARGIN, Math.min(left, window.innerWidth - width - MARGIN));
  let top = rect.bottom + MARGIN;
  if (top + height > window.innerHeight - MARGIN) top = rect.top - height - MARGIN;
  box.style.left = `${left}px`;
  box.style.top = `${Math.max(MARGIN, top)}px`;
}

/**
 * Attach the details to a Kanji element.
 * @param {HTMLElement} anchor - The element showing the character.
 * @param {string} char - The Kanji.
 * @param {Object|undefined} info - See kanjiDetails().
 */
export function attachDetails(anchor, char, info) {
  const show = () => {
    if (!canHover()) return;  // a tap also fires mouseenter and focus
    const box = tooltip();
    box.replaceChildren(kanjiDetails(char, info));
    box.hidden = false;
    position(box, anchor);
  };
  const showSheet = () => {
    if (!canHover()) openSheet(`Details of ${char}`, [kanjiDetails(char, info)]);
  };
  anchor.addEventListener("mouseenter", show);
  anchor.addEventListener("focus", show);
  anchor.addEventListener("mouseleave", hideTooltip);
  anchor.addEventListener("blur", hideTooltip);
  anchor.addEventListener("click", showSheet);
  anchor.addEventListener("keydown", (event) => { if (event.key === "Enter") showSheet(); });
}

export function hideTooltip() {
  tooltip().hidden = true;
}

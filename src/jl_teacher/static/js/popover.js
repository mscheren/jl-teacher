// Details on demand: a floating box on hover and keyboard focus, or a bottom sheet on tap without hover.

import { canHover } from "./device.js";
import { openSheet } from "./sheet.js";

const popover = () => document.getElementById("popover");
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
 * Attach details to an element, which has to be focusable.
 * @param {HTMLElement} anchor - The element.
 * @param {string} label - Accessible name of the sheet.
 * @param {() => Node} content - Creates the details.
 */
export function attachDetails(anchor, label, content) {
  const show = () => {
    if (!canHover()) return;  // a tap also fires mouseenter and focus
    const box = popover();
    box.replaceChildren(content());
    box.hidden = false;
    position(box, anchor);
  };
  const showSheet = () => {
    if (!canHover()) openSheet(label, [content()]);
  };
  anchor.addEventListener("mouseenter", show);
  anchor.addEventListener("focus", show);
  anchor.addEventListener("mouseleave", hidePopover);
  anchor.addEventListener("blur", hidePopover);
  anchor.addEventListener("click", showSheet);
  anchor.addEventListener("keydown", (event) => { if (event.key === "Enter") showSheet(); });
}

/** Hide the details. */
export function hidePopover() {
  popover().hidden = true;
}

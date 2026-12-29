// Help for Japanese sentences, for example a translation. Depending on the level it is open or shown after a tap.

import { el } from "./dom.js";
import { languageOf } from "./texts.js";

/**
 * A text that can be opened and closed.
 * @param {string} label - What it is.
 * @param {string|undefined} text - The help. Without one, nothing is created.
 * @param {boolean} isOpen - Whether it is visible from the start.
 * @returns {HTMLElement|null} The element.
 */
export function helpNode(label, text, isOpen) {
  if (!text) return null;
  return el("details", { className: "help", attrs: isOpen ? { open: "" } : {} }, [
    el("summary", { text: label }),
    el("p", { text, attrs: { lang: languageOf(text) } }),
  ]);
}

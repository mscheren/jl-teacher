// Help for Japanese sentences, for example a translation. Depending on the level it is open or shown after a tap.

import { el } from "./dom.js";
import { languageOf } from "./texts.js";

const textNode = (tag, text) => el(tag, { text, attrs: { lang: languageOf(text) } });

/**
 * Help that can be opened and closed.
 * @param {string} label - What it is.
 * @param {string|string[]|undefined} content - A text or a list. Without one, nothing is created.
 * @param {boolean} isOpen - Whether it is visible from the start.
 * @returns {HTMLElement|null} The element.
 */
export function helpNode(label, content, isOpen) {
  if (!content?.length) return null;
  return el("details", { className: "help", attrs: isOpen ? { open: "" } : {} }, [
    el("summary", { text: label }),
    Array.isArray(content) ? el("ul", {}, content.map((text) => textNode("li", text))) : textNode("p", content),
  ]);
}

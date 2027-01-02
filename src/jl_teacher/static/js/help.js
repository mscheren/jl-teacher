// Help for Japanese sentences, for example a translation. Depending on the level it is open or shown after a tap.

import { copyButton } from "./copy.js";
import { el } from "./dom.js";
import { languageOf } from "./texts.js";

const textNode = (tag, text, className = "") => el(tag, { className, text, attrs: { lang: languageOf(text) } });

function listNode(texts, onChoose) {
  if (!onChoose) return el("ul", {}, texts.map((text) => textNode("li", text)));
  return el("ul", { className: "suggestions" }, texts.map((text) => (
    suggestionNode(text, "", () => onChoose(text))
  )));
}

/**
 * A suggested sentence.
 * @param {string} sentence - In Japanese.
 * @param {string} note - Meaning and tone, can be empty.
 * @param {() => void} onClick - The user chose it.
 * @returns {HTMLElement} An entry for a list with the class `suggestions`.
 */
export function suggestionNode(sentence, note, onClick) {
  return el("li", {}, [
    el("button", { className: "suggestion", attrs: { type: "button" }, on: { click: onClick } }, [
      el("span", { className: "suggestion-sentence", text: sentence, attrs: { lang: "ja" } }),
      note ? textNode("span", note, "hint") : null,
    ]),
    copyButton(() => sentence),
  ]);
}

/**
 * Help that can be opened and closed.
 * @param {string} label - What it is.
 * @param {string|string[]|undefined} content - A text or a list. Without one, nothing is created.
 * @param {boolean} isOpen - Whether it is visible from the start.
 * @param {((text: string) => void)|null} [onChoose] - Makes the entries of a list buttons and gets the clicked one.
 * @returns {HTMLElement|null} The element.
 */
export function helpNode(label, content, isOpen, onChoose = null) {
  if (!content?.length) return null;
  return el("details", { className: "help", attrs: isOpen ? { open: "" } : {} }, [
    el("summary", { text: label }),
    Array.isArray(content) ? listNode(content, onChoose) : textNode("p", content),
  ]);
}

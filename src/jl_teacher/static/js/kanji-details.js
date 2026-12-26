// Meaning, readings and source of a Kanji: content of the hover box and of the sheet on touch devices (popover.js).

import { el } from "./dom.js";

// Attribution required by the EDRDG licence for KANJIDIC2 data
const SOURCES = {
  dictionary: "Source: Jotoba (KANJIDIC2, EDRDG, CC BY-SA 4.0)",
  model: "Source: language model (no dictionary entry, may contain errors)",
};

function readingRow(label, values) {
  if (!values || values.length === 0) return [];
  return [el("dt", { text: label }), el("dd", { text: values.join("、") })];
}

/**
 * Create the details element.
 * @param {string} char - The Kanji.
 * @param {Object|undefined} info - {meanings, onyomi, kunyomi, nanori, source} from the render result.
 */
export function kanjiDetails(char, info) {
  const character = el("div", { className: "details-char", text: char, attrs: { lang: "ja" } });
  if (!info) return el("div", { className: "kanji-details" }, [character, el("p", { text: "No details available." })]);
  return el("div", { className: "kanji-details" }, [
    character,
    el("div", { className: "details-meanings", text: info.meanings.join(", ") }),
    el("dl", {}, [
      ...readingRow("On'yomi", info.onyomi),
      ...readingRow("Kun'yomi", info.kunyomi),
      ...readingRow("Nanori", info.nanori),
    ]),
    info.source ? el("div", { className: "details-source", text: SOURCES[info.source] || "" }) : null,
  ]);
}

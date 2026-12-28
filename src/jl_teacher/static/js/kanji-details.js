// Meaning, readings and source of a Kanji: content of the hover box and of the sheet on touch devices (popover.js).

import { el } from "./dom.js";
import { t } from "./texts.js";

// Attribution required by the EDRDG licence for KANJIDIC2 data
const SOURCES = {
  dictionary: t("kanji.source_dictionary"),
  model: t("kanji.source_model"),
};

function readingRow(label, values) {
  if (!values || values.length === 0) return [];
  return [el("dt", { text: label }), el("dd", { text: values.join("、") })];
}

/**
 * Create the details element.
 * @param {string} char - The Kanji.
 * @param {Object|undefined} info - {meanings, onyomi, kunyomi, nanori, source} from the render result.
 * @returns {HTMLElement} The element.
 */
export function kanjiDetails(char, info) {
  const character = el("div", { className: "details-char", text: char, attrs: { lang: "ja" } });
  if (!info) return el("div", { className: "kanji-details" }, [character, el("p", { text: t("kanji.no_details") })]);
  return el("div", { className: "kanji-details" }, [
    character,
    el("div", { className: "details-meanings", text: info.meanings.join(", ") }),
    el("dl", {}, [
      ...readingRow(t("kanji.onyomi"), info.onyomi),
      ...readingRow(t("kanji.kunyomi"), info.kunyomi),
      ...readingRow(t("kanji.nanori"), info.nanori),
    ]),
    info.source ? el("div", { className: "details-source", text: SOURCES[info.source] || "" }) : null,
  ]);
}

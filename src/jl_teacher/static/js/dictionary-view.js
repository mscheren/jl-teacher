// Dictionary: description of a word, the entries that were found and the questions below them.

import { findWord } from "./api.js";
import { el } from "./dom.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";

const VISIBLE_DEFINITIONS = 3;
const CHECKS = {
  missing: "Not confirmed by the dictionary",
  unreachable: "Not checked, the dictionary is not reachable",
};
const LICENCE = "https://creativecommons.org/licenses/by-sa/4.0/";

const externalLink = (href, text) => el("a", { text, attrs: { href, target: "_blank", rel: "noopener" } });

function sourceNode({ source, page }) {
  if (source === "model") return el("p", { className: "hint", text: "Definition written by the language model" });
  const address = `https://ja.wiktionary.org/wiki/${encodeURIComponent(page)}`;
  return el("p", { className: "hint" }, [
    "Definition from ", externalLink(address, "Wiktionary"), " (", externalLink(LICENCE, "CC BY-SA 4.0"), ")",
  ]);
}

/** The definitions, the ones after the first three only after a tap. */
function definitionNodes(definitions) {
  const list = (items, start) => el("ol", { className: "definitions", attrs: { start, lang: "ja" } },
    items.map((text) => el("li", { text })));
  const hidden = definitions.slice(VISIBLE_DEFINITIONS);
  return [
    list(definitions.slice(0, VISIBLE_DEFINITIONS), 1),
    hidden.length > 0 ? el("details", {}, [
      el("summary", { text: `${hidden.length} more` }), list(hidden, VISIBLE_DEFINITIONS + 1),
    ]) : null,
  ];
}

/** @param {Object} entry @param {"h2"|"h3"} heading */
function entryNode(entry, heading) {
  const { term, reading, parts_of_speech: parts, definitions, check, example } = entry;
  return el("article", { className: "entry" }, [
    el("header", { attrs: { lang: "ja" } }, [
      el(heading, { text: term }),
      reading === term ? null : el("span", { className: "entry-reading", text: reading }),
      parts.length > 0 ? el("span", { className: "entry-parts", text: parts.join("・") }) : null,
    ]),
    CHECKS[check] ? el("p", { className: "entry-check", text: CHECKS[check] }) : null,
    ...definitionNodes(definitions),
    example ? el("p", { className: "entry-example", text: example, attrs: { lang: "ja" } }) : null,
    sourceNode(entry),
  ]);
}

function lookupNode({ query, result: { entries: [best, ...others] } }) {
  return el("div", { className: "lookup" }, [
    el("p", { className: "lookup-query", text: query }),
    entryNode(best, "h2"),
    others.length > 0 ? el("section", { className: "other-entries", attrs: { "aria-label": "Other words" } }, [
      el("h2", { text: "Other words" }), ...others.map((entry) => entryNode(entry, "h3")),
    ]) : null,
  ]);
}

export const dictionaryView = createTextView({
  name: "dictionary",
  input: { label: "Description", placeholder: "Describe a word in Japanese or English", button: "Search" },
  maxLength: limits.description,
  loading: "Searching...",
  send: findWord,
  draw: ({ lookup }) => lookup && lookupNode(lookup),
});

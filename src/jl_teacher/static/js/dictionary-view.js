// Dictionary: description of a word, the entries that were found and the questions below them.

import { findWord } from "./api.js";
import { el } from "./dom.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";
import { languageOf, parts, t } from "./texts.js";

const VISIBLE_DEFINITIONS = 3;
const CHECKS = {
  missing: t("dictionary.not_confirmed"),
  unreachable: t("dictionary.not_checked"),
};
const LICENCE = "https://creativecommons.org/licenses/by-sa/4.0/";

const externalLink = (href, text) => el("a", { text, attrs: { href, target: "_blank", rel: "noopener" } });

function sourceNode({ source, page }) {
  if (source === "model") return el("p", { className: "hint", text: t("dictionary.by_model") });
  const address = `https://ja.wiktionary.org/wiki/${encodeURIComponent(page)}`;
  const [before, name, between, licence, after] = parts("dictionary.source");
  return el("p", { className: "hint" }, [
    before, externalLink(address, name), between, externalLink(LICENCE, licence), after,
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
      el("summary", { text: t("dictionary.more", { count: hidden.length }) }), list(hidden, VISIBLE_DEFINITIONS + 1),
    ]) : null,
  ];
}

/** @param {Object} entry @param {"h2"|"h3"} heading */
function entryNode(entry, heading) {
  const { term, reading, parts_of_speech: classes, definitions, check, example } = entry;
  return el("article", { className: "entry" }, [
    el("header", { attrs: { lang: "ja" } }, [
      el(heading, { text: term }),
      reading === term ? null : el("span", { className: "entry-reading", text: reading }),
      classes.length > 0 ? el("span", { className: "entry-parts", text: classes.join("・") }) : null,
    ]),
    CHECKS[check] ? el("p", { className: "entry-check", text: CHECKS[check] }) : null,
    ...definitionNodes(definitions),
    example ? el("p", { className: "entry-example", text: example, attrs: { lang: "ja" } }) : null,
    sourceNode(entry),
  ]);
}

function otherNode(others) {
  const title = t("dictionary.other_words");
  return el("section", { className: "other-entries", attrs: { "aria-label": title } }, [
    el("h2", { text: title }), ...others.map((entry) => entryNode(entry, "h3")),
  ]);
}

function lookupNode({ query, result: { entries: [best, ...others] } }) {
  return el("div", { className: "lookup" }, [
    el("p", { className: "lookup-query", text: query, attrs: { lang: languageOf(query) } }),
    entryNode(best, "h2"),
    others.length > 0 ? otherNode(others) : null,
  ]);
}

export const dictionaryView = createTextView({
  name: "dictionary",
  input: { label: t("dictionary.input"), placeholder: t("dictionary.input_example"), button: t("dictionary.search") },
  maxLength: limits.description,
  loading: t("dictionary.searching"),
  send: findWord,
  draw: ({ lookup }) => lookup && lookupNode(lookup),
});

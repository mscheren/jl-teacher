// Dictionary: description of a word, the entries that were found and the questions below them.

import { findWord, rejectEntry } from "./api.js";
import { copyButton } from "./copy.js";
import { rejectButton } from "./correction-text.js";
import { $, el } from "./dom.js";
import { helpNode } from "./help.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";
import { languageOf, parts, t } from "./texts.js";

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

/** The definitions, only the first `count` without a tap. `null`: all. */
function definitionNodes(definitions, count) {
  const list = (items, start) => el("ol", { className: "definitions", attrs: { start, lang: "ja" } },
    items.map((text) => el("li", { text })));
  const visible = count ?? definitions.length;
  const hidden = definitions.slice(visible);
  return [
    list(definitions.slice(0, visible), 1),
    hidden.length > 0 ? el("details", {}, [
      el("summary", { text: t("dictionary.more", { count: hidden.length }) }), list(hidden, visible + 1),
    ]) : null,
  ];
}

/** The entry as lines of text. */
function entryText({ term, reading, definitions, explanation, example, example_translation: translation }) {
  return [
    reading === term ? term : `${term}（${reading}）`,
    ...definitions.map((text, index) => (definitions.length > 1 ? `${index + 1}. ${text}` : text)),
    explanation, example, translation,
  ].filter(Boolean).join("\n");
}

/** An entry that the user rejected, without its content. */
function rejectedNode({ term }, heading, button) {
  return el("article", { className: "entry rejected" }, [
    el("header", {}, [
      el(heading, { text: term, attrs: { lang: "ja" } }),
      el("span", { className: "hint", text: t("correction.rejected") }),
      button,
    ]),
  ]);
}

/**
 * @param {Object} entry
 * @param {"h2"|"h3"} heading
 * @param {Object} level - See LevelProfile in levels.py.
 * @param {(isRejected: boolean) => void} onReject
 */
function entryNode(entry, heading, level, onReject) {
  const button = rejectButton(entry, onReject, t("dictionary.reject"));
  if (entry.is_rejected) return rejectedNode(entry, heading, button);
  const { term, reading, parts_of_speech: classes, definitions, check, example, explanation = "" } = entry;
  return el("article", { className: "entry" }, [
    el("header", { attrs: { lang: "ja" } }, [
      el(heading, { text: term }),
      reading === term ? null : el("span", { className: "entry-reading", text: reading }),
      classes.length > 0 ? el("span", { className: "entry-parts", text: classes.join("・") }) : null,
      copyButton(() => entryText(entry)),
    ]),
    CHECKS[check] ? el("p", { className: "entry-check", text: CHECKS[check] }) : null,
    explanation ? el("p", { text: explanation, attrs: { lang: languageOf(explanation) } }) : null,
    ...definitionNodes(definitions, level.visible_definitions),
    example ? el("p", { className: "entry-example", text: example, attrs: { lang: "ja" } }) : null,
    helpNode(t("help.translation"), entry.example_translation, level.is_help_open),
    sourceNode(entry), button,
  ]);
}

function otherNode(nodes) {
  const title = t("dictionary.other_words");
  return el("section", { className: "other-entries", attrs: { "aria-label": title } }, [
    el("h2", { text: title }), ...nodes,
  ]);
}

/** The best word that the user did not reject, then the others. `onReject` gets the position of an entry. */
function lookupNode({ query, result: { entries } }, level, onReject) {
  const best = Math.max(entries.findIndex(({ is_rejected: isRejected }) => !isRejected), 0);
  const node = (index, heading) => {
    const entry = entryNode(entries[index], heading, level, (isRejected) => onReject(index, isRejected));
    entry.dataset.index = String(index);
    return entry;
  };
  const others = entries.map((_, index) => index).filter((index) => index !== best);
  return el("div", { className: "lookup" }, [
    el("p", { className: "lookup-query", text: query, attrs: { lang: languageOf(query) } }),
    node(best, "h2"),
    others.length > 0 ? otherNode(others.map((index) => node(index, "h3"))) : null,
  ]);
}

export const dictionaryView = createTextView({
  name: "dictionary",
  input: { label: t("dictionary.input"), placeholder: t("dictionary.input_example"), button: t("dictionary.search") },
  maxLength: limits.description,
  loading: t("dictionary.searching"),
  send: findWord,
  draw: ({ session, lookup, level }, change) => {
    const reject = async (index, isRejected) => {
      if (!(await change(rejectEntry(session.id, index, isRejected)))) return;
      const button = $("dictionary-area").querySelector(`[data-index="${index}"] .reject-button`);
      /** @type {HTMLElement|null} */ (button)?.focus();
    };
    return lookup && lookupNode(lookup, level, reject);
  },
});

// Learning summary of a closed conversation.

import { el } from "./dom.js";
import { helpNode } from "./help.js";
import { languageOf, t } from "./texts.js";

const MISTAKES = [["word", t("conversation.words")], ["grammar", t("conversation.grammar")]];

/** A paragraph that is Japanese or in the language of the interface. */
const paragraph = (text) => el("p", { text, attrs: { lang: languageOf(text) } });

function correctionNode({ category, quote, better, explanation }) {
  const isError = category !== "unnatural";
  return el("li", {}, [
    el("div", { className: `edit ${isError ? "error" : "suggestion"}`, attrs: { lang: "ja" } }, [
      el(isError ? "del" : "span", { className: "removed", text: quote }), " → ",
      el(isError ? "ins" : "span", { className: "added", text: better }),
    ]),
    paragraph(explanation),
  ]);
}

function expressionNode({ phrase, usage, translation }, isHelpOpen) {
  return el("li", {}, [
    el("strong", { text: phrase, attrs: { lang: "ja" } }), helpNode(t("help.translation"), translation, isHelpOpen),
    paragraph(usage),
  ]);
}

/** A heading with a list, null if the list is empty. */
function section(title, items) {
  return items.length ? el("section", {}, [el("h3", { text: title }), el("ul", {}, items)]) : null;
}

/**
 * Create the summary.
 * @param {{overview: string, corrections: Object[], expressions: Object[], is_partial: boolean,
 *   is_flawless?: boolean}} summary - See SummaryResult in repository/summaries.py.
 * @param {{is_help_open: boolean}} level - See LevelProfile in levels.py.
 * @returns {HTMLElement}
 */
export function summaryNode({
  overview, corrections, expressions, is_partial: isPartial, is_flawless: isFlawless = false,
}, level) {
  const heading = t("conversation.summary");
  const nodes = (category) => corrections.filter((item) => item.category === category).map(correctionNode);
  const mistakes = MISTAKES.map(([category, title]) => ({ title, items: nodes(category) }));
  return el("section", { className: "conversation-summary", attrs: { "aria-label": heading } }, [
    el("h2", { text: heading, attrs: { tabindex: "-1" } }),
    isFlawless ? el("p", { text: t("correction.no_errors") }) : null,
    paragraph(overview),
    isPartial ? el("p", { className: "hint", text: t("conversation.partial") }) : null,
    section(t("conversation.mistakes"), mistakes.filter(({ items }) => items.length)
      .map(({ title, items }) => el("li", {}, [title, el("ul", {}, items)]))),
    section(t("conversation.unnatural"), nodes("unnatural")),
    section(t("conversation.expressions"), expressions.map((item) => expressionNode(item, level.is_help_open))),
  ]);
}

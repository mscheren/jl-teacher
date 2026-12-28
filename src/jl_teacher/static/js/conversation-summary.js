// Learning summary of a closed conversation. Everything in it is Japanese, like the labels in correction-text.js.

import { el } from "./dom.js";

const MISTAKES = [["word", "言葉"], ["grammar", "文法"]];
const LEFT_OUT = "会話が長いため、最初の部分は含まれていません。";

function correctionNode({ category, quote, better, explanation }) {
  const isError = category !== "unnatural";
  return el("li", {}, [
    el("div", { className: `edit ${isError ? "error" : "suggestion"}` }, [
      el(isError ? "del" : "span", { className: "removed", text: quote }), " → ",
      el(isError ? "ins" : "span", { className: "added", text: better }),
    ]),
    el("p", { text: explanation }),
  ]);
}

function expressionNode({ phrase, usage }) {
  return el("li", {}, [el("strong", { text: phrase }), el("p", { text: usage })]);
}

/** A heading with a list, null if the list is empty. */
function section(title, items) {
  return items.length ? el("section", {}, [el("h3", { text: title }), el("ul", {}, items)]) : null;
}

/**
 * Create the summary.
 * @param {{overview: string, corrections: Object[], expressions: Object[], is_partial: boolean}} summary - See
 *   SummaryResult in repository/summaries.py.
 * @returns {HTMLElement}
 */
export function summaryNode({ overview, corrections, expressions, is_partial: isPartial }) {
  const nodes = (category) => corrections.filter((item) => item.category === category).map(correctionNode);
  const mistakes = MISTAKES.map(([category, title]) => ({ title, items: nodes(category) }));
  return el("section", { className: "conversation-summary", attrs: { lang: "ja", "aria-label": "まとめ" } }, [
    el("h2", { text: "まとめ", attrs: { tabindex: "-1" } }),
    el("p", { text: overview }),
    isPartial ? el("p", { className: "hint", text: LEFT_OUT }) : null,
    section("間違い", mistakes.filter(({ items }) => items.length)
      .map(({ title, items }) => el("li", {}, [title, el("ul", {}, items)]))),
    section("不自然な言い方", nodes("unnatural")),
    section("使ってみたい表現", expressions.map(expressionNode)),
  ]);
}

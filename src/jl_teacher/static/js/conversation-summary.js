// Learning summary of a closed conversation.

import { rejectButton } from "./correction-text.js";
import { el } from "./dom.js";
import { helpNode } from "./help.js";
import { languageOf, t } from "./texts.js";

const MISTAKES = [["word", t("conversation.words")], ["grammar", t("conversation.grammar")]];

/** A paragraph that is Japanese or in the language of the interface. */
const paragraph = (text) => el("p", { text, attrs: { lang: languageOf(text) } });

/** A correction that does not count, with the reason and a button that changes it. */
function withoutNode({ quote }, reason, button) {
  return el("li", {}, [
    el("span", { text: quote, attrs: { lang: "ja" } }), el("span", { className: "hint", text: ` ${reason} ` }), button,
  ]);
}

function correctionNode(correction, isMisheard, onReject) {
  const { category, quote, better, explanation, is_rejected: isRejected } = correction;
  const isError = category !== "unnatural";
  if (isMisheard) return withoutNode(correction, t("conversation.misheard"), null);
  const button = rejectButton(correction, onReject);
  if (isRejected) return withoutNode(correction, t("correction.rejected"), button);
  return el("li", {}, [
    el("div", { className: `edit ${isError ? "error" : "suggestion"}`, attrs: { lang: "ja" } }, [
      el(isError ? "del" : "span", { className: "removed", text: quote }), " → ",
      el(isError ? "ins" : "span", { className: "added", text: better }),
    ]),
    paragraph(explanation), button,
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
 *   is_flawless?: boolean, misheard: number[]}} summary - See SummaryPayload in web/payloads.py.
 * @param {{is_help_open: boolean}} level - See LevelProfile in levels.py.
 * @param {(index: number, isRejected: boolean) => void} onReject - The user marks a correction as wrong or
 *   takes it back.
 * @returns {HTMLElement}
 */
export function summaryNode({
  overview, corrections, expressions, misheard, is_partial: isPartial, is_flawless: isFlawless = false,
}, level, onReject) {
  const heading = t("conversation.summary");
  const node = (item, index) => (
    correctionNode(item, misheard.includes(index), (isRejected) => onReject(index, isRejected))
  );
  const nodes = (category) => corrections.flatMap((item, index) => (
    item.category === category ? [node(item, index)] : []
  ));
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

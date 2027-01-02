// The corrected text: the learner's text with inline corrections, explained on hover, focus or tap, and the summary.

import { copyButton } from "./copy.js";
import { el } from "./dom.js";
import { helpNode } from "./help.js";
import { attachDetails } from "./popover.js";
import { closeSheet } from "./sheet.js";
import { languageOf, t } from "./texts.js";

const LABELS = { error: t("correction.error"), suggestion: t("correction.suggestion") };
const JAPANESE = { lang: "ja" };

/** The change and why it is right. */
function explanationNodes({ before, removed, added, after, explanation }) {
  const corrected = before + added + after;
  return [
    el("div", { className: "edit-change" }, [
      el("span", { text: before + removed + after, attrs: JAPANESE }), " → ",
      corrected ? el("strong", { text: corrected, attrs: JAPANESE })
        : el("strong", { text: `(${t("correction.superfluous")})` }),
    ]),
    el("p", { text: explanation, attrs: { lang: languageOf(explanation) } }),
  ];
}

const isEdit = ({ kind, is_rejected: isRejected }) => kind !== "correct" && !isRejected;

const labelOf = ({ kind, is_rejected: isRejected }) => (isRejected ? t("correction.rejected") : LABELS[kind]);

function details(segment) {
  return el("div", { className: `edit-details ${segment.kind}` }, [
    el("div", { className: "edit-label", text: labelOf(segment) }), ...explanationNodes(segment),
  ]);
}

/**
 * The button that marks an answer of the model as wrong or takes it back.
 * @param {{is_rejected?: boolean}} answer
 * @param {(isRejected: boolean) => void} onReject
 * @param {string} text - Of the button for an answer that is not marked.
 * @returns {HTMLButtonElement} The button.
 */
export function rejectButton({ is_rejected: isRejected = false }, onReject, text = t("correction.reject")) {
  return el("button", {
    className: "button small reject-button", text: isRejected ? t("correction.restore") : text,
    attrs: { type: "button" }, on: { click: () => onReject(!isRejected) },
  });
}

/** The first corrections with their explanations, errors before suggestions. */
function listNode(segments, count) {
  const edits = ["error", "suggestion"].flatMap((kind) => segments.filter(isEdit)
    .filter((segment) => segment.kind === kind));
  if (count === 0 || edits.length === 0) return null;
  return el("ul", { className: "listed-corrections" },
    edits.slice(0, count).map((segment) => el("li", {}, explanationNodes(segment))));
}

/** An edit: errors are crossed out, the wording that a suggestion improves is not. Rejected ones show the original. */
function editNode(segment, onReject) {
  const { kind, before, removed, added, after } = segment;
  const isError = kind === "error";
  const parts = isEdit(segment) ? [
    before || null,
    removed ? el(isError ? "del" : "span", { className: "removed", text: removed }) : null,
    added ? el(isError ? "ins" : "span", { className: "added", text: added }) : null,
    after || null,
  ] : [before + removed + after || "‸"];  // where the rejected text would be
  const node = el("span", {
    className: `edit ${isEdit(segment) ? kind : "rejected"}`, attrs: { tabindex: "0", role: "button" },
  }, parts);
  attachDetails(node, labelOf(segment), () => details(segment), () => rejectButton(segment, (isRejected) => {
    closeSheet();
    onReject(isRejected);
  }));
  return node;
}

/** The text with all corrections and suggestions taken over that the user did not reject, for other apps. */
function cleanNode(segments) {
  const text = segments.map((segment) => {
    const { kind, before, removed, added, after } = segment;
    return kind === "correct" ? segment.text : before + (isEdit(segment) ? added : removed) + after;
  }).join("");
  const label = t("correction.clean_text");
  return el("section", { className: "clean-text", attrs: { "aria-label": label } }, [
    el("header", {}, [el("h2", { text: label }), copyButton(() => text)]),
    el("p", { text, attrs: JAPANESE }),
  ]);
}

/**
 * Create the text with its corrections and the summary.
 * @param {{segments: Object[], summary: string, translation?: string}} correction - See CorrectionResult in
 *   repository/corrections.py.
 * @param {{is_help_open: boolean, listed_corrections: number}} level - See LevelProfile in levels.py.
 * @param {(index: number, isRejected: boolean) => void} onReject - The user marks an edit as wrong or takes it back.
 * @returns {HTMLElement} The element.
 */
export function correctionNode({ segments, summary, translation }, level, onReject) {
  const hasErrors = segments.some(({ kind }) => kind === "error");
  return el("div", { className: "correction" }, [
    el("div", { className: "corrected-text", attrs: JAPANESE },
      segments.map((segment, index) => (segment.kind === "correct" ? segment.text
        : editNode(segment, (isRejected) => onReject(index, isRejected))))),
    segments.some(isEdit) ? cleanNode(segments) : null,
    helpNode(t("help.translation"), translation, level.is_help_open),
    listNode(segments, level.listed_corrections),
    el("div", { className: "summary" }, [
      hasErrors ? null : el("p", { text: t("correction.no_errors") }),
      summary ? el("p", { text: summary, attrs: { lang: languageOf(summary) } }) : null,
    ]),
  ]);
}

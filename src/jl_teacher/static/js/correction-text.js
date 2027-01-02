// The corrected text: the learner's text with inline corrections, explained on hover, focus or tap, and the summary.

import { copyButton } from "./copy.js";
import { el } from "./dom.js";
import { helpNode } from "./help.js";
import { attachDetails } from "./popover.js";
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

function details(segment) {
  return el("div", { className: `edit-details ${segment.kind}` }, [
    el("div", { className: "edit-label", text: LABELS[segment.kind] }), ...explanationNodes(segment),
  ]);
}

/** The first corrections with their explanations, errors before suggestions. */
function listNode(segments, count) {
  const edits = ["error", "suggestion"].flatMap((kind) => segments.filter((segment) => segment.kind === kind));
  if (count === 0 || edits.length === 0) return null;
  return el("ul", { className: "listed-corrections" },
    edits.slice(0, count).map((segment) => el("li", {}, explanationNodes(segment))));
}

/** An edit: errors are crossed out, the wording that a suggestion improves is not. */
function editNode(segment) {
  const { kind, before, removed, added, after } = segment;
  const isError = kind === "error";
  const node = el("span", { className: `edit ${kind}`, attrs: { tabindex: "0", role: "button" } }, [
    before || null,
    removed ? el(isError ? "del" : "span", { className: "removed", text: removed }) : null,
    added ? el(isError ? "ins" : "span", { className: "added", text: added }) : null,
    after || null,
  ]);
  attachDetails(node, LABELS[kind], () => details(segment));
  return node;
}

/** The text with all corrections and suggestions taken over, for other apps. */
function cleanNode(segments) {
  const text = segments.map((segment) => (
    segment.kind === "correct" ? segment.text : segment.before + segment.added + segment.after
  )).join("");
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
 * @returns {HTMLElement} The element.
 */
export function correctionNode({ segments, summary, translation }, level) {
  const hasErrors = segments.some(({ kind }) => kind === "error");
  return el("div", { className: "correction" }, [
    el("div", { className: "corrected-text", attrs: JAPANESE },
      segments.map((segment) => (segment.kind === "correct" ? segment.text : editNode(segment)))),
    segments.some(({ kind }) => kind !== "correct") ? cleanNode(segments) : null,
    helpNode(t("help.translation"), translation, level.is_help_open),
    listNode(segments, level.listed_corrections),
    el("div", { className: "summary" }, [
      hasErrors ? null : el("p", { text: t("correction.no_errors") }),
      summary ? el("p", { text: summary, attrs: { lang: languageOf(summary) } }) : null,
    ]),
  ]);
}

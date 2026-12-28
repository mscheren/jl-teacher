// The corrected text: the learner's text with inline corrections, explained on hover, focus or tap, and the summary.

import { el } from "./dom.js";
import { attachDetails } from "./popover.js";

const LABELS = { error: "間違い", suggestion: "提案" };

function details(segment) {
  const { kind, before, removed, added, after, explanation } = segment;
  return el("div", { className: `edit-details ${kind}`, attrs: { lang: "ja" } }, [
    el("div", { className: "edit-label", text: LABELS[kind] }),
    el("div", { className: "edit-change" }, [
      el("span", { text: before + removed + after }), " → ", el("strong", { text: before + added + after || "（不要）" }),
    ]),
    el("p", { text: explanation }),
  ]);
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

/**
 * Create the text with its corrections and the summary.
 * @param {{segments: Object[], summary: string}} correction - See build_segments() in services/edits.py.
 * @returns {HTMLElement} The element.
 */
export function correctionNode({ segments, summary }) {
  return el("div", { className: "correction", attrs: { lang: "ja" } }, [
    el("div", { className: "corrected-text" },
      segments.map((segment) => (segment.kind === "correct" ? segment.text : editNode(segment)))),
    el("p", { className: "summary", text: summary }),
  ]);
}

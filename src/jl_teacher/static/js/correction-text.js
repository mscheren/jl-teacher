// The corrected text: the learner's text with inline corrections, explained on hover, focus or tap, and the summary.

import { el } from "./dom.js";
import { attachDetails } from "./popover.js";
import { languageOf, t } from "./texts.js";

const LABELS = { error: t("correction.error"), suggestion: t("correction.suggestion") };
const JAPANESE = { lang: "ja" };

function details(segment) {
  const { kind, before, removed, added, after, explanation } = segment;
  const corrected = before + added + after;
  return el("div", { className: `edit-details ${kind}` }, [
    el("div", { className: "edit-label", text: LABELS[kind] }),
    el("div", { className: "edit-change" }, [
      el("span", { text: before + removed + after, attrs: JAPANESE }), " → ",
      corrected ? el("strong", { text: corrected, attrs: JAPANESE })
        : el("strong", { text: `(${t("correction.superfluous")})` }),
    ]),
    el("p", { text: explanation, attrs: { lang: languageOf(explanation) } }),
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
  const hasErrors = segments.some(({ kind }) => kind === "error");
  return el("div", { className: "correction" }, [
    el("div", { className: "corrected-text", attrs: JAPANESE },
      segments.map((segment) => (segment.kind === "correct" ? segment.text : editNode(segment)))),
    el("div", { className: "summary" }, [
      hasErrors ? null : el("p", { text: t("correction.no_errors") }),
      summary ? el("p", { text: summary, attrs: { lang: languageOf(summary) } }) : null,
    ]),
  ]);
}

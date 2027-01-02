// Text Correction: input of the text, the corrected text and the questions below it.

import { correctText, rejectEdit } from "./api.js";
import { correctionNode } from "./correction-text.js";
import { $, all } from "./dom.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";
import { t } from "./texts.js";

export const correctionView = createTextView({
  name: "correction",
  input: { label: t("correction.input"), placeholder: t("correction.input_example"), button: t("correction.check") },
  maxLength: limits.text,
  loading: t("correction.checking"),
  send: correctText,
  draw: ({ session, correction, level }, change) => {
    const reject = async (index, isRejected) => {
      if (!(await change(rejectEdit(session.id, index, isRejected)))) return;
      const position = correction.segments.slice(0, index).filter(({ kind }) => kind !== "correct").length;
      all(".corrected-text .edit", $("correction-area"))[position]?.focus();
    };
    return correction && correctionNode(correction, level, reject);
  },
});

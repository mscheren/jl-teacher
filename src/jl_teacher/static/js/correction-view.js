// Text Correction: input of the text, the corrected text and the questions below it.

import { correctText } from "./api.js";
import { correctionNode } from "./correction-text.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";
import { t } from "./texts.js";

export const correctionView = createTextView({
  name: "correction",
  input: { label: t("correction.input"), placeholder: t("correction.input_example"), button: t("correction.check") },
  maxLength: limits.text,
  loading: t("correction.checking"),
  send: correctText,
  draw: ({ correction, level }) => correction && correctionNode(correction, level),
});

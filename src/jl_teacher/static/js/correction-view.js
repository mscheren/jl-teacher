// Text Correction: input of the text, the corrected text and the questions below it.

import { correctText } from "./api.js";
import { correctionNode } from "./correction-text.js";
import { limits } from "./limits.js";
import { createTextView } from "./text-view.js";

export const correctionView = createTextView({
  name: "correction",
  input: { label: "Japanese text", placeholder: "Write a text in Japanese", button: "Check" },
  maxLength: limits.text,
  loading: "Checking text...",
  send: correctText,
  draw: ({ correction }) => correction && correctionNode(correction),
});

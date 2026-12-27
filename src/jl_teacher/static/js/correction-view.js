// Text Correction: input of the text, the corrected text and the questions below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { checkLength } from "./composer.js";
import { correctionNode } from "./correction-text.js";
import { $, loadingNode } from "./dom.js";
import { limits } from "./limits.js";
import { hidePopover } from "./popover.js";
import { createRequests } from "./running.js";
import { drawTextForm } from "./text-form.js";

let app = null;  // see main.js
let checks = null;  // requests with the text as input
let form = null;  // the current input, see text-form.js

/** The input for the text, with the reason if a text was rejected. */
function drawForm(container, text = "", error = "") {
  form?.cancel();
  form = drawTextForm(container, {
    label: "Japanese text", placeholder: "Write a text in Japanese", button: "Check", onSubmit: check, text, error,
  });
}

/** Check a text as the text of the open session (or of a new session if none is open). */
async function check(text) {
  if (!text.trim() || !checkLength(text, limits.text, "text")) return;
  const sessionId = await app.openForInput();
  if (sessionId === null) return;
  const data = await checks.run(sessionId, text, (options) => api.correctText(sessionId, text, options));
  if (data) app.update(data);
}

function drawArea() {
  const area = $("correction-area");
  const { correction } = app.current();
  const failure = checks.takeFailure(app.currentId());
  hidePopover();
  if (correction) area.replaceChildren(correctionNode(correction));
  else if (checks.running(app.currentId())) area.replaceChildren(loadingNode("Checking text...", checks.cancel));
  else drawForm(area, failure?.input, failure?.message);
}

export const correctionView = {
  init(shared) {
    app = shared;
    checks = createRequests(app, drawArea);
  },
  start() {
    drawForm($("correction-start"));
  },
  draw(data) {
    drawArea();
    $("chat").hidden = data.correction === null;  // questions need a corrected text
    drawMessages(data.messages);
  },
  leave() {
    form?.cancel();
    hidePopover();
    resetComposer();
  },
};

// Text Correction: input of the text, the corrected text and the questions below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { checkLength, inputHint, submitOnEnter } from "./composer.js";
import { correctionNode } from "./correction-text.js";
import { isTouch } from "./device.js";
import { $, el, loadingNode } from "./dom.js";
import { icon } from "./icons.js";
import { limits } from "./limits.js";
import { hidePopover } from "./popover.js";
import { createRequests } from "./running.js";
import { createVoiceBar } from "./voice-bar.js";
import { hasVoiceInput } from "./voice-setting.js";

let app = null;  // see main.js
let checks = null;  // requests with the text as input
let voiceBar = null;  // of the current form

/** The input for the text by keyboard or voice, with the reason if a text was rejected. */
function drawForm(container, text = "", error = "") {
  voiceBar?.cancel();
  const input = el("textarea", {
    attrs: { rows: "5", lang: "ja", "aria-label": "Japanese text", placeholder: inputHint("Write a text in Japanese") },
  });
  input.value = text;
  const submit = () => check(input.value);
  const bar = createVoiceBar({
    onState: () => {
      const isIdle = bar.state() === "idle";
      bar.element.hidden = isIdle;
      composer.hidden = !isIdle;
      if (!isTouch()) (isIdle ? input : bar).focus();
    },
    // at the cursor, so that a text can be dictated in parts
    onText: (spoken) => input.setRangeText(spoken, input.selectionStart, input.selectionEnd, "end"),
  });
  bar.element.hidden = true;
  voiceBar = bar;
  const composer = el("div", { className: "composer" }, [
    hasVoiceInput() ? el("button", {
      className: "icon-button record-button", on: { click: bar.listen },
      attrs: { type: "button", title: "Speak", "aria-label": "Speak" },
    }, [icon("mic")]) : null,
    input, el("button", { className: "button primary", text: "Check", attrs: { type: "submit" } }),
  ]);
  const form = el("form", { className: "text-form", on: {
    submit: (event) => { event.preventDefault(); submit(); },
  } }, [
    error ? el("p", { className: "form-error", text: error, attrs: { role: "alert" } }) : null,
    composer, bar.element,
  ]);
  submitOnEnter(input, submit);
  container.replaceChildren(form);
  if (!isTouch() && container.offsetParent !== null) input.focus();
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
    voiceBar?.cancel();
    hidePopover();
    resetComposer();
  },
};

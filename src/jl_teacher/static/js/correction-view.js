// Text Correction: input of the text, the corrected text and the questions below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { inputHint, submitOnEnter } from "./composer.js";
import { correctionNode } from "./correction-text.js";
import { isTouch } from "./device.js";
import { el, loadingNode, showError } from "./dom.js";
import { icon } from "./icons.js";
import { hidePopover } from "./popover.js";
import { createVoiceBar } from "./voice-bar.js";

const $ = (id) => document.getElementById(id);
const checking = new Set();  // ids of the sessions whose text is being checked
let app = null;  // see main.js
let opening = false;  // a new session is being created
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
    el("button", {
      className: "icon-button record-button", on: { click: bar.listen },
      attrs: { type: "button", title: "Speak", "aria-label": "Speak" },
    }, [icon("mic")]),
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
  if (!text.trim() || opening) return;
  opening = true;
  try {
    if (app.current() === null && !(await app.openNew())) return;
  } catch (error) {
    showError(error.message);
    return;
  } finally {
    opening = false;
  }
  const sessionId = app.currentId();
  const isOpen = () => app.currentId() === sessionId;
  checking.add(sessionId);
  drawArea(null);
  try {
    const data = await api.correctText(sessionId, text);
    checking.delete(sessionId);
    if (isOpen()) app.show(data);
    app.updateSession(data.session);
  } catch (error) {
    checking.delete(sessionId);
    if (isOpen()) drawForm($("correction-area"), text, error.message);
    else showError(error.message);
  }
}

function drawArea(correction) {
  const area = $("correction-area");
  hidePopover();
  if (correction) area.replaceChildren(correctionNode(correction));
  else if (checking.has(app.currentId())) area.replaceChildren(loadingNode("Checking text..."));
  else drawForm(area);
}

export const correctionView = {
  init(shared) {
    app = shared;
  },
  start() {
    drawForm($("correction-start"));
  },
  draw(data) {
    drawArea(data.correction);
    $("chat").hidden = data.correction === null;  // questions need a corrected text
    drawMessages(data.messages);
  },
  leave() {
    voiceBar?.cancel();
    hidePopover();
    resetComposer();
  },
};

// Text Correction: input of the text, the corrected text and the questions below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { inputHint, submitOnEnter } from "./composer.js";
import { correctionNode } from "./correction-text.js";
import { isTouch } from "./device.js";
import { el, loadingNode, showError } from "./dom.js";
import { hidePopover } from "./popover.js";

const $ = (id) => document.getElementById(id);
const checking = new Set();  // ids of the sessions whose text is being checked
let app = null;  // see main.js
let opening = false;  // a new session is being created

/** The input for the text, with the reason if a text was rejected. */
function drawForm(container, text = "", error = "") {
  const input = el("textarea", {
    attrs: { rows: "5", lang: "ja", "aria-label": "Japanese text", placeholder: inputHint("Write a text in Japanese") },
  });
  input.value = text;
  const submit = () => check(input.value);
  const form = el("form", { className: "text-form", on: {
    submit: (event) => { event.preventDefault(); submit(); },
  } }, [
    error ? el("p", { className: "form-error", text: error, attrs: { role: "alert" } }) : null,
    el("div", { className: "composer" }, [
      input, el("button", { className: "button primary", text: "Check", attrs: { type: "submit" } }),
    ]),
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
    hidePopover();
    resetComposer();
  },
};

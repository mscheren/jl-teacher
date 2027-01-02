// View of a function that takes one text per session and answers questions about the result.

import { drawMessages, resetComposer } from "./chat.js";
import { checkLength } from "./composer.js";
import { askConfirm } from "./confirm.js";
import { $, loadingNode, showError } from "./dom.js";
import { draftKey, loadDraft, saveDraft } from "./drafts.js";
import { hidePopover } from "./popover.js";
import { createRequests } from "./running.js";
import { drawTextForm } from "./text-form.js";
import { t } from "./texts.js";

/**
 * Create the view, see main.js. Its elements in the template are `<name>-start` and `<name>-area`.
 * @param {Object} options - What differs between the functions.
 * @param {string} options.name - The name of the view.
 * @param {{label: string, placeholder: string, button: string}} options.input - See drawTextForm().
 * @param {number} options.maxLength - The maximum number of characters.
 * @param {string} options.loading - Text while the request is running.
 * @param {(sessionId: number, text: string, options: Object) => Promise<Object>} options.send - Sends the text, see
 *   api.js.
 * @param {(data: Object, change: (answer: Promise<Object>) => Promise<boolean>) => HTMLElement|null} options.draw - The
 *   result of a session, null if there is none yet. `change` shows the answer of a request that changes the session and
 *   returns whether the session is still open.
 * @returns {Object} The view with the functions that main.js calls, `canPrefill` and `prefill`.
 */
export function createTextView({ name, input, maxLength, loading, send, draw }) {
  let app = null;  // see main.js
  let requests = null;  // with the text as input
  let form = null;  // the current input, see text-form.js

  const openDraft = () => draftKey(name, app.currentId());

  /** The input for the text, with the reason if a text was rejected. */
  function drawForm(container, text = "", failure = undefined) {
    form?.cancel();
    form = drawTextForm(container, { ...input, onSubmit: submit, text, draft: openDraft(), failure });
  }

  /** Send a text as the text of the open session (or of a new session if none is open). */
  async function submit(text) {
    if (!text.trim() || !checkLength(text, maxLength, "composer.long_text")) return;
    const draft = openDraft();
    const sessionId = await app.openForInput();
    if (sessionId === null) return;
    saveDraft(draft, "");
    const sent = draftKey(name, sessionId);
    saveDraft(sent, text);
    const data = await requests.run(sessionId, text, (options) => send(sessionId, text, options));
    if (!data) return;
    saveDraft(sent, "");
    app.update(data);
  }

  async function change(answer) {
    try {
      return app.update(await answer);
    } catch (error) {
      showError(error);
      return false;
    }
  }

  function drawArea() {
    const area = $(`${name}-area`);
    const result = draw(app.current(), change);
    const failure = requests.takeFailure(app.currentId());
    hidePopover();
    if (result) area.replaceChildren(result);
    else if (requests.running(app.currentId())) area.replaceChildren(loadingNode(loading, requests.cancel));
    else drawForm(area, failure?.input, failure);
    $("chat").hidden = result === null;
  }

  return {
    init(shared) {
      app = shared;
      requests = createRequests(app, drawArea);
    },
    start(text = "") {
      drawForm($(`${name}-start`), text);
    },
    /**
     * Ask before `prefill` replaces a text that was not sent.
     * @param {string} text - The new text.
     * @returns {Promise<boolean>} False if the user wants to keep the other one.
     */
    async canPrefill(text) {
      const unsent = loadDraft(draftKey(name));
      const isReplacing = unsent.trim() !== "" && unsent !== text;
      return !isReplacing || askConfirm(t("share.replace_question"), t("share.replace"));
    },
    /** Open the start page with a text in the input. @param {string} text */
    prefill(text) {
      app.openStart(name, text);
    },
    draw(data) {
      drawArea();
      drawMessages(data.messages);
    },
    leave() {
      form?.cancel();
      hidePopover();
      resetComposer();
    },
  };
}

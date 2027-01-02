// Form for a text by keyboard or voice.

import { inputHint, submitOnEnter } from "./composer.js";
import { isTouch } from "./device.js";
import { el, errorContent } from "./dom.js";
import { loadDraft, saveDraft } from "./drafts.js";
import { icon } from "./icons.js";
import { t } from "./texts.js";
import { createVoiceBar } from "./voice-bar.js";
import { hasVoiceInput } from "./voice-setting.js";

/**
 * Draw the form as the only content of a container.
 * @param {HTMLElement} container - The element.
 * @param {Object} options - The content and the reactions.
 * @param {string} options.label - Name of the input for screen readers.
 * @param {string} options.placeholder - What to write. The keys that work on this device are added.
 * @param {string} options.button - Text of the button.
 * @param {(text: string, isSpoken: boolean) => void} options.onSubmit - `isSpoken`: at least a part was dictated.
 * @param {number} [options.rows] - Height of the input in lines.
 * @param {string} [options.text] - Content of the input at the start.
 * @param {string|null} [options.draft] - Key under which the text is kept, see drafts.js.
 * @param {string} [options.recording] - Key under which a recording is kept, see kept-media.js. By default like `draft`.
 * @param {import("./dom.js").Failure} [options.failure] - Why the text was rejected.
 * @param {string} [options.lang] - Code of the language in which the user probably writes, by default Japanese.
 * @returns {{cancel: () => void, clear: (sent: string) => void}} `clear` empties the input unless it was changed since
 *   `sent` was submitted. `cancel` drops a running recording or recognition. Call it before the form is drawn again and
 *   when the view is left.
 */
export function drawTextForm(container, {
  label, placeholder, button, onSubmit, rows = 5, text = "", draft = null, recording = `voice-${draft}`, failure,
  lang = "ja",
}) {
  const input = el("textarea", {
    attrs: { rows: String(rows), lang, "aria-label": label, placeholder: inputHint(placeholder) },
  });
  input.value = text || loadDraft(draft);
  let isSpoken = false;
  const keep = () => saveDraft(draft, input.value);
  keep();
  const submit = () => onSubmit(input.value, isSpoken);
  const bar = createVoiceBar({
    onState: () => {
      const isIdle = bar.state() === "idle";
      const isKept = bar.state() === "kept";  // the text stays visible
      bar.element.hidden = isIdle;
      composer.hidden = !isIdle && !isKept;
      if (recordButton) recordButton.disabled = isKept;
      if (!isTouch() && container.offsetParent !== null) (isIdle ? input : bar).focus();
    },
    // at the cursor, so that a text can be dictated in parts
    onText: (spoken) => {
      input.setRangeText(spoken, input.selectionStart, input.selectionEnd, "end");
      isSpoken = true;
      keep();
    },
  });
  bar.element.hidden = true;
  const recordButton = hasVoiceInput() ? el("button", {
    className: "icon-button record-button", on: { click: bar.listen },
    attrs: { type: "button", title: t("recording.speak"), "aria-label": t("recording.speak") },
  }, [icon("mic")]) : null;
  const composer = el("div", { className: "composer" }, [
    recordButton, input, el("button", { className: "button primary", text: button, attrs: { type: "submit" } }),
  ]);
  const form = el("form", { className: "text-form", on: {
    submit: (event) => { event.preventDefault(); submit(); },
  } }, [
    failure?.message ? el("p", { className: "form-error", attrs: { role: "alert" } }, errorContent(failure)) : null,
    composer, bar.element,
  ]);
  input.addEventListener("input", () => {
    if (!input.value) isSpoken = false;
    keep();
  });
  submitOnEnter(input, submit);
  container.replaceChildren(form);
  if (!isTouch() && container.offsetParent !== null) input.focus();
  if (recordButton) bar.setPlace(recording);
  const clear = (sent) => {
    if (input.value !== sent) return;
    input.value = "";
    isSpoken = false;
    keep();
  };
  return { cancel: bar.cancel, clear };
}

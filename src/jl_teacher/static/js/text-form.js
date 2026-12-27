// Form for a text by keyboard or voice.

import { inputHint, submitOnEnter } from "./composer.js";
import { isTouch } from "./device.js";
import { el } from "./dom.js";
import { icon } from "./icons.js";
import { createVoiceBar } from "./voice-bar.js";
import { hasVoiceInput } from "./voice-setting.js";

/**
 * Draw the form as the only content of a container.
 * @param {HTMLElement} container
 * @param {Object} options
 * @param {string} options.label - Name of the input for screen readers.
 * @param {string} options.placeholder - What to write. The keys that work on this device are added.
 * @param {string} options.button - Text of the button.
 * @param {(text: string) => void} options.onSubmit
 * @param {string} [options.text] - Content of the input at the start.
 * @param {string} [options.error] - Why the text was rejected.
 * @returns {{cancel: () => void}} `cancel` drops a running recording or recognition. Call it before the form is drawn
 *   again and when the view is left.
 */
export function drawTextForm(container, { label, placeholder, button, onSubmit, text = "", error = "" }) {
  const input = el("textarea", {
    attrs: { rows: "5", lang: "ja", "aria-label": label, placeholder: inputHint(placeholder) },
  });
  input.value = text;
  const submit = () => onSubmit(input.value);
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
  const composer = el("div", { className: "composer" }, [
    hasVoiceInput() ? el("button", {
      className: "icon-button record-button", on: { click: bar.listen },
      attrs: { type: "button", title: "Speak", "aria-label": "Speak" },
    }, [icon("mic")]) : null,
    input, el("button", { className: "button primary", text: button, attrs: { type: "submit" } }),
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
  return { cancel: bar.cancel };
}

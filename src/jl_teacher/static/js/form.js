// Labelled form fields with a hint and an error message.

import { all, el } from "./dom.js";

/**
 * A single-line input.
 * @param {string} name - The name of the field.
 * @param {string} value - The content.
 * @param {string} [placeholder] - Shown while it is empty.
 * @param {Object} [attrs] - Attributes, which can replace the type.
 * @returns {HTMLInputElement} The input.
 */
export function textInput(name, value, placeholder = "", attrs = {}) {
  const input = el("input", {
    attrs: {
      type: "text", name, placeholder, autocomplete: "off", autocapitalize: "off", spellcheck: "false", ...attrs,
    },
  });
  input.value = value;
  return input;
}

/**
 * A selection.
 * @param {string} name - The name of the field.
 * @param {string[][]} options - Pairs of value and text.
 * @param {string} value - The selected one.
 * @returns {HTMLSelectElement} The selection.
 */
export function select(name, options, value) {
  const nodes = options.map(([key, text]) => el("option", { text, attrs: { value: key } }));
  const node = el("select", { attrs: { name } }, nodes);
  node.value = value;
  return node;
}

/**
 * An input, a text area or a selection with its label.
 * @param {string} label - The label.
 * @param {HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement} input - The control.
 * @param {string} [hint] - Shown below it and read out together with the label.
 * @returns {HTMLElement} The element with both.
 */
export function field(label, input, hint = "") {
  const id = `field-${input.name}`;
  input.id = id;
  input.setAttribute("aria-describedby", `${id}-hint ${id}-error`);
  return el("div", { className: "field" }, [
    el("label", { text: label, attrs: { for: id } }), input,
    hint ? el("p", { className: "hint", text: hint, attrs: { id: `${id}-hint` } }) : null,
    el("p", { className: "form-error", attrs: { id: `${id}-error` } }),
  ]);
}

/**
 * A checkbox with its label.
 * @param {string} name - The name of the field.
 * @param {string} label - The label.
 * @param {boolean} isChecked - The state.
 * @param {string} [hint] - Shown below it and read out together with the label.
 * @returns {HTMLElement} The element with both.
 */
export function checkbox(name, label, isChecked, hint = "") {
  const id = `field-${name}`;
  const input = el("input", { attrs: { type: "checkbox", name, id, "aria-describedby": `${id}-hint` } });
  input.checked = isChecked;
  return el("div", { className: "field" }, [
    el("label", { className: "check" }, [input, el("span", { text: label })]),
    hint ? el("p", { className: "hint", text: hint, attrs: { id: `${id}-hint` } }) : null,
  ]);
}

/**
 * Checkboxes with a common name.
 * @param {string} label - The label of the group.
 * @param {string} name - The common name of the fields.
 * @param {string[][]} options - Pairs of value and text.
 * @param {string[]} values - The selected ones.
 * @returns {HTMLElement} The group.
 */
export function checkboxGroup(label, name, options, values) {
  const boxes = options.map(([value, text]) => {
    const attrs = { type: "checkbox", name, value, "aria-describedby": `field-${name}-error` };
    const input = el("input", { attrs });
    input.checked = values.includes(value);
    return el("label", { className: "check" }, [input, el("span", { text })]);
  });
  return el("fieldset", { className: "field check-group" }, [
    el("legend", { text: label }), el("div", {}, boxes),
    el("p", { className: "form-error", attrs: { id: `field-${name}-error` } }),
  ]);
}

/**
 * Show the messages at their fields, remove older ones and move the focus to the first wrong field.
 * @param {HTMLElement} root - Contains the fields.
 * @param {Object<string, string>} messages - By field name.
 */
export function showFieldErrors(root, messages) {
  let first = null;
  for (const input of /** @type {NodeListOf<HTMLInputElement>} */ (all("input, select, textarea", root))) {
    const message = messages[input.name] ?? "";
    const error = document.getElementById(`field-${input.name}-error`);
    if (error) error.textContent = message;
    input.setAttribute("aria-invalid", String(Boolean(message)));
    if (message) first ??= input;
  }
  const details = first?.closest("details");
  if (details) details.open = true;
  first?.focus();
}

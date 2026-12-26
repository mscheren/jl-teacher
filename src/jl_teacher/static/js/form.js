// Labelled form fields with a hint and an error message.

import { all, el } from "./dom.js";

/** A single-line input. `attrs` can replace the type. */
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
 * @param {string} name
 * @param {string[][]} options - Pairs of value and text.
 * @param {string} value - The selected one.
 */
export function select(name, options, value) {
  const nodes = options.map(([key, text]) => el("option", { text, attrs: { value: key } }));
  const node = el("select", { attrs: { name } }, nodes);
  node.value = value;
  return node;
}

/** An input or selection with its label. The hint is read out together with the label. */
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
 * Show the messages at their fields, remove older ones and move the focus to the first wrong field.
 * @param {HTMLElement} root
 * @param {Object<string, string>} messages - By field name.
 */
export function showFieldErrors(root, messages) {
  let first = null;
  for (const input of /** @type {NodeListOf<HTMLInputElement>} */ (all("input, select", root))) {
    const message = messages[input.name] ?? "";
    document.getElementById(`${input.id}-error`).textContent = message;
    input.setAttribute("aria-invalid", String(Boolean(message)));
    if (message) first ??= input;
  }
  const details = first?.closest("details");
  if (details) details.open = true;
  first?.focus();
}

// Field for an API key. The stored key itself is never sent to the browser.

import { el } from "./dom.js";
import { field, textInput } from "./form.js";

const STATES = {
  ui: "Stored. Enter another key to replace it.",
  env: "Set in .env. Enter a key to use another one.",
};

/**
 * @param {string} name
 * @param {string} label
 * @param {{key_source: string|null, key_page: string, is_key_required?: boolean}} state
 */
export function keyField(name, label, { key_source: source, key_page: page, is_key_required: isRequired = true }) {
  const attrs = { type: "password", autocomplete: "new-password" };
  const input = textInput(name, "", source ? "Key is set" : "", attrs);
  const link = el("a", { text: "Create a key", attrs: { href: page, target: "_blank", rel: "noopener" } });
  return el("div", {}, [
    field(label, input, STATES[source] ?? (isRequired ? "No key is set." : "No key is set. It is optional.")),
    page && !source ? el("p", { className: "hint" }, [link]) : null,
  ]);
}

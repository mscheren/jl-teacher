// Field for an API key. The stored key itself is never sent to the browser.

import { el } from "./dom.js";
import { field, textInput } from "./form.js";
import { t } from "./texts.js";

const STATES = {
  ui: t("settings.key_stored"),
  env: t("settings.key_in_env"),
};

/**
 * The field for a key, which shows whether one is stored.
 * @param {string} name - The name of the field.
 * @param {string} label - The label.
 * @param {{key_source: string|null, key_page: string, is_key_required?: boolean}} state - Where the present key comes
 *   from and where to get one.
 * @returns {HTMLElement} The field.
 */
export function keyField(name, label, { key_source: source, key_page: page, is_key_required: isRequired = true }) {
  const attrs = { type: "password", autocomplete: "new-password" };
  const input = textInput(name, "", source ? t("settings.key_set") : "", attrs);
  const link = el("a", { text: t("settings.create_key"), attrs: { href: page, target: "_blank", rel: "noopener" } });
  return el("div", {}, [
    field(label, input, STATES[source] ?? (isRequired ? t("settings.key_missing") : t("settings.key_optional"))),
    page && !source ? el("p", { className: "hint" }, [link]) : null,
  ]);
}

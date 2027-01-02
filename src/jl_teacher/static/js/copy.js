// Button that copies a text.

import { el, showError } from "./dom.js";
import { icon } from "./icons.js";
import { LOCALE, t } from "./texts.js";

const CONFIRMED_FOR = 2000;  // milliseconds

/** Copy without the clipboard of the browser, which needs HTTPS on other devices in the network. */
function copySelection(text) {
  const active = /** @type {HTMLElement|null} */ (document.activeElement);
  const field = el("textarea", { className: "visually-hidden", attrs: { readonly: "" } });
  field.value = text;
  (document.querySelector("dialog[open]") ?? document.body).append(field);  // an open dialog blocks the page behind it
  field.focus({ preventScroll: true });
  field.select();
  const isCopied = document.execCommand("copy");
  field.remove();
  active?.focus({ preventScroll: true });
  if (!isCopied) throw new Error(t("error.not_copied"));
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    copySelection(text);
  }
}

/**
 * Create the button.
 * @param {() => string} getText - The text to copy.
 * @returns {HTMLButtonElement} The button. It confirms the copy with its icon and its name.
 */
export function copyButton(getText) {
  let timer = null;
  const button = el("button", { className: "icon-button copy-button", attrs: { type: "button", lang: LOCALE } });
  const draw = (isCopied) => {
    const label = t(isCopied ? "action.copied" : "action.copy");
    button.title = label;
    button.setAttribute("aria-label", label);
    button.replaceChildren(icon(isCopied ? "done" : "copy"));
  };
  button.addEventListener("click", async () => {
    try {
      await copy(getText());
      draw(true);
      clearTimeout(timer);
      timer = setTimeout(() => draw(false), CONFIRMED_FOR);
    } catch (error) {
      showError(error);
    }
  });
  draw(false);
  return button;
}

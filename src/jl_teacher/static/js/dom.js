// DOM helpers. Text is always set via textContent, never as HTML (model output is untrusted).

import { limits } from "./limits.js";
import { t } from "./texts.js";

/**
 * An element of the page. Without a type, because the id does not tell which kind of element it is.
 * @param {string} id - The id of the element.
 * @returns {any} The element, null if there is none.
 */
export const $ = (id) => document.getElementById(id);

/**
 * All elements that match a selector.
 * @param {string} selector - The CSS selector.
 * @param {ParentNode} [root] - Where to search, by default the page.
 * @returns {NodeListOf<HTMLElement>} The elements in the order of the page.
 */
export const all = (selector, root = document) => root.querySelectorAll(selector);

/**
 * Create an element.
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag - The name of the element.
 * @param {{className?: string, text?: string, attrs?: Object, on?: Object}} [props] - attrs: attributes, on: event
 *   handlers ({click: fn}).
 * @param {Array<Node|string|null>} [children] - The content, null is left out.
 * @returns {HTMLElementTagNameMap[K]} The element.
 */
export function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  if (props.className) node.className = props.className;
  if (props.text !== undefined) node.textContent = props.text;
  for (const [name, value] of Object.entries(props.attrs || {})) node.setAttribute(name, value);
  for (const [event, handler] of Object.entries(props.on || {})) node.addEventListener(event, handler);
  for (const child of children) {
    if (child !== null && child !== undefined) node.append(child);
  }
  return node;
}

/**
 * Spinner with a text and a cancel button.
 * @param {string} text - What is running.
 * @param {() => void} onCancel - Called by the button.
 * @returns {HTMLElement} The element.
 */
export function loadingNode(text, onCancel) {
  return el("div", { className: "loading" }, [
    el("div", { className: "spinner" }), el("span", { text }),
    el("button", { className: "button", text: t("action.cancel"), attrs: { type: "button" }, on: { click: onCancel } }),
  ]);
}

/** @typedef {{message: string, page?: string}} Failure - `page`: solves the error, see `request` in http.js. */

/**
 * A link to a page of the app on which the user can enter a key.
 * @param {string} page - `setup` or `settings`.
 * @returns {HTMLElement} The link. It closes an open dialog.
 */
export const keyPageLink = (page) => el("a", {
  text: page === "setup" ? t("setup.guide") : t("settings.title"), attrs: { href: `#/${page}` },
  on: { click: () => { /** @type {HTMLDialogElement|null} */ (document.querySelector("dialog[open]"))?.close(); } },
});

/**
 * The content of an error message.
 * @param {Failure} failure - The error.
 * @returns {Array<Node|string>} The text, with a link if a page of the app solves the error.
 */
export const errorContent = ({ message, page }) => (page ? [message, " ", keyPageLink(page)] : [message]);

let toastTimer = null;
const hideToast = () => { $("toast").hidden = true; };
const hideToastWithLink = () => { if ($("toast").querySelector("a")) hideToast(); };

/**
 * Show an error message for a few seconds, one with a link until it is closed or another page is opened. An open dialog
 * contains it, because everything else is behind the dialog.
 * @param {string|Failure} error - The text, or an error.
 */
export function showError(error) {
  const failure = typeof error === "string" ? { message: error } : error;
  const toast = document.getElementById("toast");
  const parent = document.querySelector("dialog[open]") ?? document.body;
  if (toast.parentElement !== parent) parent.append(toast);
  toast.replaceChildren(...errorContent(failure));
  toast.hidden = false;
  clearTimeout(toastTimer);
  if (!failure.page) {
    toastTimer = setTimeout(hideToast, 5000);
    return;
  }
  toast.append(el("button", {
    className: "toast-close", text: "×", attrs: { type: "button", "aria-label": t("action.close") },
    on: { click: hideToast },
  }));
  window.addEventListener("hashchange", hideToastWithLink, { capture: true });  // before the next page shows an error
}

/**
 * Keep the error message visible after its dialog was closed.
 * @param {HTMLElement} dialog - The closed dialog.
 */
export function freeToast(dialog) {
  const toast = $("toast");
  if (dialog.contains(toast)) document.body.append(toast);
}

/**
 * Replace the content of an element with an inline text input; resolves with the new value or null (cancelled). Enter
 * and Escape return the focus to the element that had it before.
 * @param {HTMLElement} target - Element whose text is edited (hidden while editing).
 * @param {string} value - Initial value.
 * @returns {Promise<string|null>} The new value, null if it was cancelled.
 */
export function inlineEdit(target, value) {
  return new Promise((resolve) => {
    const previous = document.activeElement;
    const input = el("input", { attrs: { type: "text", maxlength: limits.name, "aria-label": t("session.name") } });
    input.value = value;
    target.hidden = true;
    target.after(input);
    input.focus();
    input.select();
    let done = false;
    const close = (result) => {
      done = true;
      input.remove();
      target.hidden = false;
      resolve(result);
    };
    input.addEventListener("keydown", (event) => {
      event.stopPropagation();
      if (event.isComposing || !["Enter", "Escape"].includes(event.key)) return;
      event.preventDefault();  // Enter would otherwise press the button that gets the focus
      const result = event.key === "Enter" ? input.value.trim() || null : null;
      done = true;  // moving the focus fires blur
      if (previous instanceof HTMLElement) previous.focus();
      close(result);
    });
    input.addEventListener("click", (event) => event.stopPropagation());
    input.addEventListener("blur", () => { if (!done) close(input.value.trim() || null); });
  });
}

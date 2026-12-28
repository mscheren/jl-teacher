// DOM helpers. Text is always set via textContent, never as HTML (model output is untrusted).

import { limits } from "./limits.js";
import { t } from "./texts.js";

/**
 * An element of the page. Without a type, because the id does not tell which kind of element it is.
 * @param {string} id
 * @returns {any}
 */
export const $ = (id) => document.getElementById(id);

/**
 * All elements that match a selector.
 * @param {string} selector
 * @param {ParentNode} [root]
 * @returns {NodeListOf<HTMLElement>}
 */
export const all = (selector, root = document) => root.querySelectorAll(selector);

/**
 * Create an element.
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {{className?: string, text?: string, attrs?: Object, on?: Object}} [props] - attrs: attributes,
 *   on: event handlers ({click: fn}).
 * @param {Array<Node|string|null>} [children]
 * @returns {HTMLElementTagNameMap[K]}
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

/** Spinner with a text and a cancel button. */
export function loadingNode(text, onCancel) {
  return el("div", { className: "loading" }, [
    el("div", { className: "spinner" }), el("span", { text }),
    el("button", { className: "button", text: t("action.cancel"), attrs: { type: "button" }, on: { click: onCancel } }),
  ]);
}

let toastTimer = null;

/** Show an error message for a few seconds. */
export function showError(message) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 5000);
}

/**
 * Replace the content of an element with an inline text input; resolves with the new value or null (cancelled).
 * Enter and Escape return the focus to the element that had it before.
 * @param {HTMLElement} target - Element whose text is edited (hidden while editing).
 * @param {string} value - Initial value.
 * @returns {Promise<string|null>}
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

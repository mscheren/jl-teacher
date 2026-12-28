// Status and actions of an impression, shared by the list and the page of one impression.

import { deleteSession } from "./api.js";
import { practiseAgain } from "./api-impressions.js";
import { all, el, showError } from "./dom.js";
import { dropPhoto, isReading, readingError, readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";

/** Identifies a control of an impression, see `redraw`. */
export const controlKey = (id, name) => `${id}:${name}`;

/**
 * Replace the content of a container. The focus stays on the same control, or moves to the link of its impression or to
 * `fallback`.
 * @param {HTMLElement} container
 * @param {Node[]} nodes
 * @param {HTMLElement} fallback
 */
export function redraw(container, nodes, fallback) {
  const active = /** @type {HTMLElement} */ (document.activeElement);
  const focused = container.contains(active) ? active : null;
  container.replaceChildren(...nodes);
  if (!focused) return;
  const { key = "" } = focused.dataset;
  const controls = Array.from(all("[data-key]", container));
  const find = (name) => controls.find((control) => control.dataset.key === name);
  (find(key) ?? find(controlKey(key.split(":")[0], "open")) ?? fallback).focus();
}

/** One line about the use in the learning focus. */
export function statusNode({ session: { id }, focus: { status, report } }) {
  const line = (...content) => el("p", { className: "hint impression-status" }, content);
  if (status === "used") {
    return line(el("a", {
      text: "Used in a learning focus", attrs: { href: routeTo("focus", report), "data-key": controlKey(id, "report") },
    }));
  }
  if (status === "waiting") return line("Waiting for the next learning focus");
  if (status === "unused") return line("Not used");
  if (isReading(id)) return line("Reading the photo...");
  const error = readingError(id);
  return line(error ? `Not read yet: ${error}` : "Not read yet");
}

/**
 * The buttons that suit the status.
 * @param {Object} item - See SessionPayload in web/payloads.py.
 * @param {{onChange: (item: Object) => void, onDelete: () => void}} handlers
 */
export function actionNodes({ session: { id, name }, focus: { status } }, { onChange, onDelete }) {
  const button = (text, click) => el("button", {
    className: "button", text, on: { click },
    attrs: { type: "button", "aria-label": `${text}: ${name}`, "data-key": controlKey(id, text) },
  });
  const run = (action) => async () => {
    try {
      await action();
    } catch (error) {
      showError(error.message);
    }
  };
  const remove = run(async () => {
    if (!confirm(`Delete the impression "${name}"?`)) return;
    await deleteSession(id);
    dropPhoto(id);
    onDelete();
  });
  return [
    status === "unread" && !isReading(id) ? button("Try again", () => readPhotos([id])) : null,
    status === "used" || status === "unused"
      ? button("Practise again", run(async () => onChange(await practiseAgain(id)))) : null,
    button("Delete", remove),
  ].filter((node) => node !== null);
}

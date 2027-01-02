// Status and actions of an impression, shared by the list and the page of one impression.

import { deleteSession } from "./api.js";
import { practiseAgain } from "./api-impressions.js";
import { askConfirm } from "./confirm.js";
import { all, el, errorContent, showError } from "./dom.js";
import { dropDrafts } from "./drafts.js";
import { dropPhoto, isReading, readingError, readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { t } from "./texts.js";

/**
 * Identifies a control of an impression, see `redraw`.
 * @param {number|string} id - The session.
 * @param {string} name - The control.
 * @returns {string} The value for `data-key`.
 */
export const controlKey = (id, name) => `${id}:${name}`;

/**
 * Replace the content of a container. The focus stays on the same control, or moves to the link of its impression or to
 * `fallback`.
 * @param {HTMLElement} container - The element.
 * @param {Node[]} nodes - The new content.
 * @param {HTMLElement} fallback - Gets the focus if neither the same control nor the link exists.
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

/**
 * One line about the use in the learning focus.
 * @param {Object} item - See SessionPayload in web/payloads.py.
 * @returns {HTMLElement} The line.
 */
export function statusNode({ session: { id }, focus: { status, report } }) {
  const line = (...content) => el("p", { className: "hint impression-status" }, content);
  if (status === "used") {
    return line(el("a", {
      text: t("impression.used"), attrs: { href: routeTo("focus", report), "data-key": controlKey(id, "report") },
    }));
  }
  if (status === "waiting") return line(t("impression.waiting"));
  if (status === "unused") return line(t("impression.unused"));
  if (isReading(id)) return line(t("impression.reading"));
  const error = readingError(id);
  if (!error) return line(t("impression.unread"));
  return line(...errorContent({ message: t("impression.unread_reason", { error: error.message }), page: error.page }));
}

/**
 * The buttons that suit the status.
 * @param {Object} item - See SessionPayload in web/payloads.py.
 * @param {{onChange: (item: Object) => void, onDelete: () => void}} handlers - Called after a change.
 * @returns {Node[]} The buttons.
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
      showError(error);
    }
  };
  const remove = run(async () => {
    if (!(await askConfirm(t("impression.delete_question", { name }), t("action.delete")))) return;
    await deleteSession(id);
    dropDrafts(id);
    dropPhoto(id);
    onDelete();
  });
  return [
    status === "unread" && !isReading(id) ? button(t("action.try_again"), () => readPhotos([id])) : null,
    status === "used" || status === "unused"
      ? button(t("impression.practise_again"), run(async () => onChange(await practiseAgain(id)))) : null,
    button(t("action.delete"), remove),
  ].filter((node) => node !== null);
}

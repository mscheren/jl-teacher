// What prevents the notifications of the learning focus on this phone, with the way to the system settings.

import { listAlertProblems, openAlertSettings } from "./api.js";
import { el, showError } from "./dom.js";
import { t } from "./texts.js";

const PROBLEMS = {
  notifications: [t("reminder.no_notifications"), t("reminder.allow_notifications")],
  exact: [t("reminder.not_exact"), t("reminder.allow_exact")],
  battery: [t("reminder.battery"), t("reminder.open_settings")],
};

/** @type {HTMLElement|null} */
let shown = null;  // of the open settings page

function problemNode(problem) {
  const [text, action] = PROBLEMS[problem];
  const open = () => openAlertSettings(problem).catch((error) => showError(error.message));
  return el("div", {}, [
    el("p", { className: "hint", text }),
    el("button", { className: "button", text: action, attrs: { type: "button" }, on: { click: open } }),
  ]);
}

/** Update the problems on the open settings page. */
export async function updateAlertProblems() {
  const node = shown;
  if (!node || document.hidden) return;
  try {
    node.replaceChildren(...(await listAlertProblems()).map(problemNode));
  } catch (error) {
    showError(error.message);
  }
}

/**
 * The present problems with the saved settings. Updated when the user returns from the system settings.
 * @returns {HTMLElement} The element, which is updated in place.
 */
export function alertProblems() {
  shown = el("div", { className: "alert-problems", attrs: { role: "status" } });
  updateAlertProblems();
  return shown;
}

/** Wire up the events, once. */
export function initAlertProblems() {
  document.addEventListener("visibilitychange", updateAlertProblems);
}

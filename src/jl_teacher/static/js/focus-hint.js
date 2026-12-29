// Hint at a learning focus that was created in the background and has not been opened yet.

import { getLatestFocus } from "./api.js";
import { $, el } from "./dom.js";
import { routeTo } from "./router.js";
import { loadChoice, saveChoice } from "./storage.js";
import { languageOf, parts } from "./texts.js";

const SEEN_KEY = "jl-teacher-focus-seen";
const INTERVAL = 60_000;  // as in reminder_thread.py

// The id is not enough: a report without the model is replaced under the same id
const keyOf = ({ id, created_at: time }) => `${id} ${time}`;

let seen = loadChoice(SEEN_KEY);

function draw(report) {
  const isNew = report !== null && keyOf(report) !== seen;
  $("focus-badge").hidden = $("focus-news").hidden = !isNew;
  if (!isNew) {
    $("focus-news").replaceChildren();
    return;
  }
  const [before, title, after] = parts("focus.news", { title: report.title });
  $("focus-news").replaceChildren(
    before, el("a", { text: title, attrs: { href: routeTo("focus", report.id), lang: languageOf(title) } }), after,
  );
}

/**
 * The latest report is shown on its page.
 * @param {Object} report - See FocusReport in repository/focus.py.
 */
export function markSeen(report) {
  seen = keyOf(report);
  saveChoice(SEEN_KEY, seen);
  draw(null);
}

/**
 * Look for a new report now and then every minute while the page is visible.
 * @param {() => void} onNew - Called while the hint is shown.
 */
export function initFocusHint(onNew) {
  const check = async () => {
    if (document.hidden) return;
    try {
      const { report } = await getLatestFocus();
      draw(report);
      if (!$("focus-news").hidden) onNew();
    } catch {
      // the next check may work
    }
  };
  document.addEventListener("visibilitychange", check);
  setInterval(check, INTERVAL);
  check();
}

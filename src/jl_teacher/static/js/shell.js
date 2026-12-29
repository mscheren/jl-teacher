// Functions that the Android shell calls (MainActivity.kt), as window.jlTeacher.

import { cancelQuestion } from "./confirm.js";
import { closeDrawer } from "./drawer.js";
import { stopAudio } from "./player.js";
import { parentRoute } from "./router.js";
import { updateAlertProblems } from "./settings-alerts.js";
import { share } from "./share-sheet.js";
import { closeSheet } from "./sheet.js";
import { cancelRecording } from "./voice-bar.js";

/** One step back: question, sheet, drawer, session, function. Returns false on the start page, so the app can exit. */
function back() {
  if (cancelQuestion() || closeSheet() || closeDrawer()) return true;
  if (document.getElementById("profile-dialog")) return false;  // nothing behind the dialog can be used
  const parent = parentRoute(location.hash);
  if (parent === null) return false;
  location.hash = parent;
  return true;
}

/** The app goes to the background: stop listening and speaking. */
function pause() {
  cancelRecording();
  stopAudio();
}

/** Offer the functions to the Android app as `window.jlTeacher`. */
export function initShell() {
  Object.assign(window, { jlTeacher: { back, pause, share, updateAlertProblems } });
}

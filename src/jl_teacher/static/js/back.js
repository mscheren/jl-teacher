// Back button of the Android shell, which calls window.jlTeacher.back().

import { closeDrawer } from "./drawer.js";
import { parentRoute } from "./router.js";
import { closeSheet } from "./sheet.js";

/** One step back: sheet, drawer, session, function. Returns false on the start page, so the shell can exit. */
function back() {
  if (closeSheet() || closeDrawer()) return true;
  const parent = parentRoute(location.hash);
  if (parent === null) return false;
  location.hash = parent;
  return true;
}

export function initBack() {
  window.jlTeacher = { back };
}

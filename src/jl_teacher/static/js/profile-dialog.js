// Choice of language and level at the first start. The page contains the dialog only until a level is stored.

import { saveProfile } from "./api.js";
import { $ } from "./dom.js";
import { loadChoice, saveChoice } from "./storage.js";

const LEVEL_KEY = "jl-teacher-profile-level";  // the selected level for the dialog in another language

/** Store the choice and load the page again, because its texts depend on both. */
async function save(dialog, language, level) {
  dialog.inert = true;
  $("profile-error").textContent = "";
  try {
    await saveProfile(language, level);
    location.reload();
  } catch (error) {
    dialog.inert = false;
    $("profile-error").textContent = error.message;
  }
}

/** Show the dialog if the page contains it. */
export function initProfileDialog() {
  const dialog = /** @type {HTMLDialogElement|null} */ (document.getElementById("profile-dialog"));
  if (!dialog) return;
  const form = /** @type {HTMLFormElement} */ ($("profile-form"));
  const language = /** @type {HTMLSelectElement} */ ($("profile-language"));
  const levels = /** @type {RadioNodeList} */ (form.elements.namedItem("level"));
  levels.value = loadChoice(LEVEL_KEY) ?? "";
  saveChoice(LEVEL_KEY, null);
  // Without a level the dialog returns in the new language
  language.addEventListener("change", () => {
    saveChoice(LEVEL_KEY, levels.value || null);
    save(dialog, language.value, null);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    save(dialog, language.value, levels.value);
  });
  // Browsers close a dialog at the second Escape, although the first one was prevented
  dialog.addEventListener("cancel", (event) => event.preventDefault());
  dialog.addEventListener("close", () => dialog.showModal());
  dialog.showModal();
}

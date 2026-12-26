// Export and import of all sessions on the start page. The export is a link to the file.

import { importSessions } from "./api.js";
import { $ } from "./dom.js";

/** What happened to the sessions of the file. */
function summary({ added, skipped }) {
  const text = `${added} ${added === 1 ? "session" : "sessions"} added`;
  return skipped > 0 ? `${text}, ${skipped} skipped (already in the app).` : `${text}.`;
}

/**
 * Wire up the import.
 * @param {() => void} onImported - Called after sessions were added.
 */
export function initTransfer(onImported) {
  const button = $("import-sessions");
  const input = /** @type {HTMLInputElement} */ ($("file-import"));
  const status = $("import-status");
  button.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const [file] = input.files;
    input.value = "";  // the same file can be chosen again
    if (!file) return;
    button.toggleAttribute("disabled", true);
    status.textContent = "Importing...";
    try {
      const result = await importSessions(file);
      status.textContent = summary(result);
      onImported();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.toggleAttribute("disabled", false);
    }
  });
}

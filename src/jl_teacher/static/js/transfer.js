// Export and import of all sessions on the start page. The export is a link to the file.

import { importSessions } from "./api.js";
import { $ } from "./dom.js";
import { tracked } from "./running.js";
import { t } from "./texts.js";

/** What happened to the sessions of the file. */
function summary({ added, skipped }) {
  return skipped > 0
    ? t("transfer.added_and_skipped", { count: added, skipped }) : t("transfer.added", { count: added });
}

/**
 * Wire up the import.
 * @param {() => void} onImported - Called after sessions were added.
 */
export function initTransfer(onImported) {
  const button = $("import-sessions");
  const input = /** @type {HTMLInputElement} */ ($("file-import"));
  const status = $("import-status");
  const report = (text) => {
    status.textContent = text;
    status.scrollIntoView({ block: "nearest" });  // below the visible area on phones
  };
  button.addEventListener("click", () => input.click());
  input.addEventListener("change", async () => {
    const [file] = input.files;
    input.value = "";  // the same file can be chosen again
    if (!file) return;
    button.toggleAttribute("disabled", true);
    report(t("transfer.running"));
    try {
      const result = await tracked(importSessions(file));
      report(summary(result));
      onImported();
    } catch (error) {
      report(error.message);
    } finally {
      button.toggleAttribute("disabled", false);
    }
  });
}

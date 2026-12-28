// Fields for the OAuth client of Google Drive on the settings page, with the instruction how to create one.

import { el } from "./dom.js";
import { field, textInput } from "./form.js";
import { parts, t } from "./texts.js";

const CONSOLE = "https://console.cloud.google.com";
/** @type {[import("./texts.js").TextKey, string][]} */
const STEPS = [
  ["drive.step_project", "/projectcreate"],
  ["drive.step_api", "/apis/library/drive.googleapis.com"],
  ["drive.step_consent", "/auth/overview"],
  ["drive.step_client", "/auth/clients"],
];

const WRONG_TYPE = t("drive.wrong_type");
const WRONG_FILE = t("drive.wrong_file");

function instruction() {
  return el("details", {}, [
    el("summary", { text: t("drive.instruction") }),
    el("ol", { className: "storage-steps" }, STEPS.map(([key, path]) => {
      const [before, text, after] = parts(key);
      const attrs = { href: `${CONSOLE}${path}`, target: "_blank", rel: "noopener" };
      return el("li", {}, [before, el("a", { text, attrs }), after]);
    })),
  ]);
}

/** Id and secret from the content of the JSON file. Throws an Error with a message for the user. */
function clientOf(content) {
  let data = null;
  try {
    data = JSON.parse(content);
  } catch {
    throw new Error(WRONG_FILE);
  }
  if (data?.web) throw new Error(WRONG_TYPE);
  const { client_id: id, client_secret: secret } = data?.installed ?? {};
  if (!id || !secret) throw new Error(WRONG_FILE);
  return { id, secret };
}

/**
 * The fields. The JSON file fills in id and secret.
 * @returns {HTMLElement[]} The fields.
 */
export function driveFields() {
  const id = textInput("storage.client_id", "", "....apps.googleusercontent.com");
  const secret = textInput("storage.client_secret", "", "", { type: "password", autocomplete: "new-password" });
  const file = el("input", { attrs: { type: "file", name: "storage.client_file", accept: ".json,application/json" } });
  const fileField = field(t("drive.file"), file);
  file.addEventListener("change", async () => {
    const error = fileField.querySelector(".form-error");
    error.textContent = "";
    if (file.files.length === 0) return;
    try {
      const client = clientOf(await file.files[0].text());
      [id.value, secret.value] = [client.id, client.secret];
    } catch (problem) {
      error.textContent = problem.message;
    }
  });
  return [
    el("p", { className: "hint", text: t("drive.intro") }),
    instruction(), fileField,
    field(t("drive.client_id"), id, t("drive.client_id_hint")),
    field(t("drive.client_secret"), secret),
  ];
}

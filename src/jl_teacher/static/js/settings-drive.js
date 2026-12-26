// Fields for the OAuth client of Google Drive on the settings page, with the instruction how to create one.

import { el } from "./dom.js";
import { field, textInput } from "./form.js";

const CONSOLE = "https://console.cloud.google.com";
const STEPS = [
  ["Create a project", "/projectcreate", " in the Google Cloud Console, or use an existing one."],
  ["Activate the Google Drive API", "/apis/library/drive.googleapis.com", " for the project."],
  ["Set up the consent screen", "/auth/overview", ". Then publish the app under \"Audience\", because in the state " +
    "\"Testing\" the login ends after 7 days."],
  ["Create a client", "/auth/clients", " of type \"Desktop app\" and download its JSON file."],
];

const WRONG_TYPE = "This client has another type. Please create a client of type \"Desktop app\".";
const WRONG_FILE = "This is not the JSON file of a Google client.";

function instruction() {
  return el("details", {}, [
    el("summary", { text: "How to get a client" }),
    el("ol", { className: "storage-steps" }, STEPS.map(([text, path, rest]) => el("li", {}, [
      el("a", { text, attrs: { href: `${CONSOLE}${path}`, target: "_blank", rel: "noopener" } }), rest,
    ]))),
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

/** The fields. The JSON file fills the other two. */
export function driveFields() {
  const id = textInput("storage.client_id", "", "....apps.googleusercontent.com");
  const secret = textInput("storage.client_secret", "", "", { type: "password", autocomplete: "new-password" });
  const file = el("input", { attrs: { type: "file", name: "storage.client_file", accept: ".json,application/json" } });
  const fileField = field("JSON file of the client", file);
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
    el("p", { className: "hint", text: "The app uses your own client for the login. It only gets access to the files " +
      "that it creates itself, in the folder \"JL Teacher\"." }),
    instruction(), fileField,
    field("Client id", id, "Use the same client on every device. The files of another client are not visible."),
    field("Client secret", secret),
  ];
}

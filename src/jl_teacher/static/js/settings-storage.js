// Cloud storage on the settings page. It is saved with its own buttons, because connecting starts a synchronization.

import * as api from "./api.js";
import { $, el } from "./dom.js";
import { field, select, textInput } from "./form.js";
import { driveFields } from "./settings-drive.js";
import {
  nextcloudConnection, nextcloudFields, webDavConnection, webDavFields,
} from "./settings-webdav.js";
import { applySyncState, watchSyncState } from "./sync-state.js";

const INTRODUCTION = "Keeps your sessions the same on several devices. The files are not encrypted, so the provider " +
  "of the storage can read them. API keys, settings and the learning focus are not transferred.";

const webDav = { button: "Connect", start: connect, describe: ({ user, url }) => `${user}, ${url}` };

/**
 * By type: label, the fields for a new connection, the body for the API, the button and what it does. Nextcloud is a
 * WebDAV server whose addresses are known.
 */
const TYPES = {
  folder: {
    label: "Folder on this computer",
    fields: () => [field("Folder", textInput("storage.path", "", "", { required: "" }),
      "Complete path of an existing folder, for example in the folder of OneDrive or Dropbox. Select the same folder " +
      "on every computer.")],
    read: (form) => ({ type: "folder", path: form.elements.namedItem("storage.path").value.trim() }),
    button: "Connect",
    start: connect,
    describe: ({ path }) => path,
  },
  google_drive: {
    label: "Google Drive",
    fields: driveFields,
    read: (form) => ({
      type: "google_drive",
      client_id: form.elements.namedItem("storage.client_id").value.trim(),
      client_secret: form.elements.namedItem("storage.client_secret").value.trim(),
    }),
    button: "Sign in with Google",
    start: signIn,
    describe: ({ email }) => email,
  },
  nextcloud: { label: "Nextcloud", fields: nextcloudFields, read: nextcloudConnection, ...webDav },
  webdav: { label: "WebDAV", fields: webDavFields, read: webDavConnection, ...webDav },
};

const sessions = (count) => (count === 1 ? "1 session" : `${count} sessions`);

function button(text, onClick, className = "button") {
  return el("button", { className, text, attrs: { type: "button" }, on: { click: onClick } });
}

function report(text) {
  $("storage-status").textContent = text;
}

/** Run an action with locked controls. It resolves with the new state or null. */
async function run(text, action) {
  const area = $("storage-area");
  area.inert = true;
  report(text);
  try {
    const state = await action();
    report("");
    if (state) applySyncState(state);
  } catch (error) {
    report(error.message);
  } finally {
    area.inert = false;
  }
}

function question({ here, storage, both }) {
  return `This device has ${sessions(here)}, the storage ${sessions(storage)}. ${both} of them are on both sides.\n\n` +
    `After the synchronization both sides have all ${here + storage - both}. Nothing is deleted, and the database is ` +
    "copied before.\n\nThe files in the storage are not encrypted. Connect?";
}

/** Go to the login page. It leads back to the settings. @param {Object} [client] - Default: the connected one. */
function signIn(client) {
  run("Opening the login...", async () => {
    const url = await api.startLogin(client);
    if (url === null) return api.getStorage(null);
    location.assign(url);
    return null;
  });
}

function connect(connection) {
  run("Checking the storage...", async () => {
    if (!confirm(question(await api.previewStorage(connection)))) return null;
    return api.connectStorage(connection);
  });
}

function connectForm(names) {
  const types = names.flatMap((name) => (name === "webdav" ? ["nextcloud", "webdav"] : [name]));
  const type = select("storage.type", types.map((name) => [name, TYPES[name].label]), types[0]);
  const fields = el("div", { className: "settings-provider" }, TYPES[types[0]].fields());
  const submit = el("button", { className: "button primary", text: TYPES[types[0]].button, attrs: { type: "submit" } });
  type.addEventListener("change", () => {
    fields.replaceChildren(...TYPES[type.value].fields());
    submit.textContent = TYPES[type.value].button;
    report("");
  });
  const form = el("form", { className: "settings-form", attrs: { novalidate: "" }, on: {
    submit: (event) => {
      event.preventDefault();
      const { read, start } = TYPES[type.value];
      start(read(form));
    },
  } }, [
    field("Storage", type), fields, el("div", { className: "settings-buttons" }, [submit]),
  ]);
  return form;
}

/** While the browser of the phone shows the login. */
function waitingNode() {
  const input = textInput("storage.address", "", "http://127.0.0.1:");
  return el("div", { className: "settings-form" }, [
    el("p", { text: "Continue in the browser. Then return to this app." }),
    el("details", {}, [
      el("summary", { text: "The browser shows an error" }),
      field("Address", input, "Copy the address from the browser after you agreed, and insert it here."),
      button("Use the address", () => run("Signing in...", () => api.sendLoginAddress(input.value))),
    ]),
    el("div", { className: "settings-buttons" }, [button("Cancel", () => run("", api.cancelLogin))]),
  ]);
}

/** After the login at Google, before the storage is used. */
function signedInNode(account) {
  return el("div", { className: "settings-form" }, [
    el("p", {}, ["Signed in at Google Drive as ", el("strong", { text: account }), "."]),
    el("div", { className: "settings-buttons" }, [
      button("Connect", () => connect({ type: "google_drive" }), "button primary"),
      button("Cancel", () => run("", api.cancelLogin)),
    ]),
  ]);
}

function disconnect() {
  if (!confirm("Stop the synchronization on this device? The sessions stay here and in the storage.")) return;
  run("Disconnecting...", api.disconnectStorage);
}

function deleteFiles() {
  if (!confirm("Delete all files of the app in the storage and disconnect it? The sessions on this device stay.\n\n" +
    "Other connected devices upload their sessions again, so disconnect them first.")) return;
  run("Deleting...", api.deleteStorageFiles);
}

const synchronize = (deletions) => run("", async () => {
  await api.startSync(deletions);
  return api.getStorage(null);
});

const LOCAL_TIME = { dateStyle: "medium", timeStyle: "short" };

function lastTime({ is_running: isRunning, synced_at: time }) {
  if (isRunning) return "Synchronizing...";
  if (!time) return "Not synchronized yet.";
  const local = new Date(`${time.replace(" ", "T")}Z`).toLocaleString(undefined, /** @type {any} */ (LOCAL_TIME));
  return `Last synchronization: ${local}`;
}

/** What needs the attention of the user. */
function problems({ error, waiting, damaged, newer, login }) {
  return [
    login.error,
    error,
    waiting ? `${sessions(waiting)} will follow with the next synchronization.` : null,
    damaged ? `${sessions(damaged)} could not be read.` : null,
    newer ? `${sessions(newer)} need a newer version of the app. Please update it.` : null,
  ].filter(Boolean);
}

function heldNode(held) {
  return el("div", { className: "storage-question" }, [
    el("p", { text: `${sessions(held)} were deleted since the last synchronization. Delete them on all devices?` }),
    el("div", { className: "settings-buttons" }, [
      button("Delete", () => synchronize("apply")), button("Restore", () => synchronize("undo")),
    ]),
  ]);
}

function connectedNode(state) {
  const { connection } = state;
  const { label, describe } = TYPES[connection.type];
  return el("div", { className: "settings-form" }, [
    el("p", {}, [el("strong", { text: label }), `: ${describe(connection)}`]),
    el("p", { text: lastTime(state) }),
    ...problems(state).map((text) => el("p", { className: "form-error", text })),
    state.held ? heldNode(state.held) : null,
    state.login.is_waiting ? waitingNode() : null,
    el("div", { className: "settings-buttons" }, [
      state.needs_login && connection.type === "google_drive" && !state.login.is_waiting
        ? button("Sign in again", () => signIn(), "button primary") : null,
      button("Synchronize now", () => synchronize("ask")),
      button("Disconnect", disconnect),
      button("Delete cloud data", deleteFiles),
    ]),
  ]);
}

function startNode({ types, login }) {
  if (login.account) return [signedInNode(login.account)];
  if (login.is_waiting) return [waitingNode()];
  return [login.error ? el("p", { className: "form-error", text: login.error }) : null, connectForm(types)];
}

let drawn = null;  // the last state that was drawn, so that an entered text is not removed

function draw(state) {
  const { types, connection, login } = state;
  $("storage-section").hidden = types.length === 0 && connection === null;
  if ($("storage-section").hidden) return;
  const content = JSON.stringify([types, connection, login, connection && { ...state, revision: 0, changed: [] }]);
  if (content === drawn) return;
  drawn = content;
  $("storage-area").replaceChildren(
    ...[el("p", { text: INTRODUCTION }), ...(connection ? [connectedNode(state)] : startNode(state))].filter(Boolean),
  );
}

/** Show the section on the open settings page and keep it up to date. Resolves with true after a login. */
export async function openStorage() {
  drawn = null;
  report("");
  $("storage-section").hidden = true;
  watchSyncState(draw);
  try {
    const state = await api.getStorage(null);
    applySyncState(state);
    return Boolean(state.login.account || state.login.error);
  } catch {
    return false;  // the message of the settings says why nothing is available here
  }
}

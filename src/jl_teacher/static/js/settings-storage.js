// Cloud storage on the settings page. It is saved with its own buttons, because connecting starts a synchronization.

import * as api from "./api.js";
import { askConfirm, isAsking } from "./confirm.js";
import { $, el } from "./dom.js";
import { field, select, textInput } from "./form.js";
import { driveFields } from "./settings-drive.js";
import {
  nextcloudConnection, nextcloudFields, webDavConnection, webDavFields,
} from "./settings-webdav.js";
import { applySyncState, watchSyncState } from "./sync-state.js";
import { LOCALE, parts, t } from "./texts.js";

const webDav = { button: t("storage.connect"), start: connect, describe: ({ user, url }) => `${user}, ${url}` };

/**
 * By type: label, the fields for a new connection, the body for the API, the button and what it does. Nextcloud is a
 * WebDAV server whose addresses are known.
 */
const TYPES = {
  folder: {
    label: t("folder.title"),
    fields: () => [field(t("folder.path"), textInput("storage.path", "", "", { required: "" }),
      t("folder.path_hint"))],
    read: (form) => ({ type: "folder", path: form.elements.namedItem("storage.path").value.trim() }),
    button: t("storage.connect"),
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
    button: t("drive.sign_in"),
    start: signIn,
    describe: ({ email }) => email,
  },
  nextcloud: { label: "Nextcloud", fields: nextcloudFields, read: nextcloudConnection, ...webDav },
  webdav: { label: "WebDAV", fields: webDavFields, read: webDavConnection, ...webDav },
};

const sessions = (count) => t("storage.sessions", { count });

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
  return t("storage.question", { here: sessions(here), storage: sessions(storage), both, all: here + storage - both });
}

/** Go to the login page. It leads back to the settings. @param {Object} [client] - Default: the connected one. */
function signIn(client) {
  run(t("storage.opening_login"), async () => {
    const url = await api.startLogin(client);
    if (url === null) return api.getStorage(null);
    location.assign(url);
    return null;
  });
}

function connect(connection) {
  run(t("storage.checking"), async () => {
    const text = question(await api.previewStorage(connection));
    // The user can have opened another question or page while the storage was checked
    if (isAsking() || $("storage-area").offsetParent === null) return null;
    if (!(await askConfirm(text, t("storage.connect")))) return null;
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
    field(t("storage.type_label"), type), fields, el("div", { className: "settings-buttons" }, [submit]),
  ]);
  return form;
}

/** While the browser of the phone shows the login. */
function waitingNode() {
  const input = textInput("storage.address", "", "http://127.0.0.1:");
  return el("div", { className: "settings-form" }, [
    el("p", { text: t("drive.continue") }),
    el("details", {}, [
      el("summary", { text: t("drive.browser_error") }),
      field(t("settings.address"), input, t("drive.copy_address")),
      button(t("drive.use_address"), () => run(t("drive.signing_in"), () => api.sendLoginAddress(input.value))),
    ]),
    el("div", { className: "settings-buttons" }, [button(t("action.cancel"), () => run("", api.cancelLogin))]),
  ]);
}

/** After the login at Google, before the storage is used. */
function signedInNode(account) {
  const [before, name, after] = parts("drive.account", { account });
  return el("div", { className: "settings-form" }, [
    el("p", {}, [before, el("strong", { text: name }), after]),
    el("div", { className: "settings-buttons" }, [
      button(t("storage.connect"), () => connect({ type: "google_drive" }), "button primary"),
      button(t("action.cancel"), () => run("", api.cancelLogin)),
    ]),
  ]);
}

async function disconnect() {
  if (!(await askConfirm(t("storage.disconnect_question"), t("storage.disconnect")))) return;
  run(t("storage.disconnecting"), api.disconnectStorage);
}

async function deleteFiles() {
  if (!(await askConfirm(t("storage.delete_question"), t("storage.delete")))) return;
  run(t("storage.deleting"), api.deleteStorageFiles);
}

const synchronize = (deletions) => run("", async () => {
  await api.startSync(deletions);
  return api.getStorage(null);
});

const LOCAL_TIME = { dateStyle: "medium", timeStyle: "short" };

function lastTime({ is_running: isRunning, synced_at: time }) {
  if (isRunning) return t("storage.running");
  if (!time) return t("storage.never_long");
  const local = new Date(`${time.replace(" ", "T")}Z`).toLocaleString(LOCALE, /** @type {any} */ (LOCAL_TIME));
  return t("storage.last", { time: local });
}

/** What needs the attention of the user. */
function problems({ error, waiting, damaged, newer, login }) {
  return [
    login.error,
    error,
    waiting ? t("storage.waiting", { count: waiting }) : null,
    damaged ? t("storage.damaged", { count: damaged }) : null,
    newer ? t("storage.newer", { count: newer }) : null,
  ].filter(Boolean);
}

function heldNode(held) {
  return el("div", { className: "storage-question" }, [
    el("p", { text: t("storage.held", { count: held }) }),
    el("div", { className: "settings-buttons" }, [
      button(t("action.delete"), () => synchronize("apply")), button(t("storage.restore"), () => synchronize("undo")),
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
        ? button(t("drive.sign_in_again"), () => signIn(), "button primary") : null,
      button(t("storage.now"), () => synchronize("ask")),
      button(t("storage.disconnect"), disconnect),
      button(t("storage.delete"), deleteFiles),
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
    ...[
      el("p", { text: t("storage.intro") }), ...(connection ? [connectedNode(state)] : startNode(state)),
    ].filter(Boolean),
  );
}

/**
 * Show the section on the open settings page and keep it up to date.
 * @returns {Promise<boolean>} True after a login, also after a failed one.
 */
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

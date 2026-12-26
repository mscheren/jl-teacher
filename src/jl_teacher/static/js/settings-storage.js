// Cloud storage on the settings page. It is saved with its own buttons, because connecting starts a synchronization.

import * as api from "./api.js";
import { $, el } from "./dom.js";
import { field, select, textInput } from "./form.js";
import { applySyncState, watchSyncState } from "./sync-state.js";

const INTRODUCTION = "Keeps your sessions the same on several devices. The files are not encrypted, so the provider of " +
  "the storage can read them. API keys, settings and the learning focus are not transferred.";

/** By type: label, the fields for a new connection, their values as in the API, and the text of a connection. */
const TYPES = {
  folder: {
    label: "Folder on this computer",
    fields: () => [field("Folder", textInput("storage.path", "", "", { required: "" }),
      "Complete path of an existing folder, for example in the folder of OneDrive or Dropbox. Select the same folder " +
      "on every computer.")],
    read: (form) => ({ path: form.elements.namedItem("storage.path").value.trim() }),
    describe: ({ path }) => path,
  },
};

const sessions = (count) => (count === 1 ? "1 session" : `${count} sessions`);

function button(text, onClick, attrs = {}) {
  return el("button", { className: "button", text, attrs: { type: "button", ...attrs }, on: { click: onClick } });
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

function connect(form, type) {
  run("Checking the storage...", async () => {
    const connection = { type, ...TYPES[type].read(form) };
    if (!confirm(question(await api.previewStorage(connection)))) return null;
    return api.connectStorage(connection);
  });
}

function connectForm(types) {
  const type = select("storage.type", types.map((name) => [name, TYPES[name].label]), types[0]);
  const fields = el("div", { className: "settings-provider" }, TYPES[types[0]].fields());
  type.addEventListener("change", () => fields.replaceChildren(...TYPES[type.value].fields()));
  const form = el("form", { className: "settings-form", attrs: { novalidate: "" }, on: {
    submit: (event) => { event.preventDefault(); connect(form, type.value); },
  } }, [
    field("Storage", type), fields,
    el("div", { className: "settings-buttons" }, [
      el("button", { className: "button primary", text: "Connect", attrs: { type: "submit" } }),
    ]),
  ]);
  return form;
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
function problems({ error, waiting, damaged, newer }) {
  return [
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
    el("div", { className: "settings-buttons" }, [
      button("Synchronize now", () => synchronize("ask")),
      button("Disconnect", disconnect),
      button("Delete cloud data", deleteFiles),
    ]),
  ]);
}

let drawn = null;  // the last state that was drawn, so that an entered text is not removed

function draw(state) {
  const { types, connection } = state;
  $("storage-section").hidden = types.length === 0 && connection === null;
  if ($("storage-section").hidden) return;
  const content = JSON.stringify([types, connection, connection && { ...state, revision: 0, changed: [] }]);
  if (content === drawn) return;
  drawn = content;
  $("storage-area").replaceChildren(
    el("p", { text: INTRODUCTION }), connection ? connectedNode(state) : connectForm(types),
  );
}

/** Show the section on the open settings page and keep it up to date. */
export async function openStorage() {
  drawn = null;
  report("");
  $("storage-section").hidden = true;
  watchSyncState(draw);
  try {
    applySyncState(await api.getStorage(null));
  } catch {
    // the message of the settings says why nothing is available here
  }
}

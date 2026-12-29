// State of the synchronization: a short text in the sidebar, details for the settings page, changed sessions.

import { completeLogin, getStorage } from "./api.js";
import { $ } from "./dom.js";
import { t } from "./texts.js";

const INTERVAL = 15_000;
const RUNNING_INTERVAL = 1_000;

let revision = null;  // up to which `onChange` got all changes, see SyncStatus in services/synchronizer.py
let shown = 0;  // number of states that were shown
let timer = null;
let onChange = (_changed) => {};
/** @type {(state: Object) => void} */
let onState = () => {};

function shortText({ is_running: isRunning, error, held, damaged, synced_at: syncedAt }) {
  if (isRunning) return t("storage.running");
  if (error) return t("storage.failed");
  if (held) return t("storage.needs_answer");
  if (damaged) return t("storage.skipped", { count: damaged });
  return syncedAt ? t("storage.done") : t("storage.never");
}

/**
 * Show a state from the API.
 * @param {Object} state - As from `getStorage` in api.js.
 */
export function applySyncState(state) {
  shown += 1;
  const link = $("sync-state");
  link.hidden = state.connection === null;
  link.textContent = shortText(state);
  link.classList.toggle("problem", Boolean(state.error || state.held || state.damaged));
  onState(state);
  clearTimeout(timer);
  if (revision !== null && state.revision > revision) refreshSyncState();
  else if (state.connection || state.login.is_waiting || state.login.is_answered) {
    timer = setTimeout(refreshSyncState, state.is_running || state.login.is_waiting ? RUNNING_INTERVAL : INTERVAL);
  }
}

/** Load the state now, and again later while a storage is connected. */
export async function refreshSyncState() {
  clearTimeout(timer);
  if (document.hidden) return;
  const before = shown;
  try {
    let state = await getStorage(revision);
    if (state.login.is_answered) {  // only here, because Android blocks the network of an app that is not visible
      revision ??= state.revision;
      await completeLogin();
      state = await getStorage(revision);
    }
    if (revision !== null && state.changed.length > 0) onChange(state.changed);
    revision = Math.max(revision ?? 0, state.revision);
    if (shown === before) applySyncState(state);  // otherwise an action has a newer state
  } catch {
    timer = setTimeout(refreshSyncState, INTERVAL);  // the app was closed, or this is another device
  }
}

/**
 * Call `handler` with every state, for the open settings page. Null removes it.
 * @param {((state: Object) => void)|null} handler - Takes the state.
 */
export function watchSyncState(handler) {
  onState = handler ?? (() => {});
}

/**
 * Start to observe the synchronization.
 * @param {(changed: number[]) => void} onSessionsChanged - Called with the ids of sessions that it changed or deleted.
 */
export function initSyncState(onSessionsChanged) {
  onChange = onSessionsChanged;
  document.addEventListener("visibilitychange", refreshSyncState);
  refreshSyncState();
}

// Settings page. Empty fields use the value from .env or the default.

import * as api from "./api.js";
import { askConfirm } from "./confirm.js";
import { $, all, el } from "./dom.js";
import { field, select, showFieldErrors } from "./form.js";
import { parseRoute, routeTo } from "./router.js";
import { cancelAll, isAnyRunning } from "./running.js";
import { focusFields, readFocus } from "./settings-focus.js";
import { learnerFields, readLearner } from "./settings-learner.js";
import { FUNCTION_NAMES, providerFields, readProvider } from "./settings-llm.js";
import { readSpeech, speechFields } from "./settings-speech.js";
import { openStorage } from "./settings-storage.js";
import { connectionTest } from "./settings-test.js";
import { drawSetupHint } from "./setup-hint.js";
import { loadChoice, saveChoice } from "./storage.js";
import { refreshSyncState } from "./sync-state.js";
import { t } from "./texts.js";
import { setVoiceInput } from "./voice-setting.js";

const LEVELS = [
  ["N5", t("level.n5")],
  ["N4", t("level.n4")],
  ["N3", t("level.n3")],
  ["N2", t("level.n2")],
  ["N1", t("level.n1")],
];
const REPORT_KEY = "jl-teacher-settings-report";  // the message for the page after it was loaded again

let savedValues = null;  // the content of the form without a change, null if there is no form

const formValues = () => JSON.stringify(Array.from(
  /** @type {NodeListOf<HTMLInputElement>} */ (all("input, select, textarea", $("settings-area"))),
  ({ type, value, checked }) => (type === "checkbox" ? checked : value),
));

/** Whether the form has changes that are neither saved nor being saved. */
function isChanged() {
  const form = $("settings-area").querySelector("form");
  return savedValues !== null && !form.inert && formValues() !== savedValues;
}

/** Show a message below the form. @param {string} text */
function report(text) {
  const status = $("settings-status");
  status.textContent = text;
  status.scrollIntoView({ block: "nearest" });
}

const isFilled = (selector) => Array.from(all(selector)).some(
  (node) => /** @type {HTMLInputElement} */ (node).value.trim() !== "",
);

/** Whether a text outside of this form was entered that a new page would not have. */
const hasInput = () => isFilled("#storage-area input, .capture-bar textarea");

/** Whether the page shows the texts for a language and a level. */
const isShown = (language, level) =>
  language === document.documentElement.lang && level === document.body.dataset.level;

/** Whether to use a language and a level. The page has to be loaded again for other ones, which can lose work. */
async function canUse(language, level) {
  const isSafe = isShown(language, level) || !(isAnyRunning() || hasInput());
  return isSafe || askConfirm(t("settings.reload_question"), t("action.continue"));
}

/** Load the page again and show a message there. */
async function reload(message) {
  saveChoice(REPORT_KEY, JSON.stringify(message));
  await cancelAll();
  savedValues = null;
  location.reload();
}

/** @typedef {[import("./texts.js").TextKey, Object<string, string>?]} Message - Arguments of `t`. */

/**
 * Send a change and draw the new state. The form stays as it is if that fails.
 * @param {HTMLElement} root - Locked while the request runs.
 * @param {() => Promise<Object>} send - Resolves with the new state.
 * @param {(state: Object) => Message} done - Returns the message for the new state.
 */
async function change(root, send, done) {
  root.inert = true;
  report(t("settings.saving"));
  try {
    const state = await send();
    // Without a level the new page asks for one
    if (!isShown(state.language.used, state.level.used) || !(state.level.is_chosen || state.problem)) {
      await reload(done(state));
      return;
    }
    draw(state);
    $("settings-area").querySelector("[type=submit]")?.focus();
    report(t(...done(state)));
  } catch (error) {
    root.inert = false;
    report(error.message);
    if (error.cause) showFieldErrors(root, error.cause);
  }
}

async function reset(form, language) {
  if (!(await askConfirm(t("settings.reset_question"), t("settings.reset")))) return;
  if (!(await canUse(language, null))) return;
  change(form, api.resetSettings, () => {
    refreshSyncState();
    return ["settings.reset_done"];
  });
}

function problemNode(problem) {
  const root = el("div", { className: "card" }, [
    el("p", { className: "form-error", text: t("settings.problem", { problem }) }),
    el("p", { text: t("settings.repair") }),
    el("button", {
      className: "button", text: t("settings.discard"), attrs: { type: "button" },
      on: { click: () => change(root, api.discardSettings, () => ["settings.discarded"]) },
    }),
  ]);
  return root;
}

const isPageOpen = () => parseRoute(location.hash).page === "settings";

function introduction() {
  const link = el("a", { text: t("setup.guide"), attrs: { href: routeTo("setup") } });
  return el("p", {}, [t("settings.intro"), " ", link]);
}

/**
 * The result of saving. The app shortens an address that ends with the path of a function.
 * @returns {Message}
 */
function savedText(entered, { provider, providers }) {
  const used = providers[provider].llm.base_url;
  const isChanged = entered && used && entered.replace(/\/*$/, "/") !== used;
  return isChanged ? ["settings.saved_address", { address: used }] : ["settings.saved"];
}

/** Show the settings. @param {Object} state - See SettingsState in services/settings_state.py. */
function draw(state) {
  setVoiceInput(state.speech.is_on);
  drawSetupHint(state);
  if (!isPageOpen()) return;  // left while the request was running
  if (state.problem) {
    savedValues = null;
    $("settings-area").replaceChildren(problemNode(state.problem));
    return;
  }
  const { language, level, providers, speech } = state;
  let form = null;
  const sections = /** @type {NodeListOf<HTMLDetailsElement>} */ (all("details", $("settings-area")));
  const [isOpen = false, isFocusOpen = false] = Array.from(sections, (section) => section.open);
  const selection = select("provider", Object.entries(providers).map(([id, { label }]) => [id, label]), state.provider);
  const languages = select("language", Object.entries(language.names), language.used);
  const levels = select("level", LEVELS, level.used);
  const read = () => {
    const provider = providers[selection.value];
    return {
      language: languages.value === language.default ? null : languages.value,
      level: levels.value,
      provider: selection.value,
      ...readProvider(form, provider),
      ...readSpeech(form, speech, provider.speech),
      ...readLearner(form),
      ...readFocus(form, state),
    };
  };
  const fields = () => {
    const llm = providerFields(providers[selection.value], read, isOpen);
    const choice = form?.elements.namedItem("speech.service")?.value ?? speech.service ?? "";
    const address = /** @type {HTMLInputElement} */ (llm.querySelector("[name='llm.base_url']"));
    return [llm, speechFields(speech, providers[selection.value].speech, choice, address)];
  };
  const isReady = Object.values(providers).some(({ key_source: source, llm }) => source || llm.base_url);
  const provider = el("div", { className: "settings-provider" }, fields());
  selection.addEventListener("change", () => {
    provider.replaceChildren(...fields());
    report("");
  });
  form = el("form", { className: "card settings-form", attrs: { novalidate: "" }, on: {
    submit: async (event) => {
      event.preventDefault();
      const update = read();
      if (!(await canUse(languages.value, levels.value))) return;
      change(form, () => api.saveSettings(update), (saved) => savedText(update.llm.base_url, saved));
    },
  } }, [
    isReady ? null : introduction(),
    field(t("settings.language"), languages),
    field(t("settings.level"), levels, t("settings.level_hint")),
    field(t("settings.provider"), selection),
    provider,
    connectionTest(read, { ...FUNCTION_NAMES, speech: t("recording.title") }),
    learnerFields(state.learner),
    focusFields(state, isFocusOpen),
    el("div", { className: "settings-buttons" }, [
      el("button", { className: "button primary", text: t("action.save"), attrs: { type: "submit" } }),
      el("button", {
        className: "button", text: t("settings.reset"), attrs: { type: "button" },
        on: { click: () => reset(form, language.default) },
      }),
    ]),
  ]);
  $("settings-area").replaceChildren(form);
  savedValues = formValues();
}

window.addEventListener("beforeunload", (event) => { if (isChanged()) event.preventDefault(); });

export const settingsPage = {
  title: t("settings.title"),
  canLeave: async () => !(isChanged() || isFilled("#storage-area:not([inert]) input")) ||
    askConfirm(t("settings.leave_question"), t("action.discard"), t("action.continue_editing")),
  leave() {
    savedValues = null;
    $("settings-area").replaceChildren();  // its fields have the same ids as the ones of the setup
  },
  async open() {
    $("settings-status").textContent = "";
    $("settings-area").replaceChildren();
    const hasLogin = openStorage();
    try {
      const state = await api.getSettings();
      draw(state);
      if (!isPageOpen()) return;
      if (document.getElementById("profile-dialog")) return;  // it covers the message, which is shown after it
      const message = loadChoice(REPORT_KEY);
      saveChoice(REPORT_KEY, null);
      if (message) report(t(.../** @type {Message} */ (JSON.parse(message))));
    } catch (error) {
      report(error.message);
    }
    if (await hasLogin) $("storage-section").scrollIntoView();
  },
};

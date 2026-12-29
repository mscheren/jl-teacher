// Answer Assistant: a window in which the learner describes the next answer and gets sentences to choose from.

import { checkLength } from "./composer.js";
import { isTouch } from "./device.js";
import { el, loadingNode } from "./dom.js";
import { limits } from "./limits.js";
import { createRequests } from "./running.js";
import { closeSheet, openSheet } from "./sheet.js";
import { drawTextForm } from "./text-form.js";
import { languageOf, t } from "./texts.js";

/** @typedef {"describe"|"ideas"|"not_understood"} HelpKind */

/**
 * What the learner did in the window.
 * @typedef {Object} State
 * @property {*} turn - The turn that it belongs to, see `getTurn`.
 * @property {string|null} description - Null as long as the learner has not written one.
 * @property {Object[]} suggestions - The last ones.
 * @property {Object|null} asked - The last help as it is stored with the message, see AskedHelp in repository/messages.py.
 * @property {Object|null} adopted - The last help of which the learner chose a sentence.
 */

let openings = 0;  // each one has its own key in createRequests(), so that a late answer is ignored

const button = (text, onClick) => el("button", {
  className: "button", text, attrs: { type: "button" }, on: { click: onClick },
});

/**
 * Create the assistant.
 * @param {Object} options - The connection to the conversation.
 * @param {() => *} options.getTurn - Identifies the turn of the learner. In another one, the window starts empty.
 * @param {() => string} options.getDraft - The text in the answer field, the first description.
 * @param {() => string|null} options.getLastLine - What the partner said last, null before that.
 * @param {(kind: HelpKind, text: string, options: Object) => Promise<Object[]>} options.suggest - Requests suggestions.
 * @param {(sentence: string) => void} options.onChoose - Takes the sentence that the learner chose.
 * @returns {Object} The button that opens the window, and functions to control it.
 */
export function createAssistant({ getTurn, getDraft, getLastLine, suggest, onChoose }) {
  const emptyState = () => ({ turn: getTurn(), description: null, suggestions: [], asked: null, adopted: null });
  /** @type {State|null} */
  let state = null;
  let current = null;  // the open window: {key, form, input, start, controls, status, results}
  const requests = createRequests({ currentId: () => current?.key ?? null }, drawResults);
  const openButton = button(t("suggestion.title"), open);

  function choose(index) {
    state.adopted = { ...state.asked, chosen: index };
    closeSheet();
    onChoose(state.suggestions[index].sentence);
  }

  function suggestionNode({ sentence, note }, index) {
    return el("li", {}, [el("button", {
      className: "suggestion", attrs: { type: "button" }, on: { click: () => choose(index) },
    }, [
      el("span", { className: "suggestion-sentence", text: sentence, attrs: { lang: "ja" } }),
      note ? el("span", { className: "hint", text: note, attrs: { lang: languageOf(note) } }) : null,
    ])]);
  }

  function drawResults() {
    const { key, results, status, controls } = current;
    const { suggestions } = state;
    const isRunning = requests.running(key) !== undefined;
    const message = requests.takeFailure(key)?.message;
    for (const node of controls) node.disabled = isRunning;
    if (isRunning) {
      status.textContent = t("suggestion.loading");
      results.replaceChildren(loadingNode(t("suggestion.loading"), requests.cancel));
      return;
    }
    status.textContent = suggestions.length ? t("suggestion.count", { count: suggestions.length }) : "";
    results.replaceChildren(
      ...(message ? [el("p", { className: "form-error", text: message, attrs: { role: "alert" } })] : []),
      ...(suggestions.length ? [
        el("h3", { text: t("suggestion.choose"), attrs: { tabindex: "-1" } }),
        el("ul", { className: "suggestions" }, suggestions.map(suggestionNode)),
      ] : []),
    );
  }

  /** @param {HelpKind} kind @param {string} text */
  async function request(kind, text) {
    const { key, form, input } = current;
    if (requests.running(key) !== undefined) return;
    if (kind === "describe" && (!text.trim() || !checkLength(text, limits.turn, "composer.long_text"))) return;
    form.cancel();
    const suggestions = await requests.run(key, kind, (options) => suggest(kind, text, options));
    if (current?.key !== key) return;
    if (suggestions === null) {
      if (!isTouch()) input().focus();  // the button that had the focus is gone or was disabled
      return;
    }
    state.suggestions = suggestions;
    state.asked = {
      kind, wish: kind === "describe" ? text.trim() : "", suggestions: suggestions.map(({ sentence }) => sentence),
      chosen: null,
    };
    drawResults();
    // Read by screen readers, and closes the on-screen keyboard. Not while the next description is being written.
    if (input().value === text) current.results.querySelector("h3").focus();
  }

  /** The window was closed or shows other content. */
  function onClose() {
    const { form, input, start } = current;
    if (input().value !== start) state.description = input().value;
    form.cancel();
    requests.cancel();
    current = null;
  }

  function open() {
    openings += 1;
    if (state?.turn !== getTurn()) state = emptyState();
    const start = state.description ?? getDraft();
    const line = getLastLine();
    const area = el("div");
    const input = () => area.querySelector("textarea");
    const quick = [button(t("suggestion.ideas"), () => request("ideas", input().value))];
    if (line) quick.push(button(t("suggestion.ask_back"), () => request("not_understood", input().value)));
    const results = el("div", { className: "suggestion-results" });
    const status = el("p", { className: "visually-hidden", attrs: { role: "status" } });
    openSheet(t("suggestion.title"), [el("div", { className: "answer-assistant" }, [
      el("h2", { text: t("suggestion.title") }),
      line ? el("p", { className: "partner-line", text: line, attrs: { lang: "ja" } }) : null,
      area, el("div", { className: "suggestion-quick" }, quick), status, results,
    ])], onClose);
    const form = drawTextForm(area, {
      label: t("suggestion.input"), placeholder: t(line ? "suggestion.example" : "suggestion.example_start"),
      button: t("suggestion.suggest"), rows: 3, lang: document.documentElement.lang,
      text: start, onSubmit: (text) => request("describe", text),
    });
    const controls = [...quick, area.querySelector("[type=submit]")];
    current = { key: `answer-assistant-${openings}`, form, input, start, controls, status, results };
    drawResults();
  }

  return {
    button: openButton,
    /** Close the window. Returns false if it was not open. */
    close: () => current !== null && closeSheet(),
    /** The help to store with the message of this turn: the one that was used, otherwise the last one, or null. */
    asked: () => (state?.turn === getTurn() ? state.adopted ?? state.asked : null),
    /** Description and suggestions, for `setState`. */
    state: () => state,
    /** @param {State|null} value - Null forgets description and suggestions. */
    setState: (value) => { state = value; },
  };
}

// Conversation Partner: the conversation as a chat with spoken messages. Input: conversation-input.js, voices.js.

import { createAssistant } from "./answer-assistant.js";
import * as api from "./api.js";
import { followMessages } from "./chat.js";
import { checkLength } from "./composer.js";
import { askConfirm } from "./confirm.js";
import {
  clearInput, fillInput, hasInput, hideInput, initInput, inputText, isListening, placeInput, resetInput, returnText,
} from "./conversation-input.js";
import { summaryNode } from "./conversation-summary.js";
import { copyButton } from "./copy.js";
import { $, all, el, loadingNode, showError } from "./dom.js";
import { draftKey, saveDraft, saveSent } from "./drafts.js";
import { helpNode } from "./help.js";
import { limits } from "./limits.js";
import { initPlaybackChoice, isPlayed } from "./playback-choice.js";
import { markAudio, playAudio, playButton, stopAudio } from "./player.js";
import { icon } from "./icons.js";
import { createRequests } from "./running.js";
import { LOCALE, t } from "./texts.js";
import { hasVoiceInput } from "./voice-setting.js";
import { initVoices, voiceFor } from "./voices.js";

const PLACE = "conversation";  // of the drafts

let app = null;  // see main.js
let assistant = null;  // see answer-assistant.js
const sent = new Map();  // messages that were not answered yet, by session: state of the assistant, spoken or not
let turns = null;  // requests with the text of the learner as input, null for the summary

const audioKey = (message) => `message-${message.id}`;
const speechUrl = (sessionId, message) =>
  `/api/sessions/${sessionId}/messages/${message.id}/speech?voice=${encodeURIComponent(voiceFor(message.role))}`;

/** The button that says that the speech recognition misunderstood the message, or takes it back. */
function misheardButton({ id, is_misheard: isMisheard }) {
  const label = t("conversation.mark_misheard");
  const button = el("button", {
    className: "icon-button misheard-button",
    attrs: { type: "button", title: label, "aria-label": label, "aria-pressed": String(isMisheard) },
    on: { click: () => mark(".misheard-button", api.setMisheard(app.currentId(), id, !isMisheard)) },
  }, [icon("misheard")]);
  button.disabled = turns.running(app.currentId()) !== undefined;
  return button;
}

function messageNode(sessionId, message) {
  const { role, content, is_misheard: isMisheard } = message;
  const className = `message spoken ${role}${isMisheard ? " misheard" : ""}`;
  return el("div", { className, attrs: { "data-audio": audioKey(message) } }, [
    el("span", { className: "message-text", text: content, attrs: { lang: "ja" } }, [
      isMisheard ? el("span", { className: "hint", text: t("conversation.misheard"), attrs: { lang: LOCALE } }) : null,
    ]),
    playButton(audioKey(message), t("voice.play"), () => speechUrl(sessionId, message)),
    copyButton(() => content),
    role === "user" && (isMisheard || hasVoiceInput()) ? misheardButton(message) : null,
  ]);
}

/** Take over a suggested answer. Not while speech is recognized, because its text would be added. */
function chooseReply(text) {
  if (!isListening()) fillInput(text);
}

/** How to say a message of the learner in Japanese. */
function wordingNode(text) {
  const node = helpNode(t("help.how_to_say"), text, true);
  node?.append(copyButton(() => text));
  return node;
}

/** What helps the learner with a message. Suggested answers are only shown for the last one. */
function helpNodes({ help }, level, isLast) {
  if (!help) return [];
  const isOpen = level.is_help_open;
  const onChoose = level.has_whole_replies ? chooseReply : null;
  const nodes = [
    helpNode(t("help.translation"), help.translation, isOpen),
    helpNode(t("help.paraphrase"), help.paraphrase, isOpen),
    wordingNode(help.how_to_say),
    isLast ? helpNode(t("help.replies"), help.replies, isOpen, onChoose) : null,
  ].filter(Boolean);
  return nodes.length > 0 ? [el("div", { className: "message-help" }, nodes)] : [];
}

function waitingNodes(text) {
  return [
    el("div", { className: "message user", text, attrs: { lang: "ja" } }),
    el("div", {
      className: "message assistant typing", attrs: { role: "status", "aria-label": t("conversation.waiting_label") },
    }, [el("span"), el("span"), el("span")]),
  ];
}

/**
 * Show a mark of the user. The page stays where it is, with the focus on the same button.
 * @param {string} selector - Of all buttons of this kind.
 * @param {Promise<Object>} answer - The changed session.
 */
async function mark(selector, answer) {
  const main = document.querySelector(".main");
  const number = [...all(selector, main)].indexOf(/** @type {HTMLElement} */ (document.activeElement));
  try {
    const data = await answer;
    const places = [main, $("conversation-messages")].map((element) => ({ element, top: element.scrollTop }));
    if (!app.update(data)) return;
    for (const { element, top } of places) element.scrollTop = top;
    all(selector, main)[number]?.focus({ preventScroll: true });
  } catch (error) {
    showError(error);
  }
}

/** Mark a correction in the summary as wrong or take it back. */
const reject = (index, isRejected) => mark(".reject-button", api.rejectPhrase(app.currentId(), index, isRejected));

function endButton(text, onClick) {
  return el("button", { className: "button", text, attrs: { type: "button" }, on: { click: onClick } });
}

/** The row below the input. The assistant is only for the learner's turn. */
function actionsNode(others = []) {
  drawAssistantButton();
  return el("div", { className: "conversation-actions" }, [assistant.button, ...others]);
}

function drawAssistantButton() {
  assistant.button.disabled = isListening() || turns.running(app.currentId()) !== undefined;
}

/** What follows the messages: the summary, or a way to get one. `text` is the input of the running request. */
function endNodes({ level, situation, summary }, text) {
  if (summary) return [summaryNode(summary, level, reject), endButton(t("conversation.resume"), resume)];
  if (text === null) {
    const loading = loadingNode(t("conversation.summarizing"), turns.cancel);
    loading.setAttribute("role", "status");
    return [loading];
  }
  return [actionsNode(situation && text === undefined ? [endButton(t("conversation.wrap_up"), wrapUp)] : [])];
}

function draw(data) {
  const { session, level, situation, summary, messages } = data;
  const text = turns.running(session.id);
  const failure = turns.takeFailure(session.id);
  $("conversation-role").replaceChildren(...(situation ? [
    `${t("conversation.partner")} `, el("span", { text: situation.partner_role, attrs: { lang: "ja" } }),
  ] : []));
  const last = summary || text !== undefined ? null : messages.at(-1);
  $("conversation-messages").replaceChildren(
    ...messages.flatMap((message) => [
      messageNode(session.id, message), ...helpNodes(message, level, message === last),
    ]),
    ...(text ? waitingNodes(text) : []),
  );
  markAudio();
  $("conversation-end").replaceChildren(...endNodes(data, text));
  if (summary && assistant.close()) showError(t("conversation.closed"));  // in another window
  if (summary || text === null) hideInput();
  else placeInput($("conversation"), text !== undefined, draftKey(PLACE, session.id));
  if (failure) {
    if (failure.input) {
      saveSent(draftKey(PLACE, session.id), "");
      const { help, isSpoken } = sent.get(session.id);
      returnText(failure.input, isSpoken);
      assistant.setState(help);  // was dropped if another session was open meanwhile
    }
    if (failure.message) showError(failure);
  }
  followMessages($("conversation-messages"));
  if (summary) $("conversation-end").scrollIntoView();
}

/**
 * Pass on the answer of a request. If the conversation was changed in another window, its present state is shown.
 * @param {number} sessionId
 * @param {Promise<Object>} answer
 */
async function orReload(sessionId, answer) {
  try {
    return await answer;
  } catch (error) {
    if (error.status === 409) setTimeout(() => reload(sessionId));  // after the failure was drawn
    throw error;
  }
}

async function reload(sessionId) {
  try {
    app.update(await api.getSession(sessionId));
  } catch (error) {
    showError(error);
  }
}

/** Close the open conversation with a summary. */
async function wrapUp() {
  const sessionId = app.currentId();
  if (turns.running(sessionId) !== undefined) return;
  if (hasInput()) {
    showError(t("conversation.unsent"));
    return;
  }
  stopAudio();
  const data = await turns.run(sessionId, null, (options) => orReload(sessionId, api.wrapUp(sessionId, options)));
  if (data !== null && app.update(data)) $("conversation-end").querySelector("h2").focus();
}

/** Delete the summary and continue the open conversation, if the user confirms it. */
async function resume() {
  const sessionId = app.currentId();
  if (!(await askConfirm(t("conversation.resume_question"), t("conversation.resume")))) return;
  try {
    app.update(await api.resumeConversation(sessionId));
  } catch (error) {
    showError(error);
  }
}

/** Say something in the open conversation (or in a new one if none is open) and play the answer if it is wanted. */
async function say(text, isSpoken) {
  if (!text.trim() || turns.running(app.currentId()) !== undefined) return;
  if (!checkLength(text, limits.turn, "composer.long_message")) return;
  const [help, asked] = [assistant.state(), assistant.asked()];
  const draft = draftKey(PLACE, app.currentId());
  const sessionId = await app.openForInput();
  if (sessionId === null) return;
  saveDraft(draft, "");
  saveSent(draftKey(PLACE, sessionId), text.trim());
  sent.set(sessionId, { help, isSpoken });
  stopAudio();
  clearInput();
  const data = await turns.run(sessionId, text.trim(), (options) => (
    orReload(sessionId, api.sendTurn(sessionId, text, asked, options))
  ));
  if (data === null) return;
  saveSent(draftKey(PLACE, sessionId), "");
  if (!app.update(data) || !isPlayed(isSpoken)) return;
  const answer = data.messages.at(-1);
  playAudio(audioKey(answer), speechUrl(sessionId, answer));
}

export const conversationView = {
  init(shared) {
    app = shared;
    turns = createRequests(app, () => draw(app.current()));
    assistant = createAssistant({
      getTurn: () => app.current()?.messages.at(-1)?.id ?? null,
      getDraft: inputText, getRecordingKey: () => draftKey("voice-assistant", app.currentId()),
      getLastLine: () => app.current()?.partner_line ?? null, onChoose: fillInput,
      suggest: (kind, text, options) => {
        const sessionId = app.currentId();
        const answer = api.suggestAnswers(sessionId, kind, text, options);
        return sessionId === null ? answer : orReload(sessionId, answer);
      },
    });
    initInput(say, turns.cancel, drawAssistantButton);
    initVoices();
    initPlaybackChoice();
  },
  start() {
    placeInput($("conversation-start"), false, draftKey(PLACE));
    $("conversation-start-end").replaceChildren(actionsNode());
  },
  draw,
  leave() {
    stopAudio();
    assistant.close();
    assistant.setState(null);
    resetInput();
  },
};

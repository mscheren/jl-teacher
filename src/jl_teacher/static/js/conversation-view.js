// Conversation Partner: the conversation as a chat with spoken messages. Input: conversation-input.js, voices.js.

import * as api from "./api.js";
import { followMessages } from "./chat.js";
import { checkLength } from "./composer.js";
import { clearInput, initInput, placeInput, resetInput, returnText } from "./conversation-input.js";
import { $, el, showError } from "./dom.js";
import { limits } from "./limits.js";
import { markAudio, playAudio, playButton, stopAudio } from "./player.js";
import { createRequests } from "./running.js";
import { t } from "./texts.js";
import { initVoices, voiceFor } from "./voices.js";

let app = null;  // see main.js
let turns = null;  // requests with the text of the learner as input

const audioKey = (message) => `message-${message.id}`;
const speechUrl = (sessionId, message) =>
  `/api/sessions/${sessionId}/messages/${message.id}/speech?voice=${encodeURIComponent(voiceFor(message.role))}`;

function messageNode(sessionId, message) {
  return el("div", { className: `message spoken ${message.role}`, attrs: { "data-audio": audioKey(message) } }, [
    el("span", { className: "message-text", text: message.content, attrs: { lang: "ja" } }),
    playButton(audioKey(message), t("voice.play"), () => speechUrl(sessionId, message)),
  ]);
}

function waitingNodes(text) {
  return [
    el("div", { className: "message user", text, attrs: { lang: "ja" } }),
    el("div", {
      className: "message assistant typing", attrs: { role: "status", "aria-label": t("conversation.waiting_label") },
    }, [el("span"), el("span"), el("span")]),
  ];
}

function draw({ session, situation, messages }) {
  const text = turns.running(session.id);
  const failure = turns.takeFailure(session.id);
  $("conversation-role").textContent = situation ? `相手：${situation.partner_role}` : "";
  $("conversation-messages").replaceChildren(
    ...messages.map((message) => messageNode(session.id, message)), ...(text === undefined ? [] : waitingNodes(text)),
  );
  markAudio();
  placeInput($("conversation"), text !== undefined);
  if (failure) {
    returnText(failure.input);
    if (failure.message) showError(failure.message);
  }
  followMessages($("conversation-messages"));
}

/** Say something in the open conversation (or in a new one if none is open) and play the answer. */
async function say(text) {
  if (!text.trim() || turns.running(app.currentId())) return;
  if (!checkLength(text, limits.turn, "composer.long_message")) return;
  const sessionId = await app.openForInput();
  if (sessionId === null) return;
  stopAudio();
  clearInput();
  const data = await turns.run(sessionId, text.trim(), (options) => api.sendTurn(sessionId, text, options));
  if (data === null || !app.update(data)) return;
  const answer = data.messages.at(-1);
  playAudio(audioKey(answer), speechUrl(sessionId, answer));
}

export const conversationView = {
  init(shared) {
    app = shared;
    turns = createRequests(app, () => draw(app.current()));
    initInput(say, turns.cancel);
    initVoices();
  },
  start() {
    placeInput($("conversation-start"), false);
  },
  draw,
  leave() {
    stopAudio();
    resetInput();
  },
};

// Conversation Partner: the conversation as a chat with spoken messages. Input: conversation-input.js, voices.js.

import * as api from "./api.js";
import { followMessages } from "./chat.js";
import { clearInput, focusInput, initInput, placeInput, resetInput, returnText } from "./conversation-input.js";
import { el, showError } from "./dom.js";
import { markAudio, playAudio, playButton, stopAudio } from "./player.js";
import { initVoices, voiceFor } from "./voices.js";

const $ = (id) => document.getElementById(id);
const waiting = new Map();  // session id -> text that the partner is answering
const rejected = new Map();  // session id -> text that could not be answered, returns to the input
let app = null;  // see main.js
let opening = false;  // a new session is being created

const audioKey = (message) => `message-${message.id}`;
const speechUrl = (sessionId, message) =>
  `/api/sessions/${sessionId}/messages/${message.id}/speech?voice=${encodeURIComponent(voiceFor(message.role))}`;

function messageNode(sessionId, message) {
  return el("div", { className: `message spoken ${message.role}`, attrs: { "data-audio": audioKey(message) } }, [
    el("span", { className: "message-text", text: message.content, attrs: { lang: "ja" } }),
    playButton(audioKey(message), "Play", () => speechUrl(sessionId, message)),
  ]);
}

function waitingNodes(text) {
  return [
    el("div", { className: "message user", text, attrs: { lang: "ja" } }),
    el("div", {
      className: "message assistant typing", attrs: { role: "status", "aria-label": "Waiting for the answer" },
    }, [el("span"), el("span"), el("span")]),
  ];
}

function draw({ session, situation, messages }) {
  const text = waiting.get(session.id);
  $("conversation-role").textContent = situation ? `相手：${situation.partner_role}` : "";
  $("conversation-messages").replaceChildren(
    ...messages.map((message) => messageNode(session.id, message)), ...(text === undefined ? [] : waitingNodes(text)),
  );
  markAudio();
  placeInput($("conversation"), text !== undefined);
  if (rejected.has(session.id)) {
    returnText(rejected.get(session.id));
    rejected.delete(session.id);
  }
  followMessages($("conversation-messages"));
}

/** Say something in the open conversation (or in a new one if none is open) and play the answer. */
async function say(text) {
  if (!text.trim() || opening || waiting.has(app.currentId())) return;
  opening = true;
  try {
    if (app.current() === null && !(await app.openNew())) return;
  } catch (error) {
    showError(error.message);
    return;
  } finally {
    opening = false;
  }
  const sessionId = app.currentId();
  const isOpen = () => app.currentId() === sessionId;
  stopAudio();
  clearInput();
  waiting.set(sessionId, text.trim());
  draw(app.current());
  focusInput();
  try {
    const data = await api.sendTurn(sessionId, text);
    waiting.delete(sessionId);
    app.updateSession(data.session);
    if (!isOpen()) return;
    app.show(data);
    const answer = data.messages.at(-1);
    playAudio(audioKey(answer), speechUrl(sessionId, answer));
  } catch (error) {
    waiting.delete(sessionId);
    rejected.set(sessionId, text);
    showError(error.message);
    if (isOpen()) draw(app.current());
  }
}

export const conversationView = {
  init(shared) {
    app = shared;
    initInput(say);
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

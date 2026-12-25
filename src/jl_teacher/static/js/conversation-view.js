// Conversation Partner: choice of the voice, the conversation as a chat with spoken messages, and the input.

import * as api from "./api.js";
import { followMessages } from "./chat.js";
import { inputHint, submitOnEnter } from "./composer.js";
import { isTouch } from "./device.js";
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

function focusInput() {
  if (!isTouch()) $("conversation-text").focus();
}

/** Show the input on the start page or in the conversation. */
function placeInput(container) {
  const form = $("conversation-form");
  $("conversation-send").disabled = waiting.has(app.currentId());
  if (form.parentElement === container) return;
  container.append(form);
  focusInput();
}

function draw({ session, situation, messages }) {
  const text = waiting.get(session.id);
  $("conversation-role").textContent = situation ? `相手：${situation.partner_role}` : "";
  $("conversation-messages").replaceChildren(
    ...messages.map((message) => messageNode(session.id, message)), ...(text === undefined ? [] : waitingNodes(text)),
  );
  markAudio();
  placeInput($("conversation"));
  if (rejected.has(session.id)) {
    const input = $("conversation-text");
    input.value = [rejected.get(session.id), input.value].filter(Boolean).join("\n");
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
  $("conversation-text").value = "";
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
    const input = $("conversation-text");
    const submit = () => say(input.value);
    input.placeholder = inputHint("Say something in Japanese");
    submitOnEnter(input, submit);
    $("conversation-form").addEventListener("submit", (event) => { event.preventDefault(); submit(); });
    initVoices();
  },
  start() {
    placeInput($("conversation-start"));
  },
  draw,
  leave() {
    stopAudio();
    $("conversation-text").value = "";
  },
};

// Chat about the content of a session: message list, composer, streamed answers.
// Image attachments are available if the function shows the attach button (data-features in the template).

import { getSession, repeatMessage, sendMessage } from "./api.js";
import { checkLength, inputHint, submitOnEnter } from "./composer.js";
import { copyButton } from "./copy.js";
import { isNarrow, isTouch } from "./device.js";
import { $, el, errorContent, showError } from "./dom.js";
import { draftKey, loadDraft, saveDraft, saveSent } from "./drafts.js";
import { INTERRUPTED } from "./http.js";
import { icon } from "./icons.js";
import { chooseImages } from "./image-source.js";
import { limits } from "./limits.js";
import { createRequests } from "./running.js";
import { languageOf, t } from "./texts.js";
import { pastedImages, setupDropTarget } from "./upload.js";


const nodes = new WeakMap();  // stored message -> its element, kept so that images are not loaded again
let app = null;  // see main.js
let requests = null;  // see ask() for their input
let attachments = [];  // [{file, url}]
let draft = null;  // key of the text in the composer, see drafts.js

function messageNode(message) {
  const images = message.images?.length
    ? el("div", { className: "message-images" },
      message.images.map((src) => el("img", { attrs: { src, alt: t("chat.image") } })))
    : null;
  return el("div", { className: `message ${message.role}`, attrs: { lang: languageOf(message.content) } }, [
    images, message.content || null,
    message.role === "assistant" && message.id ? copyButton(() => message.content) : null,  // not while it arrives
  ]);
}

/**
 * Keep the end of a message list in view. In the phone layout the whole page scrolls instead of the list.
 * @param {HTMLElement} list - The element with the messages.
 */
export function followMessages(list) {
  const scroller = isNarrow() ? document.querySelector(".main") : list;
  scroller.scrollTop = scroller.scrollHeight;
}

function storedNode(message) {
  if (!nodes.has(message)) nodes.set(message, messageNode(message));
  return nodes.get(message);
}

/** Add a message to the history, unless it was already loaded with it. */
function addMessage(messages, message) {
  if (!messages.some(({ id }) => id === message.id)) messages.push(message);
}

/** The elements of a running question that are not part of the history yet. Creates the element of the answer. */
function pendingNodes(question, messages) {
  const { stored, content, images } = question;
  if (stored && messages.at(-1).id > stored.id) return [];  // the answer is stored too, the session is being named
  question.node = messageNode({ role: "assistant", content: question.answer });
  if (stored) return [question.node];
  return [messageNode({ role: "user", content, images: images.map(({ url }) => url) }), question.node];
}

function repeatButton(message) {
  return el("button", {
    className: "button repeat-button", text: t("action.try_again"), attrs: { type: "button" },
    on: { click: () => { focusInput(); repeat(message); } },
  });
}

/**
 * Draw the history of the open session with its running or failed question.
 * @param {Object[]} messages - See MessagePayload in web/payloads.py.
 */
export function drawMessages(messages) {
  showDraft();
  const list = $("chat-messages");
  const question = requests.running(app.currentId());
  const failure = requests.takeFailure(app.currentId());
  if (question?.stored) addMessage(messages, question.stored);
  const pending = question ? pendingNodes(question, messages) : [];
  list.replaceChildren(...messages.map(storedNode), ...pending);
  if (failure?.input.stored) {
    const content = failure.message ? errorContent(failure) : [t("chat.cancelled")];
    list.append(el("div", { className: "message error" }, content));
  } else if (failure) {
    returnQuestion(failure.input);
    if (failure.message) showError(failure);
  }
  if (!question && messages.at(-1)?.role === "user") list.append(repeatButton(messages.at(-1)));
  $("chat-send").hidden = question !== undefined;
  $("chat-cancel").hidden = question === undefined;
  list.scrollTop = list.scrollHeight;
}

/** Draw the messages of the open session after a change. */
function redraw() {
  drawMessages(app.current().messages);
  followMessages($("chat-messages"));
}

function drawAttachments() {
  $("chat-attachments").replaceChildren(...attachments.map((item, index) => el("div", { className: "attachment" }, [
    el("img", { attrs: { src: item.url, alt: item.file.name } }),
    el("button", { attrs: { type: "button", title: t("chat.remove_image"), "aria-label": t("chat.remove_image") },
      on: { click: () => removeAttachment(index) } }, [icon("close")]),
  ])));
}

function removeAttachment(index) {
  URL.revokeObjectURL(attachments[index].url);
  attachments.splice(index, 1);
  drawAttachments();
}

function addAttachments(files) {
  if ($("chat-attach").hidden) {
    showError(t("chat.no_images"));
    return;
  }
  if (files.length === 0) {
    showError(t("chat.wrong_type"));
    return;
  }
  const free = limits.attachments - attachments.length;
  if (files.length > free) showError(t("chat.too_many_images", { limit: limits.attachments }));
  for (const file of files.slice(0, Math.max(0, free))) attachments.push({ file, url: URL.createObjectURL(file) });
  drawAttachments();
}

function releaseImages(images) {
  for (const { url } of images) URL.revokeObjectURL(url);
}

function setComposer(text, images) {
  $("chat-input").value = text;
  saveDraft(draft, text);
  attachments = images;
  drawAttachments();
}

/** Show the unsent text of the open session, unless it is shown already. */
function showDraft() {
  const key = draftKey("chat", app.currentId());
  if (key === draft) return;
  draft = key;
  $("chat-input").value = loadDraft(key);
}

/** Remove unsent attachments and empty the input (when switching sessions). The text stays as a draft. */
export function resetComposer() {
  releaseImages(attachments);
  draft = null;
  setComposer("", []);
}

/** Return a question that was not stored, in front of what was entered in the meantime. */
function returnQuestion({ content, images }) {
  saveSent(draft, "");
  setComposer([content, $("chat-input").value].filter(Boolean).join("\n"), [...images, ...attachments]);
}

/** Focus the input before a button disappears. Not on touch devices, because it opens the keyboard. */
function focusInput() {
  if (!isTouch()) $("chat-input").focus();
}

/**
 * Send a question and keep its state up to date while the answer arrives.
 * @param {number} sessionId
 * @param {{content: string, images: {file: File, url: string}[], stored: Object|null, answer: string,
 *   node?: HTMLElement}} question - stored: the question as message of the session, answer: the text received so far,
 *   node: the element of the answer, see pendingNodes().
 * @param {(onEvent: (event: Object) => void) => Promise<void>} send - See api.js.
 * @returns {Promise<Object>} The event with the stored answer.
 */
async function receive(sessionId, question, send) {
  const isOpen = () => app.currentId() === sessionId;
  let last = null;
  await send((event) => {
    last = event;
    if (event.type === "user") {
      question.stored = event.message;
      saveSent(draftKey("chat", sessionId), "");
      app.updateSession(event.session);
      if (isOpen()) redraw();
      releaseImages(question.images);
    } else if (event.type === "delta") {
      question.answer += event.text;
      question.node.append(event.text);
      question.node.lang = languageOf(question.answer);
      if (isOpen()) followMessages($("chat-messages"));
    }
  });
  if (last?.type === "done") return last;
  if (last?.type !== "error") throw new Error(INTERRUPTED);
  throw Object.assign(new Error(last.message), { page: last.page });
}

async function submit() {
  const sessionId = app.currentId();
  const content = $("chat-input").value.trim();
  if (sessionId === null || requests.running(sessionId) || (!content && attachments.length === 0)) return;
  if (!checkLength(content, limits.question, "composer.long_message")) return;
  const question = { content, images: attachments, stored: null, answer: "" };
  setComposer("", []);
  saveSent(draft, content);
  const files = question.images.map(({ file }) => file);
  const done = await requests.run(sessionId, question, (options) => receive(
    sessionId, question, (onEvent) => sendMessage(sessionId, content, files, onEvent, options),
  ));
  if (done) showAnswer(done);
}

/** Request the answer to the last message of the open session again. */
async function repeat(message) {
  const sessionId = app.currentId();
  const question = { content: message.content, images: [], stored: message, answer: "" };
  const result = await requests.run(sessionId, question, async (options) => {
    const data = await getSession(sessionId);
    if (data.messages.at(-1)?.id !== message.id) return data;  // continued in another window
    return receive(sessionId, question, (onEvent) => repeatMessage(sessionId, message.id, onEvent, options));
  });
  if (result?.messages) app.update(result);
  else if (result) showAnswer(result);
}

function showAnswer({ session, message }) {
  app.updateSession(session);
  if (app.currentId() !== session.id) return;
  addMessage(app.current().messages, message);
  redraw();
}

/**
 * Wire up the composer.
 * @param {Object} shared - The state of the page, see main.js.
 */
export function initChat(shared) {
  app = shared;
  requests = createRequests(app, redraw);
  const input = $("chat-input");
  $("chat-form").addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  $("chat-cancel").addEventListener("click", () => { focusInput(); requests.cancel(); });
  input.placeholder = inputHint(t("chat.input_example"));
  submitOnEnter(input, submit);
  input.addEventListener("input", () => saveDraft(draft, input.value));
  input.addEventListener("paste", (event) => {
    const files = pastedImages(event);
    event.stopPropagation();  // images pasted here are chat attachments, not a new render
    if (files.length > 0) {
      event.preventDefault();
      addAttachments(files);
    }
  });
  $("chat-attach").addEventListener("click", () => chooseImages($("file-chat"), addAttachments));
  setupDropTarget($("chat"), addAttachments);
}

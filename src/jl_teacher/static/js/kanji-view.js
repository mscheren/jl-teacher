// Kanji Renderer: image upload (picker, camera, paste, drop), the render card and the chat below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { askConfirm } from "./confirm.js";
import { isTouch } from "./device.js";
import { $, el, showError } from "./dom.js";
import { draftKey } from "./drafts.js";
import { chooseImages, sourceButtons, takePhoto } from "./image-source.js";
import { dropMedia, keptMedia, mediaLoaded, sendKept } from "./kept-media.js";
import { hidePopover } from "./popover.js";
import { drawLoading, drawRender } from "./render.js";
import { createRequests } from "./running.js";
import { t } from "./texts.js";
import { pastedImages, pickFiles, setupDropTarget } from "./upload.js";

let app = null;  // see main.js
let uploads = null;  // requests to recognize an image

const handlers = {
  onSelect: () => pickFiles($("file-render"), uploadRender),
  onCamera: () => takePhoto(uploadRender),
  onReplace: () => chooseImages($("file-render"), uploadRender),
};

/** Recognize an image as the render of the open session (or of a new session if none is open). */
async function uploadRender(files) {
  if (files.length === 0) {
    showError(t("image.wrong_type"));
    return;
  }
  if (uploads.running(app.currentId())) {
    showError(t("kanji.running"));
    return;
  }
  if (app.current()?.render) {
    const id = app.currentId();
    const isConfirmed = await askConfirm(t("kanji.replace_question"), t("kanji.replace"));
    // A session that was still loading can open behind the question
    if (!isConfirmed || app.currentId() !== id || uploads.running(id)) return;
  }
  const sessionId = await app.openForInput();
  if (sessionId === null) return;
  await recognize(sessionId, files[0]);
}

const imageUrl = () => app.current()?.render?.image_url ?? null;

const photoKey = (sessionId) => draftKey("photo", sessionId);

/** Send a photo and keep it until it was recognized. */
async function recognize(sessionId, file) {
  const data = await uploads.run(sessionId, file, (options) => (
    sendKept(photoKey(sessionId), file, () => api.uploadRender(sessionId, file, options), imageUrl())
  ));
  if (data) app.update(data);
}

let photoUrl = null;  // of the shown photo that was not recognized

/** A photo that was not recognized, with the ways to go on. */
function keptNode(sessionId, file) {
  photoUrl = URL.createObjectURL(file);
  const button = (text, onClick) => el("button", {
    className: "button", text, attrs: { type: "button" }, on: { click: onClick },
  });
  return el("div", { className: "card kept-photo" }, [
    el("img", { attrs: { src: photoUrl, alt: t("kanji.image") } }),
    el("p", { text: t("kanji.kept") }),
    el("div", { className: "kept-actions" }, [
      button(t("action.try_again"), () => recognize(sessionId, file)),
      button(t("action.discard"), () => {
        dropMedia(photoKey(sessionId));
        drawArea();
        if (!isTouch()) /** @type {HTMLElement} */ ($("render-area").querySelector("button, .dropzone"))?.focus();
      }),
    ]),
  ]);
}

function drawArea() {
  const failure = uploads.takeFailure(app.currentId());
  if (failure?.message) showError(failure);
  if (uploads.running(app.currentId())) drawLoading($("render-area"), uploads.cancel);
  else drawRender($("render-area"), app.current(), handlers);
  if (photoUrl) URL.revokeObjectURL(photoUrl);
  photoUrl = null;
  if (uploads.running(app.currentId())) return;
  const key = photoKey(app.currentId());
  const kept = keptMedia(key);
  if (kept?.context !== imageUrl()) dropMedia(key);  // was recognized although the page was closed
  else if (kept) $("render-area").prepend(keptNode(app.currentId(), kept.blob));
}

export const kanjiView = {
  init(shared) {
    app = shared;
    uploads = createRequests(app, drawArea);
    mediaLoaded.then(() => { if (app.isActive("kanji") && app.current()) drawArea(); });
    const dropzone = $("kanji-dropzone");
    dropzone.addEventListener("click", handlers.onSelect);
    dropzone.addEventListener("keydown", (event) => { if (event.key === "Enter") handlers.onSelect(); });
    $("kanji-sources").append(sourceButtons(handlers));
    setupDropTarget(dropzone, uploadRender);
    setupDropTarget($("render-area"), uploadRender);
    // Paste outside the chat input: the image becomes the render (the chat input stops its own paste events)
    document.addEventListener("paste", (event) => {
      const target = /** @type {Element} */ (event.target);
      if (!app.isActive("kanji")) return;
      const files = pastedImages(event);
      if (files.length > 0 && target.tagName !== "INPUT") {
        event.preventDefault();
        uploadRender(files);
      }
    });
  },
  start(file) {
    if (file) uploadRender([file]);
  },
  /** Recognize an image in a new session. @param {File} file */
  read(file) {
    app.openStart("kanji", file);
  },
  draw(data) {
    drawArea();
    drawMessages(data.messages);
  },
  leave() {
    hidePopover();
    resetComposer();
  },
};

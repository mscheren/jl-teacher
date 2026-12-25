// Kanji Renderer: image upload (picker, camera, paste, drop), the render card and the chat below it.

import * as api from "./api.js";
import { drawMessages, resetComposer } from "./chat.js";
import { showError } from "./dom.js";
import { chooseImages, sourceButtons, takePhoto } from "./image-source.js";
import { hidePopover } from "./popover.js";
import { drawLoading, drawRender } from "./render.js";
import { pastedImages, pickFiles, setupDropTarget } from "./upload.js";

const $ = (id) => document.getElementById(id);
let app = null;  // see main.js
let uploading = false;

const handlers = {
  onSelect: () => pickFiles($("file-render"), uploadRender),
  onCamera: () => takePhoto(uploadRender),
  onReplace: () => chooseImages($("file-render"), uploadRender),
};

/** Recognize an image as the render of the open session (or of a new session if none is open). */
async function uploadRender(files) {
  if (files.length === 0) {
    showError("Please use a PNG, JPEG or WebP image.");
    return;
  }
  if (uploading) return;
  if (app.current()?.render && !confirm("Replace the current image? Each analysis holds exactly one render.")) return;
  uploading = true;
  try {
    if (app.current() === null && !(await app.openNew())) return;
    const sessionId = app.currentId();
    drawLoading($("render-area"));
    const data = await api.uploadRender(sessionId, files[0]);
    if (app.currentId() === sessionId) app.show(data);
    app.updateSession(data.session);
  } catch (error) {
    showError(error.message);
    if (app.isActive("kanji") && app.current()) drawRender($("render-area"), app.current().render, handlers);
  } finally {
    uploading = false;
  }
}

export const kanjiView = {
  init(shared) {
    app = shared;
    const dropzone = $("kanji-dropzone");
    dropzone.addEventListener("click", handlers.onSelect);
    dropzone.addEventListener("keydown", (event) => { if (event.key === "Enter") handlers.onSelect(); });
    $("kanji-sources").append(sourceButtons(handlers));
    setupDropTarget(dropzone, uploadRender);
    setupDropTarget($("render-area"), uploadRender);
    // Paste outside the chat input: the image becomes the render (the chat input stops its own paste events)
    document.addEventListener("paste", (event) => {
      if (!app.isActive("kanji")) return;
      const files = pastedImages(event);
      if (files.length > 0 && event.target.tagName !== "INPUT") {
        event.preventDefault();
        uploadRender(files);
      }
    });
  },
  draw(data) {
    drawRender($("render-area"), data.render, handlers);
    drawMessages(data.messages);
  },
  leave() {
    hidePopover();
    resetComposer();
  },
};

// Input of an impression: a photo or image file, a text by keyboard or voice.

import { addPhoto, addText } from "./api-impressions.js";
import { checkLength } from "./composer.js";
import { isTouch } from "./device.js";
import { $, el, showError } from "./dom.js";
import { sourceButtons, takePhoto } from "./image-source.js";
import { limits } from "./limits.js";
import { readPhotos } from "./photo-reader.js";
import { drawTextForm } from "./text-form.js";
import { pickFiles } from "./upload.js";

/**
 * Draw the input bar as the only content of a container.
 * @param {HTMLElement} container
 * @param {(added: Object) => void} onAdded - Takes the session of every stored impression.
 * @returns {{addFiles: (files: File[]) => Promise<void>, cancel: () => void}} `addFiles` takes dropped or pasted
 *   images. `cancel` drops a running recording or recognition, a written text stays.
 */
export function createCaptureBar(container, onAdded) {
  const status = el("p", { className: "hint", attrs: { role: "status" } });
  const textArea = el("div");
  let last = Promise.resolve();  // the input that is stored last
  let isSubmitting = false;

  async function send(requests) {
    status.textContent = "Adding...";
    let count = 0;
    try {
      for (const request of requests) {
        const added = await request();
        count += 1;
        if (added.focus.status === "unread") readPhotos([added.session.id]);
        onAdded(added);
      }
    } catch (error) {
      showError(error.message);
    }
    if (count > 0) status.textContent = count === 1 ? "Added." : `${count} images added.`;
    else status.textContent = "";
    return count === requests.length;
  }

  /** Store impressions after the ones that are being stored. Resolves with whether all were stored. */
  function store(requests) {
    const result = last.then(() => send(requests));
    last = result.then(() => {});
    return result;
  }

  async function addFiles(files) {
    if (files.length === 0) showError("Please use a PNG, JPEG or WebP image.");
    else await store(files.map((file) => () => addPhoto(file)));
  }

  async function submit(text, isSpoken) {
    if (isSubmitting || !text.trim() || !checkLength(text, limits.impression, "text")) return;
    isSubmitting = true;
    if (await store([() => addText(text, isSpoken ? "voice" : "text")])) form.clear(text);
    isSubmitting = false;
  }

  const form = drawTextForm(textArea, {
    label: "Text of the impression", placeholder: "What you saw or heard", button: "Add", rows: 3, onSubmit: submit,
  });
  container.replaceChildren(sourceButtons({
    onCamera: isTouch() ? () => takePhoto(addFiles) : null, onSelect: () => pickFiles($("file-render"), addFiles),
  }), textArea, status);
  container.classList.add("capture-bar");
  return { addFiles, cancel: form.cancel };
}

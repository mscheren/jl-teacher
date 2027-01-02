// Input of an impression: a photo or image file, a text by keyboard or voice.

import { addPhoto, addText } from "./api-impressions.js";
import { checkLength } from "./composer.js";
import { isTouch } from "./device.js";
import { $, el, showError } from "./dom.js";
import { draftKey } from "./drafts.js";
import { sourceButtons, takePhoto } from "./image-source.js";
import { limits } from "./limits.js";
import { readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { tracked } from "./running.js";
import { drawTextForm } from "./text-form.js";
import { t } from "./texts.js";
import { pastedImages, pickFiles, setupDropTarget } from "./upload.js";

/**
 * Draw the input bar as the only content of a container.
 * @param {HTMLElement} container - Its content is replaced.
 * @param {HTMLElement} area - Takes dropped images, and pasted ones while it is visible.
 * @param {(added: Object) => void} [onAdded] - Takes the session of every stored impression.
 * @returns {{cancel: () => void}} `cancel` drops a running recording or recognition when the page is left, a written
 *   text stays.
 */
export function createCaptureBar(container, area, onAdded = () => {}) {
  const status = el("p", { className: "hint", attrs: { role: "status" } });
  const textArea = el("div");
  let last = Promise.resolve();  // the input that is stored last
  let isSubmitting = false;
  let storing = 0;  // number of inputs that are being stored or wait for it

  function report(ids) {
    const text = ids.length === 1 ? `${t("capture.added")} ` : t("capture.images_added", { count: ids.length });
    status.replaceChildren(...(ids.length === 0 ? [] : [text]), ...(ids.length !== 1 ? [] : [
      el("a", { text: t("capture.add_note"), attrs: { href: routeTo("impression", ids[0]) } }),
    ]));
  }

  async function send(requests) {
    status.textContent = t("capture.adding");
    const ids = [];
    try {
      for (const request of requests) {
        const added = await request();
        ids.push(added.session.id);
        if (added.focus.status === "unread") readPhotos([added.session.id]);
        onAdded(added);
      }
    } catch (error) {
      showError(error);
    }
    report(ids);
    return ids.length === requests.length;
  }

  /** Store impressions after the ones that are being stored. Resolves with whether all were stored. */
  function store(requests) {
    storing += 1;
    const result = tracked(last.then(() => send(requests)));
    last = result.then(() => { storing -= 1; });
    return result;
  }

  async function addFiles(files) {
    if (files.length === 0) showError(t("image.wrong_type"));
    else await store(files.map((file) => () => addPhoto(file)));
  }

  async function submit(text, isSpoken) {
    if (isSubmitting || !text.trim() || !checkLength(text, limits.impression, "composer.long_text")) return;
    isSubmitting = true;
    if (await store([() => addText(text, isSpoken ? "voice" : "text")])) form.clear(text);
    isSubmitting = false;
  }

  const form = drawTextForm(textArea, {
    label: t("impression.input"), placeholder: t("impression.input_example"), button: t("action.add"), rows: 3,
    draft: draftKey(container.id),
    onSubmit: submit,
  });
  container.replaceChildren(sourceButtons({
    onCamera: isTouch() ? () => takePhoto(addFiles) : null, onSelect: () => pickFiles($("file-render"), addFiles),
  }), textArea, status);
  container.classList.add("capture-bar");
  setupDropTarget(area, addFiles);
  document.addEventListener("paste", (event) => {
    const files = area.offsetParent !== null ? pastedImages(event) : [];
    if (files.length === 0) return;
    event.preventDefault();
    addFiles(files);
  });
  return {
    cancel() {
      form.cancel();
      if (storing === 0) status.textContent = "";
    },
  };
}

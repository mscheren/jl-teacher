// Content that another app shares with the Android app (SharedContent.kt). It is only stored after "Add".

import { addPhoto, addText } from "./api-impressions.js";
import { checkLength } from "./composer.js";
import { cancelQuestion } from "./confirm.js";
import { el, showError } from "./dom.js";
import { request } from "./http.js";
import { limits } from "./limits.js";
import { readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { closeSheet, openSheet } from "./sheet.js";
import { t } from "./texts.js";
import { IMAGE_TYPES } from "./upload.js";

let count = 0;  // only the content that was shared last is shown

/**
 * The text without the address and the quotation marks that browsers add.
 * @param {{text: string, subject: string}} content - What the other app shared.
 * @returns {string} The cleaned text, the title if nothing is left of it, and the original text if there is no title.
 */
export function sharedText({ text, subject }) {
  const quoted = text.trim().replace(/(^|\s)https?:\/\/[!-~]+$/, "").trim();
  return quoted.replace(/^["“]([^"“”]*)["”]$/, "$1") || subject || text;
}

function open(children) {
  openSheet(t("start.impression_title"), [
    el("div", { className: "share-sheet" }, [el("h2", { text: t("start.impression_title") }), ...children]),
  ]);
}

const closeButton = (text) => el("button", {
  className: "button", text, attrs: { type: "button" }, on: { click: closeSheet },
});

/** The page stays open, because it can have an input that was not sent. */
function showAdded(id) {
  open([
    el("p", { text: t("capture.shared"), attrs: { role: "status" } }),
    el("div", { className: "impression-actions" }, [
      el("a", {
        className: "button", text: t("capture.add_note"), attrs: { href: routeTo("impression", id) },
        on: { click: closeSheet },
      }),
      closeButton(t("action.close")),
    ]),
  ]);
}

async function loadImage(path) {
  const blob = await (await request("GET", path)).blob();
  if (!IMAGE_TYPES.includes(blob.type)) throw new Error(t("image.wrong_type"));
  return new File([blob], "shared", { type: blob.type });
}

/** Ask whether to add the content. `send` stores it, or returns null if it cannot be stored like this. */
function ask(content, send) {
  const cancel = closeButton(t("action.cancel"));
  const add = el("button", {
    className: "button primary", text: t("action.add"),
    attrs: { type: "button", autofocus: "" },  // keeps the keyboard closed
  });
  add.addEventListener("click", async () => {
    add.disabled = cancel.disabled = true;
    try {
      const added = await send();
      if (!added) return;
      if (added.focus.status === "unread") readPhotos([added.session.id]);
      if (add.isConnected && closeSheet()) showAdded(added.session.id);  // not over other content or a closed sheet
    } catch (error) {
      showError(error.message);
    } finally {
      add.disabled = cancel.disabled = false;
    }
  });
  open([content, el("div", { className: "impression-actions" }, [add, cancel])]);
}

function askForText(text) {
  const input = el("textarea", { attrs: { rows: "5", lang: "ja", "aria-label": t("impression.input") } });
  input.value = text;
  ask(el("div", { className: "field" }, [input]), async () => {
    if (!input.value.trim() || !checkLength(input.value, limits.impression, "composer.long_text")) return null;
    return addText(input.value, "text");
  });
}

async function askForImage(path) {
  count += 1;
  const current = count;
  open([el("p", { text: t("capture.loading"), attrs: { role: "status" } }), closeButton(t("action.cancel"))]);
  try {
    const file = await loadImage(path);
    if (current !== count) return;
    const url = URL.createObjectURL(file);
    const image = el("img", { attrs: { src: url, alt: t("capture.shared_image") } });
    image.addEventListener("load", () => URL.revokeObjectURL(url));
    if (closeSheet()) ask(image, () => addPhoto(file));
  } catch (error) {
    if (current !== count) return;
    closeSheet();
    showError(error.message);
  }
}

/**
 * Show shared content.
 * @param {{image: string|null, text: string, subject: string}} content - `image` is the address of the image.
 * @returns {boolean} Always true: the page has taken over the content.
 */
export function share({ image, text, subject }) {
  count += 1;
  cancelQuestion();  // the sheet would cover it
  if (image) askForImage(image);
  else if (text || subject) askForText(sharedText({ text, subject }));
  else showError(t("capture.not_possible"));
  return true;
}

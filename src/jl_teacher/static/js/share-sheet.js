// Content that another app shares with the Android app (SharedContent.kt). Nothing is stored before the user chose what
// to do with it.

import { addPhoto, addText } from "./api-impressions.js";
import { checkLength } from "./composer.js";
import { cancelQuestion } from "./confirm.js";
import { correctionView } from "./correction-view.js";
import { dictionaryView } from "./dictionary-view.js";
import { el, showError } from "./dom.js";
import { request } from "./http.js";
import { kanjiView } from "./kanji-view.js";
import { limits } from "./limits.js";
import { readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { closeSheet, openSheet } from "./sheet.js";
import { t } from "./texts.js";
import { IMAGE_TYPES } from "./upload.js";

const TEXTS = {
  correct: [t("share.correct"), t("share.correct_hint")],
  look_up: [t("share.look_up"), t("share.look_up_hint")],
  read: [t("share.read"), t("share.read_hint")],
  keep: [t("share.keep"), t("share.keep_hint")],
};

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

function open(title, children) {
  openSheet(title, [el("div", { className: "share-sheet" }, [el("h2", { text: title }), ...children])]);
}

const closeButton = (text) => el("button", {
  className: "button", text, attrs: { type: "button" }, on: { click: closeSheet },
});

/** The page stays open, because it can have an input that was not sent. */
function showAdded(id) {
  open(t("impression.page"), [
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

/**
 * Ask what to do with the content.
 * @param {HTMLElement} content - Shows the content.
 * @param {{name: string, run: () => void, canRun?: () => Promise<boolean>}[]} uses - `name`: of the texts, `run`: opens
 *   the function with the content, `canRun`: whether the user still wants that.
 * @param {() => Promise<Object|null>} add - Stores an impression, null if the content cannot be stored like this.
 */
function ask(content, uses, add) {
  const keep = async () => {
    const added = await add();
    if (!added) return;
    if (added.focus.status === "unread") readPhotos([added.session.id]);
    if (list.isConnected && closeSheet()) showAdded(added.session.id);  // not over other content or a closed sheet
  };
  const buttons = [
    ...uses.map(({ name, run, canRun }) => choiceButton(name, async () => {
      if (canRun && !(await canRun())) return;
      closeSheet();  // first, because it returns the focus
      run();
    })),
    choiceButton("keep", keep),
  ];
  buttons[0].setAttribute("autofocus", "");  // keeps the keyboard closed
  const list = el("ul", { className: "suggestions" }, buttons.map((button) => el("li", {}, [button])));
  const cancel = closeButton(t("action.cancel"));

  function choiceButton(name, onClick) {
    const button = el("button", { className: "suggestion", attrs: { type: "button" } }, [
      el("span", { className: "suggestion-sentence", text: TEXTS[name][0] }),
      el("span", { className: "hint", text: TEXTS[name][1] }),
    ]);
    button.addEventListener("click", async () => {
      const controls = [...buttons, cancel];
      for (const control of controls) control.disabled = true;
      try {
        await onClick();
      } catch (error) {
        showError(error);
      } finally {
        for (const control of controls) control.disabled = false;
      }
    });
    return button;
  }

  open(t("share.title"), [content, list, cancel]);
}

function askForText(text) {
  const input = el("textarea", { attrs: { rows: "5", lang: "ja", "aria-label": t("impression.input") } });
  input.value = text;
  const uses = [
    { name: "correct", view: correctionView }, { name: "look_up", view: dictionaryView },
  ].map(({ name, view }) => ({
    name, run: () => view.prefill(input.value), canRun: () => view.canPrefill(input.value),
  }));
  ask(el("div", { className: "field" }, [input]), uses, async () => {
    if (!input.value.trim() || !checkLength(input.value, limits.impression, "composer.long_text")) return null;
    return addText(input.value, "text");
  });
}

async function askForImage(path) {
  count += 1;
  const current = count;
  open(t("share.title"), [
    el("p", { text: t("capture.loading"), attrs: { role: "status" } }), closeButton(t("action.cancel")),
  ]);
  try {
    const file = await loadImage(path);
    if (current !== count) return;
    const url = URL.createObjectURL(file);
    const image = el("img", { attrs: { src: url, alt: t("capture.shared_image") } });
    image.addEventListener("load", () => URL.revokeObjectURL(url));
    if (closeSheet()) ask(image, [{ name: "read", run: () => kanjiView.read(file) }], () => addPhoto(file));
  } catch (error) {
    if (current !== count) return;
    closeSheet();
    showError(error);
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

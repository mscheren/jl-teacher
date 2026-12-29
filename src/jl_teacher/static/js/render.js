// The render card: upload dropzone, loading state, Kanji display box with readings and translation.

import { isTouch } from "./device.js";
import { el, loadingNode } from "./dom.js";
import { helpNode } from "./help.js";
import { sourceButtons } from "./image-source.js";
import { kanjiDetails } from "./kanji-details.js";
import { attachDetails, hidePopover } from "./popover.js";
import { t } from "./texts.js";

const KANJI = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u{20000}-\u{2a6df}]/u;

const KATAKANA = /[ァ-ヶー]+/g;

/** A reading in Hiragana. Words that the text itself writes in Katakana stay as they are. */
function inHiragana({ text, reading }) {
  const kept = text.match(KATAKANA) ?? [];
  const parts = kept.length > 0 ? reading.split(new RegExp(`(${kept.join("|")})`)) : [reading];
  return parts.map((part) => kept.includes(part) ? part
    : part.replace(/[ァ-ヶ]/g, (char) => String.fromCharCode(char.charCodeAt(0) - 0x60))).join("");
}

function segmentNode(segment, kanjiInfo, script) {
  const text = el("span", { className: "segment-text" });
  for (const char of segment.text) {
    if (KANJI.test(char)) {
      const span = el("span", { className: "kanji", text: char, attrs: { tabindex: "0" } });
      attachDetails(span, t("kanji.details", { char }), () => kanjiDetails(char, kanjiInfo[char]));
      text.append(span);
    } else {
      text.append(char);
    }
  }
  const reading = script === "hiragana" ? inHiragana(segment) : segment.reading;
  return el("span", { className: "segment" }, [
    text, el("span", { className: "segment-reading", text: reading }),
  ]);
}

/** A button that shows and hides the readings in the box. */
function readingButton(box) {
  const label = () => t(box.classList.contains("without-readings") ? "kanji.show_readings" : "kanji.hide_readings");
  box.classList.add("without-readings");
  const button = el("button", { className: "button", text: label(), attrs: { type: "button" }, on: { click: () => {
    box.classList.toggle("without-readings");
    button.textContent = label();
  } } });
  return button;
}

function kanjiBox(render, script) {
  if (render.status !== "kanji") {
    return el("div", { className: "kanji-box" }, [el("p", { className: "no-kanji", text: t("kanji.no_kanji") })]);
  }
  return el("div", { className: "kanji-box", attrs: { lang: "ja" } },
    render.lines.map((line) => el("div", { className: "kanji-line" },
      line.map((segment) => segmentNode(segment, render.kanji, script)))));
}

/**
 * Draw the render area.
 * @param {HTMLElement} container - The element.
 * @param {{render: Object|null, level: Object}} session - Render payload from the API, or null if the analysis has
 *   none, and how to present it, see LevelPayload in payloads.py.
 * @param {{onSelect: () => void, onCamera: () => void, onReplace: () => void}} handlers - Open the file picker, the
 *   camera, or whatever suits the device to replace the image.
 */
export function drawRender(container, { render, level }, handlers) {
  hidePopover();
  if (!render && isTouch()) {
    container.replaceChildren(sourceButtons(handlers));
    return;
  }
  if (!render) {
    const zone = el("div", {
      className: "dropzone",
      attrs: { tabindex: "0", role: "button" },
      on: { click: handlers.onSelect, keydown: (e) => { if (e.key === "Enter") handlers.onSelect(); } },
    }, [
      el("p", { text: t("kanji.drop") }),
      el("p", { className: "hint", text: t("kanji.hint") }),
    ]);
    container.replaceChildren(zone);
    return;
  }
  const box = kanjiBox(render, level.reading);
  const image = el("div", { className: "render-image" }, [
    el("img", { attrs: { src: render.image_url, alt: t("kanji.image") } }),
    el("div", { className: "render-actions" }, [
      el("button", { className: "button", text: t("kanji.replace"), attrs: { type: "button" },
        on: { click: handlers.onReplace } }),
      render.status === "kanji" && !level.is_reading_open ? readingButton(box) : null,
    ]),
  ]);
  container.replaceChildren(el("div", { className: "render" }, [
    image,
    el("div", {}, [box, helpNode(t("help.translation"), render.translation, level.is_help_open)]),
  ]));
}

/**
 * Show the analysing state.
 * @param {HTMLElement} container - The element.
 * @param {() => void} onCancel - Called by the button.
 */
export function drawLoading(container, onCancel) {
  hidePopover();
  container.replaceChildren(loadingNode(t("kanji.analysing"), onCancel));
}

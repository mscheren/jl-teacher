// The render card: upload dropzone, loading state, Kanji display box with Katakana readings.

import { isTouch } from "./device.js";
import { el, loadingNode } from "./dom.js";
import { sourceButtons } from "./image-source.js";
import { kanjiDetails } from "./kanji-details.js";
import { attachDetails, hidePopover } from "./popover.js";
import { t } from "./texts.js";

const KANJI = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u{20000}-\u{2a6df}]/u;

function segmentNode(segment, kanjiInfo) {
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
  const reading = el("span", { className: "segment-reading", text: segment.reading });
  return el("span", { className: "segment" }, [text, reading]);
}

function kanjiBox(render) {
  if (render.status !== "kanji") {
    return el("div", { className: "kanji-box" }, [el("p", { className: "no-kanji", text: t("kanji.no_kanji") })]);
  }
  return el("div", { className: "kanji-box", attrs: { lang: "ja" } },
    render.lines.map((line) => el("div", { className: "kanji-line" },
      line.map((segment) => segmentNode(segment, render.kanji)))));
}

/**
 * Draw the render area.
 * @param {HTMLElement} container - The element.
 * @param {Object|null} render - Render payload from the API, or null if the analysis has none.
 * @param {{onSelect: () => void, onCamera: () => void, onReplace: () => void}} handlers - Open the file picker, the
 *   camera, or whatever suits the device to replace the image.
 */
export function drawRender(container, render, handlers) {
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
  const image = el("div", { className: "render-image" }, [
    el("img", { attrs: { src: render.image_url, alt: t("kanji.image") } }),
    el("div", { className: "render-actions" }, [
      el("button", { className: "button", text: t("kanji.replace"), attrs: { type: "button" },
        on: { click: handlers.onReplace } }),
    ]),
  ]);
  container.replaceChildren(el("div", { className: "render" }, [image, kanjiBox(render)]));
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

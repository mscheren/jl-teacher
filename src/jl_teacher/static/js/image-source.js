// Where images come from: the file picker, on touch devices also the camera.

import { isTouch } from "./device.js";
import { $, el } from "./dom.js";
import { icon } from "./icons.js";
import { closeSheet, openSheet } from "./sheet.js";
import { pickFiles } from "./upload.js";

/** Open the camera and call onFiles with the photo. */
export function takePhoto(onFiles) {
  pickFiles($("file-camera"), onFiles);
}

/** Buttons "Take photo" and "Choose image". Without `onCamera` only the second one. */
export function sourceButtons({ onCamera, onSelect }) {
  return el("div", { className: "source-buttons" }, [
    onCamera ? el("button", { className: "button primary", attrs: { type: "button" }, on: { click: onCamera } },
      [icon("camera"), "Take photo"]) : null,
    el("button", { className: "button", attrs: { type: "button" }, on: { click: onSelect } },
      [icon("image"), "Choose image"]),
  ]);
}

/**
 * Let the user choose images: directly with the file picker, on touch devices after asking for camera or picker.
 * @param {HTMLInputElement} input - Hidden file input for the picker.
 * @param {(files: File[]) => void} onFiles
 */
export function chooseImages(input, onFiles) {
  if (!isTouch()) {
    pickFiles(input, onFiles);
    return;
  }
  openSheet("Add an image", [sourceButtons({
    onCamera: () => { closeSheet(); takePhoto(onFiles); },
    onSelect: () => { closeSheet(); pickFiles(input, onFiles); },
  })]);
}

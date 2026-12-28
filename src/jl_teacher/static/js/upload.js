// Input of images: drag and drop, paste, file picker.

export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];

/**
 * Keep only supported image files.
 * @param {Iterable<File>|null} fileList - The files.
 * @returns {File[]} The images.
 */
export function imageFiles(fileList) {
  return Array.from(fileList || []).filter((file) => IMAGE_TYPES.includes(file.type));
}

/**
 * The images of a paste event.
 * @param {ClipboardEvent} event - The event.
 * @returns {File[]} The images, for example screenshots.
 */
export function pastedImages(event) {
  return imageFiles(Array.from(event.clipboardData?.items || [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter(Boolean));
}

/**
 * Make an element accept dropped images.
 * @param {HTMLElement} element - The element.
 * @param {(files: File[]) => void} onFiles - Called with the supported images (may be empty).
 */
export function setupDropTarget(element, onFiles) {
  let depth = 0;  // dragenter/dragleave fire for every child element
  element.addEventListener("dragenter", (event) => {
    event.preventDefault();
    depth += 1;
    element.classList.add("dragover");
  });
  element.addEventListener("dragover", (event) => event.preventDefault());
  element.addEventListener("dragleave", () => {
    depth = Math.max(0, depth - 1);
    if (depth === 0) element.classList.remove("dragover");
  });
  element.addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation();
    depth = 0;
    element.classList.remove("dragover");
    onFiles(imageFiles(event.dataTransfer.files));
  });
}

/**
 * Open a hidden file input and call onFiles with the selected images.
 * @param {HTMLInputElement} input - The input.
 * @param {(files: File[]) => void} onFiles - Takes the supported images, which can be none.
 */
export function pickFiles(input, onFiles) {
  input.value = "";
  input.onchange = () => onFiles(imageFiles(input.files));
  input.click();
}

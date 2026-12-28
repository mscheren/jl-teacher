// Reduce large images before the upload: phone photos would exceed the upload limit and slow down the recognition.

// Limit by area, not by the longest side: long screenshots (e.g. 1080 x 6000) would otherwise become unreadable
export const MAX_PIXELS = 2048 * 2048;
const JPEG_QUALITY = 0.9;

function drawScaled(bitmap, scale) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";  // JPEG has no transparency
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.imageSmoothingQuality = "high";
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas;
}

/**
 * Scale an image down to MAX_PIXELS as JPEG, upright according to its EXIF orientation.
 * @param {File} file - The image.
 * @returns {Promise<File>} The original file if it is small enough or cannot be decoded (the server then checks it).
 */
export async function downscale(file) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return file;
  }
  try {
    const pixels = bitmap.width * bitmap.height;
    if (pixels <= MAX_PIXELS) return file;
    const canvas = drawScaled(bitmap, Math.sqrt(MAX_PIXELS / pixels));
    const blob = await new Promise((resolve) => { canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY); });
    return blob ? new File([blob], `${file.name.replace(/\.\w+$/, "")}.jpg`, { type: "image/jpeg" }) : file;
  } finally {
    bitmap.close();
  }
}

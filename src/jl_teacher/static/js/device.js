// Capability checks. Layout and input differences depend on these, never on "is this the Android app".
// The queries must match the media queries in mobile.css.

const NARROW = window.matchMedia("(max-width: 767px), (max-height: 500px) and (pointer: coarse)");
const TOUCH = window.matchMedia("(pointer: coarse)");
const HOVER = window.matchMedia("(hover: hover)");

/**
 * Phone layout: top bar, drawer and one column.
 * @returns {boolean} True for the layout of a phone.
 */
export const isNarrow = () => NARROW.matches;

/**
 * The main input is a finger: photo button, sheets, Enter writes a new line.
 * @returns {boolean} True for a finger.
 */
export const isTouch = () => TOUCH.matches;

/**
 * The main input can hover: Kanji details in the hover box instead of a sheet.
 * @returns {boolean} True for example for a mouse.
 */
export const canHover = () => HOVER.matches;

/**
 * Call `handler` when the layout switches between phone and desktop.
 * @param {() => void} handler - Called after the change.
 */
export function onLayoutChange(handler) {
  NARROW.addEventListener("change", handler);
}

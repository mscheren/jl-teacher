// Line icons (24 x 24, stroked with currentColor), drawn for this app: no icon library and no licence notice.
// Static buttons in the template name their icons in data-icon (space separated); fillIcons() inserts them.

import { all } from "./dom.js";

const SVG_NS = "http://www.w3.org/2000/svg";

/** Icon shapes: [tag, attributes] per SVG child element. */
const SHAPES = {
  scan: [
    ["path", { d: "M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" }],
    ["path", { d: "M8 9h8M12 9v7M9 12.5h6" }],
  ],
  check: [
    ["path", { d: "M4 6h16M4 11h9M4 16h6" }],
    ["path", { d: "M13 17l2.5 2.5L21 14" }],
  ],
  bubble: [
    ["path", { d: "M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-7l-5 4v-4H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" }],
    ["path", { d: "M8 9h8M8 12.5h5" }],
  ],
  book: [
    ["path", { d: "M5 5a2 2 0 0 1 2-2h12v18H7a2 2 0 0 1-2-2z" }],
    ["path", { d: "M5 19a2 2 0 0 1 2-2h12M9 7.5h6M9 11h4" }],
  ],
  pencil: [
    ["path", { d: "M4 20h4L18.5 9.5a2.12 2.12 0 0 0-3-3L5 17v3z" }],
    ["path", { d: "M14 8l3 3" }],
  ],
  menu: [["path", { d: "M4 6h16M4 12h16M4 18h16" }]],
  camera: [
    ["path", { d: "M4 8h3.5L9 5h6l1.5 3H20a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" }],
    ["circle", { cx: "12", cy: "13", r: "3.5" }],
  ],
  mic: [
    ["rect", { x: "9", y: "3", width: "6", height: "11", rx: "3" }],
    ["path", { d: "M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M9 21h6" }],
  ],
  misheard: [
    ["path", { d: "M9 9v2a3 3 0 0 0 4.5 2.6M15 11V6a3 3 0 0 0-5.7-1.3M12 18v3M9 21h6" }],
    ["path", { d: "M5.5 11.5a6.5 6.5 0 0 0 10 5.5M18.5 11.5a6.5 6.5 0 0 1-.6 2.7M4 3l16 18" }],
  ],
  keyboard: [
    ["rect", { x: "3", y: "6", width: "18", height: "12", rx: "2" }],
    ["path", { d: "M7 10h.01M10.3 10h.01M13.7 10h.01M17 10h.01M8 14h8" }],
  ],
  play: [["path", { d: "M8 5.5v13l10.5-6.5z" }]],
  stop: [["rect", { x: "7", y: "7", width: "10", height: "10", rx: "1" }]],
  close: [["path", { d: "M6 6l12 12M18 6L6 18" }]],
  copy: [
    ["rect", { x: "9", y: "9", width: "11", height: "11", rx: "2" }],
    ["path", { d: "M5 15a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1" }],
  ],
  done: [["path", { d: "M5 12.5l4.5 4.5L19 7.5" }]],
  image: [
    ["rect", { x: "3", y: "4", width: "18", height: "16", rx: "2" }],
    ["circle", { cx: "9", cy: "10", r: "1.75" }],
    ["path", { d: "M21 16l-5-5-9 9" }],
  ],
  moon: [["path", { d: "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" }]],
  sun: [
    ["circle", { cx: "12", cy: "12", r: "4" }],
    ["path", { d: "M12 2v2M12 20v2M2 12h2M20 12h2" }],
    ["path", { d: "M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" }],
  ],
};

/**
 * Create an icon. Decorative: the button around it carries the accessible name.
 * @param {string} name - A key of SHAPES.
 * @returns {SVGSVGElement} With the classes "icon" and "icon-<name>"; the size comes from CSS.
 * @throws {Error} If there is no such icon.
 */
export function icon(name) {
  const shapes = SHAPES[name];
  if (!shapes) throw new Error(`Unknown icon: ${name}`);
  const svg = document.createElementNS(SVG_NS, "svg");
  const attrs = {
    class: `icon icon-${name}`, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.75",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false",
  };
  for (const [key, value] of Object.entries(attrs)) svg.setAttribute(key, value);
  for (const [tag, shapeAttrs] of shapes) {
    const shape = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(shapeAttrs)) shape.setAttribute(key, value);
    svg.append(shape);
  }
  return svg;
}

/** Insert the icons named in the data-icon attribute of every element of the page. */
export function fillIcons() {
  for (const element of all("[data-icon]")) {
    element.replaceChildren(...element.dataset.icon.split(" ").map(icon));
  }
}

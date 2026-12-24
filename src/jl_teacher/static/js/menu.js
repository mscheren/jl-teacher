// The functions of the app as menu in the sidebar and as cards on the start page.

import { el } from "./dom.js";
import { FEATURES } from "./features.js";
import { icon } from "./icons.js";
import { routeTo } from "./router.js";

const SOON = "Not available yet";

function entry(feature, available, className, children) {
  if (!available) return el("span", { className: `${className} disabled`, attrs: { title: SOON } }, children);
  return el("a", { className, attrs: { href: routeTo(feature.id) } }, children);
}

/**
 * Draw the menu.
 * @param {string|null} activeId - The open function.
 * @param {(id: string) => boolean} isAvailable
 */
export function drawMenu(activeId, isAvailable) {
  document.getElementById("feature-menu").replaceChildren(...FEATURES.map((feature) => {
    const item = entry(feature, isAvailable(feature.id), "feature-item",
      [icon(feature.icon), el("span", { text: feature.title })]);
    if (feature.id === activeId) {
      item.classList.add("active");
      item.setAttribute("aria-current", "page");
    }
    return item;
  }));
}

/** Draw the cards of the start page. */
export function drawCards(isAvailable) {
  document.getElementById("feature-cards").replaceChildren(...FEATURES.map((feature) => {
    const available = isAvailable(feature.id);
    return entry(feature, available, "feature-card", [
      icon(feature.icon),
      el("h2", { text: feature.title }),
      el("p", { text: feature.description }),
      available ? null : el("p", { className: "hint", text: SOON }),
    ]);
  }));
}

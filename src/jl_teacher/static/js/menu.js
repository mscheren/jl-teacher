// The functions of the app as menu in the sidebar and as cards on the start page.

import { el } from "./dom.js";
import { FEATURES } from "./features.js";
import { icon } from "./icons.js";
import { routeTo } from "./router.js";

const link = (feature, className, children) => el("a", { className, attrs: { href: routeTo(feature.id) } }, children);

/**
 * Draw the menu.
 * @param {string|null} activeId - The open function.
 */
export function drawMenu(activeId) {
  document.getElementById("feature-menu").replaceChildren(...FEATURES.map((feature) => {
    const item = link(feature, "feature-item", [icon(feature.icon), el("span", { text: feature.title })]);
    if (feature.id === activeId) {
      item.classList.add("active");
      item.setAttribute("aria-current", "page");
    }
    return item;
  }));
}

/** Draw the cards of the start page. */
export function drawCards() {
  document.getElementById("feature-cards").replaceChildren(...FEATURES.map((feature) => link(feature, "feature-card", [
    icon(feature.icon), el("h2", { text: feature.title }), el("p", { text: feature.description }),
  ])));
}

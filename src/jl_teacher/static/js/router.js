// Addresses: "" (start page), "#/kanji" (a function), "#/kanji/5" (a session of the function), "#/settings" (a page),
// "#/focus/2" (an item of a page), "#/impression/7" (an item of a page that is only reached through another page).

import { featureById } from "./features.js";

// parent: the page one level up, for pages that only exist for an item
const PAGES = {
  settings: { hasItems: false }, setup: { hasItems: false }, focus: { hasItems: true },
  impression: { hasItems: true, parent: "focus" },
};

/**
 * Read an address.
 * @param {string} hash - location.hash
 * @returns {{page: string|null, feature: Object|null, id: number|null}} Unknown addresses lead to the start page.
 */
export function parseRoute(hash) {
  const [, name, number] = hash.match(/^#\/([a-z]+)(?:\/(\d+))?$/) ?? [];
  const isPage = Object.hasOwn(PAGES, name) && (number ? PAGES[name].hasItems : !PAGES[name].parent);
  const page = isPage ? name : null;
  const feature = featureById(name);
  return { page, feature, id: (page || feature) && number ? Number(number) : null };
}

/**
 * The address of a function or page, or of one of its sessions or items.
 * @param {string} name - The function or page.
 * @param {number|null} [id] - The session or item.
 * @returns {string} The value for `location.hash`.
 */
export const routeTo = (name, id = null) => (id === null ? `#/${name}` : `#/${name}/${id}`);

const navigation = /** @type {any} */ (window).navigation;  // missing in older browsers
let openEntry = null;

/** Remember the entry of the browser history that belongs to the drawn page. */
export function rememberEntry() {
  openEntry = navigation?.currentEntry ?? null;
}

/**
 * Return to the remembered entry after another address was opened, by a link or by going back.
 * @param {string} address - Its address. Replaces the present one if the entry cannot be opened.
 */
export async function returnToEntry(address) {
  try {
    await navigation.traverseTo(openEntry.key).committed;
  } catch {
    // not supported, or the entry does not exist any more
  }
  if (location.hash !== address) history.replaceState(null, "", address);
}

/**
 * The address one level up.
 * @param {string} hash - The present address.
 * @returns {string|null} Null on the start page.
 */
export function parentRoute(hash) {
  const { page, feature, id } = parseRoute(hash);
  if (!page && !feature) return null;
  return id === null ? "" : routeTo(PAGES[page]?.parent ?? page ?? feature.id);
}

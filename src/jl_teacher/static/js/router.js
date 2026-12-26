// Addresses: "" (start page), "#/kanji" (a function), "#/kanji/5" (a session of the function), "#/settings" (a page),
// "#/focus/2" (an item of a page).

import { featureById } from "./features.js";

const PAGES = { settings: { hasItems: false }, focus: { hasItems: true } };

/**
 * Read an address.
 * @param {string} hash - location.hash
 * @returns {{page: string|null, feature: Object|null, id: number|null}} Unknown addresses lead to the start page.
 */
export function parseRoute(hash) {
  const [, name, number] = hash.match(/^#\/([a-z]+)(?:\/(\d+))?$/) ?? [];
  const page = Object.hasOwn(PAGES, name) && (!number || PAGES[name].hasItems) ? name : null;
  const feature = featureById(name);
  return { page, feature, id: (page || feature) && number ? Number(number) : null };
}

/** The address of a function or page, or of one of its sessions or items. */
export const routeTo = (name, id = null) => (id === null ? `#/${name}` : `#/${name}/${id}`);

/** The address one level up, or null on the start page. */
export function parentRoute(hash) {
  const { page, feature, id } = parseRoute(hash);
  if (!page && !feature) return null;
  return id === null ? "" : routeTo(page ?? feature.id);
}

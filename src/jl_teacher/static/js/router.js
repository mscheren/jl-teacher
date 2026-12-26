// Addresses: "" (start page), "#/kanji" (a function), "#/kanji/5" (a session of the function), "#/settings" (a page).

import { featureById } from "./features.js";

const PAGES = ["settings"];

/**
 * Read an address.
 * @param {string} hash - location.hash
 * @returns {{page: string|null, feature: Object|null, id: number|null}} Unknown addresses lead to the start page.
 */
export function parseRoute(hash) {
  const page = PAGES.find((name) => hash === `#/${name}`) ?? null;
  const match = hash.match(/^#\/([a-z]+)(?:\/(\d+))?$/);
  const feature = match ? featureById(match[1]) : null;
  return { page, feature, id: feature && match[2] ? Number(match[2]) : null };
}

/** The address of a function, or of one of its sessions. */
export const routeTo = (featureId, id = null) => (id === null ? `#/${featureId}` : `#/${featureId}/${id}`);

/** The address one level up, or null on the start page. */
export function parentRoute(hash) {
  const { page, feature, id } = parseRoute(hash);
  if (page) return "";
  if (!feature) return null;
  return id === null ? "" : routeTo(feature.id);
}

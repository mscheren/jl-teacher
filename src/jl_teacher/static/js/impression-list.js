// The impressions in the learning focus manager: the waiting ones, and the used ones collapsed.

import { listImpressions } from "./api-impressions.js";
import { $, el, showError } from "./dom.js";
import { actionNodes, controlKey, redraw, statusNode } from "./impression-state.js";
import { isReading, onPhotoChange, readingError, readPhotos } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { t } from "./texts.js";

const isDone = ({ focus: { status } }) => status === "used" || status === "unused";

let loadCount = 0;  // only the answer to the last request is shown

function itemNode(item) {
  const { session: { id, name }, render } = item;
  return el("li", { className: "impression-item" }, [
    render ? el("img", { attrs: { src: render.image_url, alt: "", loading: "lazy" } }) : null,
    el("div", { className: "impression-text" }, [
      el("a", {
        text: name, attrs: { href: routeTo("impression", id), lang: "ja", "data-key": controlKey(id, "open") },
      }),
      statusNode(item),
    ]),
    el("div", { className: "impression-actions" }, actionNodes(item, { onChange: loadList, onDelete: loadList })),
  ]);
}

const listNode = (items) => el("ul", { className: "impression-list" }, items.map(itemNode));

/** Tell screen readers about the reading of the photos. */
function announce(items) {
  const unread = items.filter(({ focus }) => focus.status === "unread").map(({ session }) => session.id);
  const status = $("photo-status");
  const error = unread.map(readingError).find(Boolean)?.message;
  let text = status.textContent ? t("impression.photos_read") : "";
  if (unread.some(isReading)) text = t("impression.reading_photos");
  else if (unread.length > 0) text = error ? t("impression.photo_not_read", { error }) : "";
  if (status.textContent !== text) status.textContent = text;
}

function draw(items) {
  const isOpen = $("impression-list").querySelector("details")?.open ?? false;
  const open = items.filter((item) => !isDone(item));
  const done = items.filter(isDone);
  /** @type {HTMLElement[]} */
  const nodes = [open.length > 0 ? listNode(open) : el("p", { text: t("impression.none") })];
  if (done.length > 0) {
    const details = el("details", {}, [
      el("summary", { text: t("impression.offered", { count: done.length }), attrs: { "data-key": "done" } }),
      listNode(done),
    ]);
    details.open = isOpen;
    nodes.push(details);
  }
  redraw($("impression-list"), nodes, $("impressions-title"));
  announce(items);
}

/**
 * Show the current impressions.
 * @returns {Promise<Object[]|null>} Null if they could not be loaded or a newer request was started.
 */
export async function loadList() {
  loadCount += 1;
  const count = loadCount;
  try {
    const items = await listImpressions();
    if (count !== loadCount) return null;
    draw(items);
    return items;
  } catch (error) {
    if (count === loadCount) showError(error);
    return null;
  }
}

/** Show the impressions and read the photos that were not read yet. */
export async function openList() {
  const items = await loadList();
  readPhotos((items ?? []).filter(({ focus }) => focus.status === "unread").map(({ session }) => session.id));
}

/**
 * Wire up the list.
 * @param {() => boolean} isVisible - Whether the list has to follow the reading of the photos.
 */
export function initList(isVisible) {
  onPhotoChange(() => { if (isVisible()) loadList(); });
}

// Page of one impression: photo, text and note, which can be changed, and its use in the learning focus.

import { getSession } from "./api.js";
import { changeImpression } from "./api-impressions.js";
import { checkLength } from "./composer.js";
import { $, showError } from "./dom.js";
import { draftKey, loadDraft, saveDraft } from "./drafts.js";
import { actionNodes, redraw, statusNode } from "./impression-state.js";
import { limits } from "./limits.js";
import { onPhotoChange } from "./photo-reader.js";
import { routeTo } from "./router.js";
import { languageOf, t } from "./texts.js";

let openId = null;  // null while another page is open
let item = null;  // the shown session, see SessionPayload in web/payloads.py
let loadCount = 0;  // only the answer to the last request is shown

const isUnread = () => item.focus.status === "unread";

const FIELDS = ["text", "note"];
const draftOf = (name, id = openId) => draftKey(`impression-${name}`, id);

/** Keep changes that are not saved. */
function keepDrafts() {
  for (const name of FIELDS) saveDraft(draftOf(name), $(`impression-${name}`).value, item.impression[name]);
}

/** Show a new state. Fields with changes that are not saved keep them. */
function show(changed) {
  const previous = item?.impression;
  item = changed;
  const { session, impression, render } = item;
  $("impression-title").textContent = session.name;
  const image = $("impression-image");
  image.hidden = !render;
  if (render && image.getAttribute("src") !== render.image_url) image.src = render.image_url;
  const content = render?.content ?? "";
  $("impression-content").textContent = content;
  $("impression-content").lang = languageOf(content);
  for (const name of FIELDS) {
    const field = $(`impression-${name}`);
    if (!previous) field.value = loadDraft(draftOf(name), impression[name]);
    else if (field.value === previous[name]) field.value = impression[name];
  }
  keepDrafts();
  const isChanged = FIELDS.some((name) => $(`impression-${name}`).value !== impression[name]);
  if (!previous && isChanged) $("impression-saved").textContent = t("impression.unsaved");
  $("impression-text-field").hidden = isUnread();
  const status = statusNode(item);
  const area = $("impression-state");  // read aloud after every change
  if (!area.firstElementChild?.isEqualNode(status)) redraw(area, [status], $("impression-title"));
  redraw($("impression-actions"), actionNodes(item, {
    onChange: showIfOpen, onDelete: () => { if (session.id === openId) location.hash = routeTo("focus"); },
  }), $("impression-title"));
}

/** Show the answer to a request, unless another page was opened in the meantime. */
function showIfOpen(changed) {
  if (changed.session.id !== openId) return;
  loadCount += 1;  // an answer that is still loading is outdated
  show(changed);
}

async function load() {
  loadCount += 1;
  const count = loadCount;
  const id = openId;
  try {
    const loaded = await getSession(id);
    if (count !== loadCount) return;
    if (!loaded.impression) throw new Error(t("impression.not_found"));
    show(loaded);
    $("impression-area").hidden = false;
  } catch (error) {
    if (count !== loadCount) return;
    showError(error);
    location.replace(routeTo("focus"));
  }
}

async function save() {
  const id = openId;
  const text = $("impression-text").value;
  const note = $("impression-note").value;
  if (!checkLength(text, limits.impression, "composer.long_text")) return;
  if (!checkLength(note, limits.note, "composer.long_note")) return;
  $("impression-save").disabled = true;
  try {
    const changed = await changeImpression(id, isUnread() ? { note } : { text, note });
    for (const [name, sent] of Object.entries({ text, note })) {
      if (loadDraft(draftOf(name, id)) === sent) saveDraft(draftOf(name, id), "");
    }
    if (id !== openId) return;
    if ($("impression-text").value === text) $("impression-text").value = changed.impression.text;
    if ($("impression-note").value === note) $("impression-note").value = changed.impression.note;
    showIfOpen(changed);
    $("impression-saved").textContent = t("settings.saved");
  } catch (error) {
    showError(error);
  } finally {
    $("impression-save").disabled = false;
  }
}

export const impressionPage = {
  title: t("impression.page"),
  init() {
    $("impression-form").addEventListener("submit", (event) => { event.preventDefault(); save(); });
    $("impression-form").addEventListener("input", () => {
      $("impression-saved").textContent = "";
      keepDrafts();
    });
    onPhotoChange(() => { if (openId !== null && item) load(); });
  },
  /** @param {number} id */
  open(id) {
    openId = id;
    item = null;
    $("impression-area").hidden = true;
    $("impression-title").textContent = "";
    $("impression-saved").textContent = "";
    load();
  },
  leave() {
    openId = null;
    loadCount += 1;
  },
  sessionsChanged(ids) {
    if (ids.includes(openId)) load();
  },
};

// App wiring: state, routing, menu, session list and header. What is specific to a function is in its view:
//   init(app)       wire up the static elements, once
//   start(content)  draw the start page of the function, `content` as given to openStart() (optional)
//   draw(data)      draw the open session, `data` as returned by GET /api/sessions/<id>
//   leave()         drop unsent input before another session or function is opened
// Pages that belong to no function (data-page) are drawn by `open(id)`, the id is null without an item. Optional:
//   canLeave()            ask before an input is lost, false keeps the page open
//   leave()               drop unsent input before another address is opened
//   sessionsChanged(ids)  show what a synchronization changed

import * as api from "./api.js";
import { createCaptureBar } from "./capture-bar.js";
import { initChat } from "./chat.js";
import { askConfirm, initConfirm, isAsking } from "./confirm.js";
import { conversationView } from "./conversation-view.js";
import { correctionView } from "./correction-view.js";
import { dictionaryView } from "./dictionary-view.js";
import { $, all, inlineEdit, showError } from "./dom.js";
import { dropDrafts, initDrafts } from "./drafts.js";
import { closeDrawer, initDrawer } from "./drawer.js";
import { focusPage } from "./focus-view.js";
import { fillIcons } from "./icons.js";
import { impressionPage } from "./impression-page.js";
import { kanjiView } from "./kanji-view.js";
import { drawCards, drawMenu } from "./menu.js";
import { initSidebarResize } from "./resize.js";
import { parseRoute, rememberEntry, returnToEntry, routeTo } from "./router.js";
import { finishedRequests, isRunning } from "./running.js";
import { initAlertProblems } from "./settings-alerts.js";
import { initProfileDialog } from "./profile-dialog.js";
import { settingsPage } from "./settings-page.js";
import { setupPage } from "./setup-page.js";
import { initSheet, isSheetOpen } from "./sheet.js";
import { initShell } from "./shell.js";
import { drawSessions } from "./sidebar.js";
import { initSyncState } from "./sync-state.js";
import { languageOf, t } from "./texts.js";
import { initTransfer } from "./transfer.js";
import { onVoiceSetting } from "./voice-setting.js";

const APP_NAME = "JL Teacher";
const views = {
  kanji: kanjiView, correction: correctionView, conversation: conversationView, dictionary: dictionaryView,
};
const pages = { settings: settingsPage, setup: setupPage, focus: focusPage, impression: impressionPage };
const LIST_FAILED = t("session.list_failed");
// page, pageItem: see router.js, feature: see features.js, listFailed: `sessions` is incomplete,
// current: {session, ...}
const state = { page: null, pageItem: null, feature: null, sessions: [], listFailed: false, current: null };

let startBar = null;  // input of an impression on the start page, see capture-bar.js

const currentId = () => state.current?.session.id ?? null;
const currentView = () => views[state.feature?.id] ?? null;

function drawSidebar() {
  const { feature } = state;
  drawMenu(feature?.id ?? null);
  for (const link of all("[data-page-link]")) {
    link.setAttribute("aria-current", link.dataset.pageLink === state.page ? "page" : "false");
  }
  $("new-session").hidden = $("session-list").hidden = feature === null;
  if (feature === null) return;
  $("new-session").textContent = feature.newLabel;
  const hint = state.sessions.length === 0 ? feature.emptyList : null;
  drawSessions(state.sessions, currentId(), state.listFailed ? LIST_FAILED : hint, {
    onOpen: (id) => { closeDrawer(); location.hash = routeTo(feature.id, id); },
    onRename: rename,
    onDelete: remove,
  });
}

function drawTitle() {
  const name = state.current?.session.name ?? state.feature?.title ?? pages[state.page]?.title;
  $("session-title").textContent = state.current?.session.name ?? "";
  $("session-title").lang = languageOf($("session-title").textContent);
  document.title = name ? `${name} - ${APP_NAME}` : APP_NAME;
}

function drawMain() {
  const featureId = state.feature?.id;
  const open = state.current !== null;
  $("start-page").hidden = state.feature !== null || state.page !== null;
  $("session-view").hidden = !open;
  for (const section of all("[data-start]")) {
    section.hidden = open || section.dataset.start !== featureId;
  }
  for (const section of all("[data-page]")) section.hidden = section.dataset.page !== state.page;
  for (const section of all("[data-features]")) {
    section.hidden = !section.dataset.features.split(" ").includes(featureId);
  }
  drawTitle();
  pages[state.page]?.open(state.pageItem);
  if (open) currentView().draw(state.current);
  else drawStart();
}

/** Show the beginning of the next page. Before it is drawn, because some views then scroll to their newest content. */
function scrollToTop() {
  document.querySelector(".main").scrollTop = 0;
}

/** Order of the list as in the API: most recently changed first. */
function compareSessions(a, b) {
  if (a.updated_at === b.updated_at) return b.id - a.id;
  return a.updated_at < b.updated_at ? 1 : -1;
}

/** Take over the changed name and time of a session in the list and the header. */
function updateSession(session) {
  state.sessions = state.sessions.map((item) => (item.id === session.id ? session : item)).sort(compareSessions);
  if (currentId() === session.id) {
    state.current.session = session;
    drawTitle();
  }
  drawSidebar();
}

/** Show `data` as the content of the open session. */
function show(data) {
  state.current = data;
  drawMain();
}

/** Take over the new content of a session. It is only shown if the session is open, then the result is true. */
function update(data) {
  const isOpen = currentId() === data.session.id;
  if (isOpen) show(data);
  updateSession(data.session);
  return isOpen;
}

/** Create a session of the open function and open it. Returns false if another address was opened in the meantime. */
async function openNew() {
  const { hash } = location;
  const { feature } = state;
  const data = await api.createSession(feature.id);
  if (location.hash !== hash) return false;
  currentView().leave();
  state.sessions.unshift(data.session);
  scrollToTop();
  show(data);
  location.hash = routeTo(feature.id, data.session.id);
  drawSidebar();
  return true;
}

let startContent = null;  // for the start page that is being opened: {id, content}

function drawStart() {
  const content = startContent?.content;
  startContent = null;
  currentView()?.start?.(content);
}

/** Open the start page of a function, or draw it again if it is open. Its view gets the content for `start`. */
function openStart(id, content) {
  startContent = { id, content };
  if (location.hash !== routeTo(id)) location.hash = routeTo(id);
  else if (state.feature?.id === id && !state.current) drawStart();  // otherwise it is being loaded
}

let opening = false;  // a new session is being created

/** The id of the session that takes an input: the open one or a new one. Null if none could be opened. */
async function openForInput() {
  if (state.current) return currentId();
  if (opening) return null;
  opening = true;
  try {
    return (await openNew()) ? currentId() : null;
  } catch (error) {
    showError(error);
    return null;
  } finally {
    opening = false;
  }
}

async function loadSession(feature, id) {
  let data = null;
  let count = null;
  while (count !== finishedRequests()) {
    count = finishedRequests();
    data = await api.getSession(id);
  }
  if (data.session.kind !== feature.id) throw new Error(t("error.no_session"));
  return data;
}

let routeCount = 0;
let isReturning = false;  // to the page that the user did not want to leave

async function openRoute() {
  routeCount += 1;
  const count = routeCount;
  const { page, feature, id } = parseRoute(location.hash);
  if (id !== null || feature?.id !== startContent?.id) startContent = null;  // another page was opened
  const opened = pages[state.page];
  if (opened?.canLeave) {
    if (isReturning || page === state.page) return;
    if (!(await opened.canLeave())) {
      isReturning = true;
      await returnToEntry(routeTo(state.page));
      isReturning = false;
      return;
    }
    if (count !== routeCount) return;
  }
  if (feature === null && page === null && location.hash) history.replaceState(null, "", location.pathname);
  if (id !== null && id === currentId() && feature === state.feature) return;  // opened by openNew()
  const loadList = feature !== state.feature || state.listFailed;
  let sessions = [];
  let listFailed = feature !== null && loadList;  // until it is loaded
  let current = null;
  try {
    if (listFailed) sessions = await api.listSessions(feature.id);
    listFailed = false;
    if (feature && id !== null) current = await loadSession(feature, id);
  } catch (error) {
    if (count !== routeCount) return;
    showError(error);
    history.replaceState(null, "", routeTo(feature.id));
  }
  if (count !== routeCount) return;  // another address was opened while loading
  currentView()?.leave();
  pages[state.page]?.leave?.();
  startBar.cancel();
  state.page = page;
  state.pageItem = page ? id : null;
  state.feature = feature;
  state.current = current;
  if (loadList) state.sessions = sessions;
  state.listFailed = listFailed;
  rememberEntry();
  scrollToTop();
  drawMain();
  drawSidebar();
}

/** Load the list of the open function again, if one is open. */
async function reloadList() {
  const { feature } = state;
  if (feature === null) return;
  try {
    const sessions = await api.listSessions(feature.id);
    if (state.feature !== feature) return;
    state.sessions = sessions;
    state.listFailed = false;
    drawSidebar();
  } catch (error) {
    showError(error);
  }
}

/** True while a new drawing would disturb the user: an input that it would remove, unless it is hidden, or a dialog. */
function isInUse() {
  const inputs = /** @type {NodeListOf<HTMLInputElement>} */ (all("textarea, input[type='text']", $("session-view")));
  const isFilled = (input) => input.value !== "" && !input.closest("[hidden]");
  return isRunning(currentId()) || isSheetOpen() || isAsking() || Array.from(inputs).some(isFilled) ||
    all(".attachment, .recording-time:not([hidden])", $("session-view")).length > 0;
}

let isOutdated = false;  // the open session was changed by a synchronization, but is in use

/** Show the open session again after a synchronization changed it. */
async function reloadCurrent() {
  const { feature, current } = state;
  isOutdated = current !== null && isInUse();
  if (current === null || isOutdated) return;
  if (!state.sessions.some(({ id }) => id === current.session.id)) {
    showError(t("session.deleted_elsewhere"));
    location.hash = routeTo(feature.id);
    return;
  }
  try {
    const data = await loadSession(feature, current.session.id);
    if (state.current !== current) return;
    isOutdated = isInUse();
    if (!isOutdated) show(data);
  } catch {
    isOutdated = true;  // the next attempt may work
  }
}

/** Take over what a synchronization changed. @param {number[]} ids - Changed or deleted sessions. */
async function sessionsChanged(ids) {
  pages[state.page]?.sessionsChanged?.(ids);
  await reloadList();
  if (ids.includes(currentId())) reloadCurrent();
}

async function rename(id, name) {
  try {
    updateSession(await api.renameSession(id, name));
  } catch (error) {
    showError(error);
  }
}

async function remove(session) {
  if (!(await askConfirm(state.feature.deleteQuestion(session.name), t("action.delete")))) return;
  try {
    await api.deleteSession(session.id);
    dropDrafts(session.id);
    state.sessions = state.sessions.filter((item) => item.id !== session.id);
    if (currentId() === session.id) location.hash = routeTo(state.feature.id);
    drawSidebar();
  } catch (error) {
    showError(error);
  }
}

function initHeader() {
  const renameCurrent = async () => {
    const { id, name } = state.current.session;
    const value = await inlineEdit($("session-title"), name);
    if (value && value !== name) rename(id, value);
  };
  $("rename-session").addEventListener("click", renameCurrent);
  $("session-title").addEventListener("dblclick", renameCurrent);
}

function init() {
  initDrafts();
  fillIcons();
  drawCards();
  onVoiceSetting(drawCards);
  $("new-session").addEventListener("click", () => {
    closeDrawer();
    openNew().catch((error) => showError(error));
  });
  initHeader();
  // Dropping outside a drop target must not open the file in the browser tab
  window.addEventListener("dragover", (event) => event.preventDefault());
  window.addEventListener("drop", (event) => event.preventDefault());
  initConfirm();  // before openRoute, so that a question is closed before the page is drawn
  window.addEventListener("hashchange", openRoute);
  const app = {
    current: () => state.current, currentId, isActive: (id) => state.feature?.id === id, openForInput, openStart,
    update, updateSession,
  };
  initChat(app);
  for (const view of Object.values(views)) view.init(app);
  focusPage.init();
  impressionPage.init();
  setupPage.init();
  startBar = createCaptureBar($("start-capture"), $("start-impressions"), focusPage.sessionsChanged);
  initAlertProblems();
  initSidebarResize();
  initDrawer();
  initSheet();
  initProfileDialog();
  initTransfer(reloadList);
  initSyncState(sessionsChanged);
  setInterval(() => { if (isOutdated) reloadCurrent(); }, 5000);
  initShell();
  if (document.body.hasAttribute("data-needs-setup") && !location.hash) history.replaceState(null, "", "#/setup");
  openRoute();
}

init();

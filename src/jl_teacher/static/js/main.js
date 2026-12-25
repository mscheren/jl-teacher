// App wiring: state, routing, menu, session list and header. What is specific to a function is in its view:
//   init(app)   wire up the static elements, once
//   start()     draw the start page of the function (optional)
//   draw(data)  draw the open session, `data` as returned by GET /api/sessions/<id>
//   leave()     drop unsent input before another session or function is opened

import * as api from "./api.js";
import { initBack } from "./back.js";
import { initChat } from "./chat.js";
import { correctionView } from "./correction-view.js";
import { inlineEdit, showError } from "./dom.js";
import { closeDrawer, initDrawer } from "./drawer.js";
import { fillIcons } from "./icons.js";
import { kanjiView } from "./kanji-view.js";
import { drawCards, drawMenu } from "./menu.js";
import { initSidebarResize } from "./resize.js";
import { parseRoute, routeTo } from "./router.js";
import { initSheet } from "./sheet.js";
import { drawSessions } from "./sidebar.js";

const APP_NAME = "JL Teacher";
const $ = (id) => document.getElementById(id);
const views = { kanji: kanjiView, correction: correctionView };
const isAvailable = (featureId) => featureId in views;
const state = { feature: null, sessions: [], current: null };  // feature: see features.js, current: {session, ...}

const currentId = () => state.current?.session.id ?? null;
const currentView = () => views[state.feature?.id] ?? null;

function drawSidebar() {
  const { feature } = state;
  drawMenu(feature?.id ?? null, isAvailable);
  $("new-session").hidden = $("session-list").hidden = feature === null;
  if (feature === null) return;
  $("new-session").textContent = feature.newLabel;
  drawSessions(state.sessions, currentId(), feature.emptyList, {
    onOpen: (id) => { closeDrawer(); location.hash = routeTo(feature.id, id); },
    onRename: rename,
    onDelete: remove,
  });
}

function drawTitle() {
  const name = state.current?.session.name ?? state.feature?.title;
  $("session-title").textContent = state.current?.session.name ?? "";
  document.title = name ? `${name} - ${APP_NAME}` : APP_NAME;
}

function drawMain() {
  const featureId = state.feature?.id;
  const open = state.current !== null;
  $("start-page").hidden = state.feature !== null;
  $("session-view").hidden = !open;
  for (const section of document.querySelectorAll("[data-start]")) {
    section.hidden = open || section.dataset.start !== featureId;
  }
  for (const section of document.querySelectorAll("[data-features]")) {
    section.hidden = !section.dataset.features.split(" ").includes(featureId);
  }
  drawTitle();
  if (open) currentView().draw(state.current);
  else currentView()?.start?.();
}

/** Replace a session in the list and the header (after a rename or name inference). */
function updateSession(session) {
  state.sessions = state.sessions.map((item) => (item.id === session.id ? session : item));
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

/** Create a session of the open function and open it. Returns false if another address was opened in the meantime. */
async function openNew() {
  const { hash } = location;
  const { feature } = state;
  const data = await api.createSession(feature.id);
  if (location.hash !== hash) return false;
  currentView().leave();
  state.sessions.unshift(data.session);
  show(data);
  location.hash = routeTo(feature.id, data.session.id);
  drawSidebar();
  return true;
}

async function loadSession(feature, id) {
  const data = await api.getSession(id);
  if (data.session.kind !== feature.id) throw new Error("Session not found.");
  return data;
}

let routeCount = 0;

async function openRoute() {
  routeCount += 1;
  const count = routeCount;
  const route = parseRoute(location.hash);
  const feature = route.feature && isAvailable(route.feature.id) ? route.feature : null;
  if (feature === null && location.hash) history.replaceState(null, "", location.pathname);
  if (route.id !== null && route.id === currentId() && feature === state.feature) return;  // opened by openNew()
  const changed = feature !== state.feature;
  let sessions = [];
  let current = null;
  try {
    if (feature && changed) sessions = await api.listSessions(feature.id);
    if (feature && route.id !== null) current = await loadSession(feature, route.id);
  } catch (error) {
    if (count !== routeCount) return;
    showError(error.message);
    history.replaceState(null, "", routeTo(feature.id));
  }
  if (count !== routeCount) return;  // another address was opened while loading
  currentView()?.leave();
  state.feature = feature;
  state.current = current;
  if (changed) state.sessions = sessions;
  drawMain();
  drawSidebar();
}

async function rename(id, name) {
  try {
    updateSession(await api.renameSession(id, name));
  } catch (error) {
    showError(error.message);
  }
}

async function remove(session) {
  if (!confirm(state.feature.deleteQuestion(session.name))) return;
  try {
    await api.deleteSession(session.id);
    state.sessions = state.sessions.filter((item) => item.id !== session.id);
    if (currentId() === session.id) location.hash = routeTo(state.feature.id);
    drawSidebar();
  } catch (error) {
    showError(error.message);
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
  fillIcons();
  drawCards(isAvailable);
  $("new-session").addEventListener("click", () => {
    closeDrawer();
    openNew().catch((error) => showError(error.message));
  });
  initHeader();
  // Dropping outside a drop target must not open the file in the browser tab
  window.addEventListener("dragover", (event) => event.preventDefault());
  window.addEventListener("drop", (event) => event.preventDefault());
  window.addEventListener("hashchange", openRoute);
  initChat(currentId, updateSession);
  const app = {
    current: () => state.current, currentId, isActive: (id) => state.feature?.id === id, openNew, show, updateSession,
  };
  for (const view of Object.values(views)) view.init(app);
  initSidebarResize();
  initDrawer();
  initSheet();
  initBack();
  openRoute();
}

init();

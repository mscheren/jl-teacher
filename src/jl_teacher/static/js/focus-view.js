// Page of the learning focus: input and list of the impressions, the latest report, "Create now" and the history.
// The address of a report shows only the report and the history.

import * as api from "./api.js";
import { createCaptureBar } from "./capture-bar.js";
import { $, all, el, errorContent, loadingNode, showError } from "./dom.js";
import { initFocusHint, markSeen } from "./focus-hint.js";
import { helpNode } from "./help.js";
import { initList, loadList, openList } from "./impression-list.js";
import { routeTo } from "./router.js";
import { createRequests } from "./running.js";
import { LOCALE, languageOf, t } from "./texts.js";

const PAGE = "focus";
const TIME = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "short" });

// What the user can say about a point, by state
const ASSESSMENTS = { known: t("focus.known"), dismissed: t("focus.dismissed"), wrong: t("focus.wrong") };

let data = null;  // the shown FocusPayload of web/focus.py
let bar = null;  // see capture-bar.js
let openCount = 0;  // an answer is only shown if nothing else was opened or created in the meantime

const isOpen = () => !$("focus-page").hidden;
const isManager = () => isOpen() && !$("impressions").hidden;
const requests = createRequests({ currentId: () => (isOpen() ? PAGE : null) }, draw);

function statusText({ status, days }) {
  if (status === "unchanged") return t("focus.unchanged");
  return status === "no_sessions" ? t("focus.no_sessions", { count: days }) : "";
}

/** A time of the API (UTC) in the time zone of the browser. */
const localTime = (value) => TIME.format(new Date(`${value.replace(" ", "T")}Z`));

function sourceNode({ id, kind, name }) {
  if (kind === null) return el("li", { text: t("focus.deleted_session") });
  return el("li", {}, [el("a", { text: name, attrs: { href: routeTo(kind, id), lang: languageOf(name) } })]);
}

/** Draw again, but keep the closed points and the solutions visible that the user has opened. */
function redraw() {
  const area = $("focus-area");
  const keyOf = (details) => details.closest("[data-point]")?.dataset.point ?? details.className;
  const opened = new Set([...all("details[open]", area)].map(keyOf));
  draw();
  for (const details of all("details", area)) {
    if (opened.has(keyOf(details))) details.setAttribute("open", "");
  }
}

/** Store what the user says about a point and draw it in its new place. */
async function assess({ uid }, state) {
  const count = openCount;
  try {
    const answer = await api.setPointState(data.report.id, uid, state);
    if (count !== openCount) return;
    data = { ...answer, reports: data.reports };
    redraw();
    const point = $("focus-area").querySelector(`[data-point="${uid}"]`);
    (point?.closest("details:not([open])")?.querySelector("summary") ?? point?.querySelector("button"))?.focus();
  } catch (error) {
    showError(error);
  }
}

const stateButton = (point, state, text, attrs = {}) => el("button", {
  className: "button small", text, attrs: { type: "button", ...attrs }, on: { click: () => assess(point, state) },
});

/** Older reports have points that cannot be assessed. */
function stateButtons(point) {
  return !point.uid ? null : el("div", {
    className: "focus-actions", attrs: { role: "group", "aria-label": t("focus.assess", { topic: point.topic }) },
  }, Object.entries(ASSESSMENTS).map(([state, text]) => stateButton(point, state, text)));
}

function pointNode(point, sources) {
  const { uid, topic, reason, example, exercise, solution, sessions } = point;
  return el("li", { attrs: uid ? { "data-point": uid } : {} }, [
    el("h3", { text: topic, attrs: { lang: languageOf(topic) } }),
    reason ? el("p", { text: reason, attrs: { lang: languageOf(reason) } }) : null,
    example ? el("p", { className: "focus-example", text: example, attrs: { lang: "ja" } }) : null,
    exercise ? el("p", {}, [
      el("strong", { text: t("focus.exercise") }), " ",
      el("span", { text: exercise, attrs: { lang: languageOf(exercise) } }),
    ]) : null,
    helpNode(t("focus.solution"), solution, false),
    sessions.length ? el("ul", { className: "focus-sources", attrs: { "aria-label": t("focus.sessions") } },
      sources.filter(({ id }) => sessions.includes(id)).map(sourceNode)) : null,
    stateButtons(point),
  ]);
}

/** The points that the user has closed, without their exercises. */
function closedNode(points, states) {
  return el("details", { className: "focus-closed" }, [
    el("summary", { text: t("focus.closed", { count: points.length }) }),
    el("ul", {}, points.map((point) => el("li", { attrs: { "data-point": point.uid } }, [
      el("span", { text: point.topic, attrs: { id: `closed-${point.uid}`, lang: languageOf(point.topic) } }),
      el("span", { className: "hint", text: ASSESSMENTS[states[point.uid]] }),
      stateButton(point, "open", t("focus.reopen"), { "aria-describedby": `closed-${point.uid}` }),
    ]))),
  ]);
}

function reportNode({ title, created_at: time, result: { points, problem } }, sources, states) {
  const isClosed = ({ uid }) => (states[uid] ?? "open") !== "open";
  const closed = points.filter(isClosed);
  return el("article", { className: "card focus-report" }, [
    el("h2", { text: title, attrs: { lang: languageOf(title) } }),
    el("p", { className: "hint", text: localTime(time) }),
    problem ? el("p", { className: "hint", text: t("focus.without_model", { problem }) }) : null,
    closed.length === points.length ? el("p", { text: t("focus.all_closed") }) : el("ol", {},
      points.filter((point) => !isClosed(point)).map((point) => pointNode(point, sources))),
    closed.length > 0 ? closedNode(closed, states) : null,
  ]);
}

function historyNode({ reports, report }) {
  return el("nav", { className: "focus-history", attrs: { "aria-label": t("focus.earlier") } }, [
    el("h2", { text: t("menu.history") }),
    el("ul", {}, reports.map(({ id, title, created_at: time }) => el("li", {}, [
      el("a", { text: title, attrs: {
        href: routeTo(PAGE, id), lang: languageOf(title), "aria-current": id === report.id ? "page" : "false",
      } }),
      el("span", { className: "hint", text: localTime(time) }),
    ]))),
  ]);
}

function draw() {
  const isRunning = requests.running(PAGE) !== undefined;
  const failure = requests.takeFailure(PAGE);
  if (failure) $("focus-status").replaceChildren(...(failure.message ? errorContent(failure) : [t("error.cancelled")]));
  $("focus-create").hidden = isRunning;
  $("focus-hint").textContent = data
    ? t("focus.privacy", { count: data.days }) : "";
  /** @type {(HTMLElement|null)[]} */
  const nodes = [isRunning ? loadingNode(t("focus.reading"), requests.cancel) : null];
  if (data?.report) nodes.push(reportNode(data.report, data.sources, data.states));
  else if (data && !isRunning) nodes.push(el("p", { text: t("focus.none") }));
  if (data?.reports.length > 1) nodes.push(historyNode(data));
  if (data?.report && data.report.id === data.reports[0].id) markSeen(data.report);
  $("focus-area").replaceChildren(...nodes.filter((node) => node !== null));
}

/** The input bar, the impressions and "Create now" are not shown beside a single report. */
function showManager(isShown) {
  $("impressions").hidden = $("focus-new").hidden = !isShown;
}

async function create() {
  $("focus-status").textContent = "";
  const answer = await requests.run(PAGE, true, api.createFocus);
  if (!answer || !isOpen()) return;
  openCount += 1;
  data = answer;
  history.replaceState(null, "", routeTo(PAGE));
  $("focus-status").textContent = statusText(answer);
  showManager(true);
  draw();
  loadList();
}

/** Load a report. @param {number|null} id - Null for the latest one. */
async function show(id) {
  openCount += 1;
  const count = openCount;
  data = null;
  $("focus-status").textContent = "";
  draw();
  try {
    const loaded = await api.getFocus(id);
    if (count !== openCount) return;
    data = loaded;
    draw();
  } catch (error) {
    if (count !== openCount) return;
    showError(error);
    if (id !== null) location.replace(routeTo(PAGE));
  }
}

export const focusPage = {
  title: t("focus.title"),
  init() {
    $("focus-create").addEventListener("click", create);
    bar = createCaptureBar($("capture-bar"), $("impressions"), loadList);
    initList(isManager);
    initFocusHint(() => {
      if (isOpen() && location.hash === routeTo(PAGE) && !requests.running(PAGE)) {
        show(null);
        loadList();
      }
    });
  },
  /** @param {number|null} id - A report, null for the latest one. */
  open(id) {
    showManager(id === null);
    if (id === null) openList();
    show(id);
  },
  leave: () => bar.cancel(),
  sessionsChanged() {
    if (isManager()) loadList();
  },
};

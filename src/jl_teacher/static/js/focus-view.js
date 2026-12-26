// Page of the learning focus: the latest or a chosen report, "Create now" and the history.

import * as api from "./api.js";
import { $, el, loadingNode, showError } from "./dom.js";
import { initFocusHint, markSeen } from "./focus-hint.js";
import { routeTo } from "./router.js";
import { createRequests } from "./running.js";

const PAGE = "focus";
const TIME = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

let data = null;  // the shown FocusPayload of web/focus.py
let openCount = 0;  // an answer is only shown if nothing else was opened or created in the meantime

const isOpen = () => !$("focus-page").hidden;
const requests = createRequests({ currentId: () => (isOpen() ? PAGE : null) }, draw);

const period = (days) => (days === 1 ? "the last day" : `the last ${days} days`);

function statusText({ status, days }) {
  if (status === "unchanged") return "There is nothing new since this focus.";
  return status === "no_sessions" ? `There are no sessions from ${period(days)}.` : "";
}

/** A time of the API (UTC) in the time zone of the browser. */
const localTime = (value) => TIME.format(new Date(`${value.replace(" ", "T")}Z`));

function sourceNode({ id, kind, name }) {
  if (kind === null) return el("li", { text: "Deleted session" });
  return el("li", {}, [el("a", { text: name, attrs: { href: routeTo(kind, id) } })]);
}

function pointNode({ topic, reason, example, exercise, sessions }, sources) {
  return el("li", {}, [
    el("h3", { text: topic }),
    reason ? el("p", { text: reason }) : null,
    example ? el("p", { className: "focus-example", text: example, attrs: { lang: "ja" } }) : null,
    exercise ? el("p", {}, [el("strong", { text: "Exercise: " }), exercise]) : null,
    sessions.length ? el("ul", { className: "focus-sources", attrs: { "aria-label": "Sessions" } },
      sources.filter(({ id }) => sessions.includes(id)).map(sourceNode)) : null,
  ]);
}

function reportNode({ title, created_at: time, result: { points, problem } }, sources) {
  return el("article", { className: "card focus-report" }, [
    el("h2", { text: title }),
    el("p", { className: "hint", text: localTime(time) }),
    problem ? el("p", { className: "hint", text: `Created without the language model: ${problem}` }) : null,
    el("ol", {}, points.map((point) => pointNode(point, sources))),
  ]);
}

function historyNode({ reports, report }) {
  return el("nav", { className: "focus-history", attrs: { "aria-label": "Earlier learning focus" } }, [
    el("h2", { text: "History" }),
    el("ul", {}, reports.map(({ id, title, created_at: time }) => el("li", {}, [
      el("a", { text: title, attrs: { href: routeTo(PAGE, id), "aria-current": id === report.id ? "page" : "false" } }),
      el("span", { className: "hint", text: localTime(time) }),
    ]))),
  ]);
}

function draw() {
  const isRunning = requests.running(PAGE) !== undefined;
  const failure = requests.takeFailure(PAGE);
  if (failure) $("focus-status").textContent = failure.message || "The request was cancelled.";
  $("focus-create").hidden = isRunning;
  $("focus-hint").textContent = data
    ? `Sends excerpts of your sessions from ${period(data.days)} to the provider of the language model.` : "";
  /** @type {(HTMLElement|null)[]} */
  const nodes = [isRunning ? loadingNode("Reading your sessions...", requests.cancel) : null];
  if (data?.report) nodes.push(reportNode(data.report, data.sources));
  else if (data && !isRunning) nodes.push(el("p", { text: "No learning focus yet." }));
  if (data?.reports.length > 1) nodes.push(historyNode(data));
  if (data?.report && data.report.id === data.reports[0].id) markSeen(data.report);
  $("focus-area").replaceChildren(...nodes.filter((node) => node !== null));
}

async function create() {
  $("focus-status").textContent = "";
  const answer = await requests.run(PAGE, true, api.createFocus);
  if (!answer || !isOpen()) return;
  openCount += 1;
  data = answer;
  history.replaceState(null, "", routeTo(PAGE));
  $("focus-status").textContent = statusText(answer);
  draw();
}

export const focusPage = {
  title: "Learning Focus",
  init() {
    $("focus-create").addEventListener("click", create);
    initFocusHint(() => {
      if (isOpen() && location.hash === routeTo(PAGE) && !requests.running(PAGE)) focusPage.open(null);
    });
  },
  /** @param {number|null} id - A report, null for the latest one. */
  async open(id) {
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
      showError(error.message);
      if (id !== null) location.replace(routeTo(PAGE));
    }
  },
};

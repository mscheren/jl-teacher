// Fields for the learning focus and its schedule on the settings page.

import { el } from "./dom.js";
import { checkbox, checkboxGroup, field, textInput } from "./form.js";
import { alertProblems } from "./settings-alerts.js";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((name, index) => [String(index), name]);
const KINDS = [
  ["kanji", "Kanji Renderer"], ["correction", "Text Correction"], ["conversation", "Conversation Partner"],
];
const MAX_ALERTS = 10;  // see ReminderSettings in settings_store.py
const QUESTION = "The app then sends excerpts of your sessions to the provider of the language model by itself. " +
  "Every run costs one request. Switch this on?";

const timeInput = (name, value) => textInput(name, value, "", { type: "time", required: "" });
const numberInput = (name, value, max) => textInput(name, String(value), "", { type: "number", min: 1, max });

/** The alert times with buttons to add and remove one. */
function alertFields(times) {
  const root = el("div", { className: "alert-times" });
  const values = () => Array.from(root.querySelectorAll("input"), (input) => input.value);
  const button = (text, label, onClick) => el("button", {
    className: "button", text, attrs: { type: "button", "aria-label": label }, on: { click: onClick },
  });
  const draw = (items) => {
    root.replaceChildren(...items.map((time, index) => el("div", { className: "alert-time" }, [
      field(items.length > 1 ? `Alert ${index + 1}` : "Alert", timeInput(`reminders.alert_times.${index}`, time)),
      items.length > 1 ? button("Remove", `Remove alert ${index + 1}`, () => {
        draw(values().filter((_, position) => position !== index));
        root.querySelector("input").focus();
      }) : null,
    ])));
    if (items.length < MAX_ALERTS) {
      root.append(button("Add alert", "Add alert", () => {
        draw([...values(), ""]);
        [...root.querySelectorAll("input")].at(-1).focus();
      }));
    }
  };
  draw(times);
  return root;
}

function scheduleFields(reminders, hasAlerts) {
  return el("div", { className: "settings-provider" }, [
    field("Time of the summary", timeInput("reminders.summary_time", reminders.summary_time), hasAlerts
      ? "Needs a network connection. It can be up to one hour late."
      : "The summary is created when the app is started after this time."),
    hasAlerts ? alertFields(reminders.alert_times) : null,
    checkboxGroup("Weekdays", "reminders.weekdays", WEEKDAYS, reminders.weekdays.map(String)),
    hasAlerts && reminders.is_on ? alertProblems() : null,
  ]);
}

function detailFields(focus, reminders, hasAlerts, isOpen) {
  const goal = el("textarea", { attrs: { name: "focus.goal", rows: 2, maxlength: 500 } });
  goal.value = focus.goal;
  return el("details", { attrs: isOpen ? { open: "" } : {} }, [
    el("summary", { text: "Details of the summary" }),
    el("div", { className: "settings-provider" }, [
      field("Period in days", numberInput("focus.days", focus.days, 90)),
      field("Sessions at most", numberInput("focus.max_sessions", focus.max_sessions, 50)),
      field("Number of points", numberInput("focus.points", focus.points, 10)),
      checkboxGroup("Functions", "focus.kinds", KINDS, focus.kinds),
      field("Language of the summary", textInput("focus.language", focus.language)),
      field("Your learning goal", goal,
        "For example an exam or a topic. It takes precedence in the choice of the points."),
      checkbox("reminders.skip_unchanged", "Skip without new sessions", reminders.skip_unchanged),
      hasAlerts ? checkbox("reminders.show_text", "Show the text on the lock screen", reminders.show_text) : null,
      hasAlerts ? checkbox("reminders.is_exact", "Punctual alerts", reminders.is_exact,
        "Otherwise an alert can be up to one hour late, in battery saver mode even later.") : null,
    ]),
  ]);
}

/**
 * The section for the learning focus.
 * @param {Object} state - See SettingsState in services/settings_state.py.
 * @param {boolean} isOpen - Show the details.
 */
export function focusFields({ focus, reminders, has_alerts: hasAlerts }, isOpen) {
  const toggle = checkbox("reminders.is_on", "Create a summary automatically", reminders.is_on);
  const input = toggle.querySelector("input");
  const schedule = scheduleFields(reminders, hasAlerts);
  schedule.hidden = !reminders.is_on;
  input.addEventListener("change", () => {
    if (input.checked && !confirm(QUESTION)) input.checked = false;
    schedule.hidden = !input.checked;
  });
  return el("fieldset", { className: "settings-section" }, [
    el("legend", { text: "Learning focus" }), toggle, schedule, detailFields(focus, reminders, hasAlerts, isOpen),
  ]);
}

/** The values of the section as in the API. The ones that this device does not show are kept. */
export function readFocus(form, { reminders, has_alerts: hasAlerts }) {
  const input = (name) => form.elements.namedItem(name);
  const text = (name) => input(name).value.trim();
  const isChecked = (name) => input(name).checked;
  const checked = (name) => Array.from(form.querySelectorAll(`[name="${name}"]:checked`), ({ value }) => value);
  const alerts = Array.from(form.querySelectorAll("[name^='reminders.alert_times.']"), ({ value }) => value);
  return {
    focus: {
      days: text("focus.days"), max_sessions: text("focus.max_sessions"), points: text("focus.points"),
      kinds: checked("focus.kinds"), language: text("focus.language"), goal: text("focus.goal"),
    },
    reminders: {
      ...reminders,
      is_on: isChecked("reminders.is_on"),
      summary_time: text("reminders.summary_time"),
      weekdays: checked("reminders.weekdays").map(Number),
      skip_unchanged: isChecked("reminders.skip_unchanged"),
      ...(hasAlerts ? {
        alert_times: alerts, show_text: isChecked("reminders.show_text"), is_exact: isChecked("reminders.is_exact"),
      } : {}),
    },
  };
}

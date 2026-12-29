// Fields for the learning focus and its schedule on the settings page.

import { askConfirm } from "./confirm.js";
import { el } from "./dom.js";
import { FEATURES } from "./features.js";
import { checkbox, checkboxGroup, field, textInput } from "./form.js";
import { alertProblems } from "./settings-alerts.js";
import { LOCALE, t } from "./texts.js";

const WEEKDAY = new Intl.DateTimeFormat(LOCALE, { weekday: "short", timeZone: "UTC" });
const MONDAY = 1;  // 1 January 2024
const WEEKDAYS = Array.from({ length: 7 }, (_, index) => [
  String(index), WEEKDAY.format(Date.UTC(2024, 0, MONDAY + index)),
]);
const KINDS = FEATURES.map(({ id, title }) => [id, title]);
const MAX_ALERTS = 10;  // see ReminderSettings in settings_store.py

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
      field(items.length > 1 ? t("reminder.alert_number", { number: index + 1 }) : t("reminder.alert"),
        timeInput(`reminders.alert_times.${index}`, time)),
      items.length > 1 ? button(t("reminder.remove"), t("reminder.remove_number", { number: index + 1 }), () => {
        draw(values().filter((_, position) => position !== index));
        root.querySelector("input").focus();
      }) : null,
    ])));
    if (items.length < MAX_ALERTS) {
      root.append(button(t("reminder.add"), t("reminder.add"), () => {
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
    field(t("reminder.time"), timeInput("reminders.summary_time", reminders.summary_time), hasAlerts
      ? t("reminder.time_hint_phone")
      : t("reminder.time_hint_desktop")),
    hasAlerts ? alertFields(reminders.alert_times) : null,
    checkboxGroup(t("reminder.weekdays"), "reminders.weekdays", WEEKDAYS, reminders.weekdays.map(String)),
    hasAlerts && reminders.is_on ? alertProblems() : null,
  ]);
}

function detailFields(focus, reminders, hasAlerts, isOpen) {
  const goal = el("textarea", { attrs: { name: "focus.goal", rows: 2, maxlength: 500 } });
  goal.value = focus.goal;
  return el("details", { attrs: isOpen ? { open: "" } : {} }, [
    el("summary", { text: t("reminder.details") }),
    el("div", { className: "settings-provider" }, [
      field(t("focus.days_label"), numberInput("focus.days", focus.days, 90)),
      field(t("focus.max_sessions_label"), numberInput("focus.max_sessions", focus.max_sessions, 50)),
      field(t("focus.points_label"), numberInput("focus.points", focus.points, 10)),
      checkboxGroup(t("focus.functions"), "focus.kinds", KINDS, focus.kinds),
      field(t("focus.goal_label"), goal, t("focus.goal_hint")),
      checkbox("reminders.skip_unchanged", t("reminder.skip"), reminders.skip_unchanged),
      hasAlerts ? checkbox("reminders.show_text", t("reminder.show_text"), reminders.show_text) : null,
      hasAlerts ? checkbox("reminders.is_exact", t("reminder.exact"), reminders.is_exact,
        t("reminder.exact_hint")) : null,
    ]),
  ]);
}

/**
 * The section for the learning focus.
 * @param {Object} state - See SettingsState in services/settings_state.py.
 * @param {boolean} isOpen - Show the details.
 * @returns {HTMLElement} The section.
 */
export function focusFields({ focus, reminders, has_alerts: hasAlerts }, isOpen) {
  const toggle = checkbox("reminders.is_on", t("reminder.is_on"), reminders.is_on);
  const input = toggle.querySelector("input");
  const schedule = scheduleFields(reminders, hasAlerts);
  schedule.hidden = !reminders.is_on;
  input.addEventListener("change", async () => {
    if (input.checked && !(await askConfirm(t("reminder.question"), t("action.switch_on")))) input.checked = false;
    schedule.hidden = !input.checked;
  });
  return el("fieldset", { className: "settings-section" }, [
    el("legend", { text: t("settings.function_focus") }), toggle, schedule,
    detailFields(focus, reminders, hasAlerts, isOpen),
  ]);
}

/**
 * The values of the section as in the API. The ones that this device does not show are kept.
 * @param {Object} form - The form element.
 * @param {Object} state - The present SettingsState.
 * @returns {Object} The sections `focus` and `reminders` of SettingsUpdate.
 */
export function readFocus(form, { reminders, has_alerts: hasAlerts }) {
  const input = (name) => form.elements.namedItem(name);
  const text = (name) => input(name).value.trim();
  const isChecked = (name) => input(name).checked;
  const checked = (name) => Array.from(form.querySelectorAll(`[name="${name}"]:checked`), ({ value }) => value);
  const alerts = Array.from(form.querySelectorAll("[name^='reminders.alert_times.']"), ({ value }) => value);
  return {
    focus: {
      days: text("focus.days"), max_sessions: text("focus.max_sessions"), points: text("focus.points"),
      kinds: checked("focus.kinds"), goal: text("focus.goal"),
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

// Fields for what the learner says about themselves on the settings page.

import { el } from "./dom.js";
import { field, textInput } from "./form.js";
import { t } from "./texts.js";

/**
 * The section about the learner. The lengths are the ones of LearnerSettings in settings_store.py.
 * @param {{name: string, profession: string, goal: string}} learner - See LearnerSettings.
 * @returns {HTMLElement} The section.
 */
export function learnerFields({ name, profession, goal }) {
  const goalInput = el("textarea", { attrs: { name: "learner.goal", rows: 2, maxlength: 500 } });
  goalInput.value = goal;
  return el("fieldset", { className: "settings-section" }, [
    el("legend", { text: t("learner.title") }),
    el("p", { className: "hint", text: t("learner.hint") }),
    field(t("learner.name_label"), textInput("learner.name", name, "", { maxlength: 50, autocapitalize: "words" }),
      t("learner.name_hint")),
    field(t("learner.profession_label"), textInput("learner.profession", profession, "", { maxlength: 100 }),
      t("learner.profession_hint")),
    field(t("learner.goal_label"), goalInput, t("learner.goal_hint")),
  ]);
}

/**
 * The values of the section as in the API.
 * @param {Object} form - The form element.
 * @returns {{learner: Object}} The section `learner` of SettingsUpdate.
 */
export function readLearner(form) {
  const text = (name) => form.elements.namedItem(`learner.${name}`).value.trim();
  return { learner: { name: text("name"), profession: text("profession"), goal: text("goal") } };
}

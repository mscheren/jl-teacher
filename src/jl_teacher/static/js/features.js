// The functions of the app. `id` is the kind of the sessions in the API and the first part of the address.

import { t } from "./texts.js";
import { hasVoiceInput } from "./voice-setting.js";

export const FEATURES = [
  {
    id: "kanji",
    title: t("function.kanji"),
    description: t("kanji.description"),
    icon: "scan",
    newLabel: t("kanji.new"),
    emptyList: t("kanji.none"),
    deleteQuestion: (name) => t("kanji.delete_question", { name }),
  },
  {
    id: "correction",
    title: t("function.correction"),
    description: t("correction.description"),
    icon: "check",
    newLabel: t("correction.new"),
    emptyList: t("correction.none"),
    deleteQuestion: (name) => t("correction.delete_question", { name }),
  },
  {
    id: "conversation",
    title: t("function.conversation"),
    get description() {
      return hasVoiceInput() ? t("conversation.description") : t("conversation.description_text");
    },
    icon: "bubble",
    newLabel: t("conversation.new"),
    emptyList: t("conversation.none"),
    deleteQuestion: (name) => t("conversation.delete_question", { name }),
  },
  {
    id: "dictionary",
    title: t("function.dictionary"),
    description: t("dictionary.description"),
    icon: "book",
    newLabel: t("dictionary.new"),
    emptyList: t("dictionary.none"),
    deleteQuestion: (name) => t("dictionary.delete_question", { name }),
  },
];

/**
 * Find a function.
 * @param {string} id - The id of the function.
 * @returns {Object|null} One of FEATURES, null if there is none.
 */
export const featureById = (id) => FEATURES.find((feature) => feature.id === id) ?? null;

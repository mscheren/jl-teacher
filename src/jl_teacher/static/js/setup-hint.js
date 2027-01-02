// Hint on the start page that the app still needs an API key. The template contains its state at the start.

import { $, keyPageLink } from "./dom.js";

/** The provider of the guided setup, as SETUP_PROVIDER in llm/providers.py. */
export const SETUP_PROVIDER = "gemini";

/**
 * Show or hide the hint after a change of the settings.
 * @param {Object} state - See SettingsState in services/settings_state.py.
 */
export function drawSetupHint({ provider, providers }) {
  const { key_source: source, is_key_required: isRequired } = providers[provider];
  $("setup-hint").querySelector("a").replaceWith(keyPageLink(provider === SETUP_PROVIDER ? "setup" : "settings"));
  $("setup-hint").hidden = !isRequired || source !== null;
}

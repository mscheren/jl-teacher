// Guided setup for a user who has never created an API key. Other providers are on the settings page.

import { getSettings, saveKey } from "./api.js";
import { $, el } from "./dom.js";
import { showFieldErrors } from "./form.js";
import { parseRoute, routeTo } from "./router.js";
import { keyField } from "./settings-key.js";
import { drawSetupHint, SETUP_PROVIDER } from "./setup-hint.js";
import { t } from "./texts.js";
import { setVoiceInput } from "./voice-setting.js";

const KEY = "api_key";  // name of the field as in KeyUpdate in services/settings.py

const isOpen = () => parseRoute(location.hash).page === "setup";

/** Check and store the key, then show the start page. */
async function submit(form, status) {
  const input = /** @type {HTMLInputElement} */ (form.elements.namedItem(KEY));
  form.inert = true;
  showFieldErrors(form, {});
  status.textContent = t("setup.checking");
  try {
    const state = await saveKey(SETUP_PROVIDER, input.value.trim());
    setVoiceInput(state.speech.is_on);
    drawSetupHint(state);
    if (!isOpen()) return;
    // After the start page is shown, so that the focus can move to the text
    window.addEventListener("hashchange", () => {
      $("setup-done").textContent = t("setup.done");
      $("setup-done").focus();
    }, { once: true });
    location.replace("#");  // "back" does not return to the setup
  } catch (error) {
    form.inert = false;
    status.textContent = "";
    showFieldErrors(form, error.cause ?? { [KEY]: error.message });
  }
}

/** Whether the key would be sent to Google, as the steps say. */
const hasUsualAddress = ({ llm, base_url: address, template }) =>
  (llm.base_url ?? address).replace(/\/$/, "") === template.replace(/\/$/, "");

/** Draw the steps. @param {Object} provider - See ProviderState in services/settings_state.py. */
function draw(provider) {
  const status = el("p", { className: "hint", attrs: { role: "status" } });
  const attrs = { href: provider.key_page, target: "_blank", rel: "noopener" };
  const form = el("form", { className: "card settings-form", attrs: { novalidate: "" }, on: {
    submit: (event) => {
      event.preventDefault();
      submit(form, status);
    },
  } }, [
    el("p", { text: t("setup.intro") }),
    el("p", { text: t("setup.cost") }),
    ...provider.notes.map((text) => el("p", { className: "hint", text })),
    el("ol", { className: "setup-steps" }, [
      el("li", {}, [
        el("div", { text: t("setup.step_open") }),
        el("a", { className: "button", text: t("setup.open"), attrs }),
      ]),
      el("li", { text: t("setup.step_create") }),
      el("li", { text: t("setup.step_copy") }),
      el("li", {}, [t("setup.step_paste"), keyField(KEY, t("settings.key"), { ...provider, key_page: "" })]),
    ]),
    el("div", { className: "settings-buttons" }, [
      el("button", { className: "button primary", text: t("setup.check"), attrs: { type: "submit" } }),
      el("a", { className: "button", text: t("setup.other"), attrs: { href: routeTo("settings") } }),
    ]),
  ]);
  $("setup-area").replaceChildren(form, status);  // outside of the form, because an inert text is not read out
}

export const setupPage = {
  title: t("setup.title"),
  init() {
    window.addEventListener("hashchange", () => { if (location.hash) $("setup-done").textContent = ""; });
  },
  async open() {
    $("setup-area").replaceChildren();
    try {
      const state = await getSettings();
      if (!isOpen()) return;
      const provider = state.providers[SETUP_PROVIDER];
      // Only the settings page can repair damaged settings and shows another address
      if (state.problem || !hasUsualAddress(provider)) location.replace(routeTo("settings"));
      else draw(provider);
    } catch (error) {
      $("setup-area").replaceChildren(el("p", { className: "form-error", text: error.message }));
    }
  },
  leave() {
    $("setup-area").replaceChildren();  // an entered key does not stay in the page
  },
};

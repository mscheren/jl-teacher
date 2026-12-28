// Whether voice input is possible. It can be switched off on the settings page, also while the app is open.

const EVENT = "voice-setting";

/**
 * Whether voice input is available.
 * @returns {boolean} False if speech to text is switched off.
 */
export const hasVoiceInput = () => document.body.dataset.voiceInput === "on";

/**
 * Apply the setting without loading the page again.
 * @param {boolean} isOn - Whether speech to text is switched on.
 */
export function setVoiceInput(isOn) {
  document.body.dataset.voiceInput = isOn ? "on" : "off";
  document.dispatchEvent(new Event(EVENT));
}

/**
 * Observe the setting.
 * @param {() => void} listener - Called after every change.
 */
export const onVoiceSetting = (listener) => document.addEventListener(EVENT, listener);

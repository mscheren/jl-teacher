// Whether voice input is possible. It can be switched off on the settings page, also while the app is open.

const EVENT = "voice-setting";

export const hasVoiceInput = () => document.body.dataset.voiceInput === "on";

export function setVoiceInput(isOn) {
  document.body.dataset.voiceInput = isOn ? "on" : "off";
  document.dispatchEvent(new Event(EVENT));
}

export const onVoiceSetting = (listener) => document.addEventListener(EVENT, listener);

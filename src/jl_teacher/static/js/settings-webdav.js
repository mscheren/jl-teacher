// Fields for a WebDAV server on the settings page, with a shorter form for Nextcloud.

import { field, textInput } from "./form.js";
import { t } from "./texts.js";

const input = (form, name) => form.elements.namedItem(`storage.${name}`).value.trim();

const loginFields = (userHint, passwordLabel, passwordHint) => [
  field(t("webdav.user"), textInput("storage.user", ""), userHint),
  field(passwordLabel, textInput("storage.password", "", "", { type: "password", autocomplete: "new-password" }),
    passwordHint),
];

/**
 * The fields for Nextcloud.
 * @returns {HTMLElement[]} The fields.
 */
export const nextcloudFields = () => [
  field(t("webdav.server"), textInput("storage.server", "", "https://cloud.example.com"),
    t("webdav.server_hint")),
  ...loginFields(t("webdav.user_hint"), t("webdav.app_password"), t("webdav.app_password_hint")),
];

/**
 * The fields for another WebDAV server.
 * @returns {HTMLElement[]} The fields.
 */
export const webDavFields = () => [
  field(t("webdav.url"), textInput("storage.url", "", "https://dav.example.com/JL Teacher"),
    t("webdav.url_hint")),
  ...loginFields("", t("webdav.password"), ""),
];

const connection = (form, url) => ({
  type: "webdav", url, user: input(form, "user"), password: input(form, "password"),
});

/**
 * The connection from the fields for WebDAV.
 * @param {HTMLFormElement} form - The form.
 * @returns {Object} See `previewStorage` in api.js.
 */
export const webDavConnection = (form) => connection(form, input(form, "url"));

/**
 * The connection from the fields for Nextcloud.
 * @param {HTMLFormElement} form - The form.
 * @returns {Object} See `previewStorage` in api.js.
 */
export function nextcloudConnection(form) {
  const server = input(form, "server").replace(/\/+$/, "");
  const user = encodeURIComponent(input(form, "user"));
  return connection(form, server && `${server}/remote.php/dav/files/${user}/JL%20Teacher/`);
}

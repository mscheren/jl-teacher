// Fields for a WebDAV server on the settings page, with a shorter form for Nextcloud.

import { field, textInput } from "./form.js";

const input = (form, name) => form.elements.namedItem(`storage.${name}`).value.trim();

const loginFields = (userHint, passwordLabel, passwordHint) => [
  field("User name", textInput("storage.user", ""), userHint),
  field(passwordLabel, textInput("storage.password", "", "", { type: "password", autocomplete: "new-password" }),
    passwordHint),
];

export const nextcloudFields = () => [
  field("Address of the server", textInput("storage.server", "", "https://cloud.example.com"),
    "The app uses the folder \"JL Teacher\" there."),
  ...loginFields("As in the WebDAV address in the settings of the \"Files\" page. It can differ from the email " +
    "address.", "App password", "Create one in the personal settings of Nextcloud under \"Security\"."),
];

export const webDavFields = () => [
  field("Address of the folder", textInput("storage.url", "", "https://dav.example.com/JL Teacher"),
    "The folder is created if it is missing. It should only be used by the app."),
  ...loginFields("", "Password", ""),
];

const connection = (form, url) => ({
  type: "webdav", url, user: input(form, "user"), password: input(form, "password"),
});

export const webDavConnection = (form) => connection(form, input(form, "url"));

export function nextcloudConnection(form) {
  const server = input(form, "server").replace(/\/+$/, "");
  const user = encodeURIComponent(input(form, "user"));
  return connection(form, server && `${server}/remote.php/dav/files/${user}/JL%20Teacher/`);
}

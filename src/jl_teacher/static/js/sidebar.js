// Session list in the sidebar with inline rename and delete.

import { $, all, el, inlineEdit } from "./dom.js";
import { icon } from "./icons.js";
import { languageOf, t } from "./texts.js";

let editedId = null;  // the session that is being renamed
let drawLater = null;  // draws the list that arrived during the renaming

function actionButton(iconName, title, label, onClick) {
  return el("button", {
    className: "icon-button",
    attrs: { type: "button", title, "aria-label": label },
    on: { click: (event) => { event.stopPropagation(); onClick(); } },
  }, [icon(iconName)]);
}

function sessionNode(session, active, handlers) {
  const name = el("span", {
    className: "name", text: session.name, attrs: { title: session.name, lang: languageOf(session.name) },
  });
  const rename = async () => {
    editedId = session.id;
    const value = await inlineEdit(name, session.name);
    editedId = null;
    drawLater?.();
    if (value && value !== session.name) handlers.onRename(session.id, value);
  };
  name.addEventListener("dblclick", (event) => { event.stopPropagation(); rename(); });
  const actions = el("span", { className: "actions" }, [
    actionButton("pencil", t("action.rename"), t("session.rename_name", { name: session.name }), rename),
    actionButton("close", t("action.delete"), t("session.delete_name", { name: session.name }),
      () => handlers.onDelete(session)),
  ]);
  return el("div", {
    className: `session-item${active ? " active" : ""}`,
    attrs: { role: "button", tabindex: "0", "data-id": session.id },
    on: {
      click: () => handlers.onOpen(session.id),
      keydown: (event) => {
        if (event.key === "Enter" && event.target === event.currentTarget) handlers.onOpen(session.id);
      },
    },
  }, [name, actions]);
}

/** Find the element with the focus. Returns a function that focuses its counterpart after the list was replaced. */
function keepFocus(list) {
  const focused = document.activeElement;
  const item = [...all(".session-item", list)].find((node) => node.contains(focused));
  if (!item) return () => {};
  const index = Array.from(all("button", item), (button) => button === focused).indexOf(true);
  return () => {
    const next = [...all(".session-item", list)].find((node) => node.dataset.id === item.dataset.id);
    if (!next) return;
    next.focus({ preventScroll: true });  // shows the buttons
    all("button", next)[index]?.focus({ preventScroll: true });
  };
}

/**
 * Draw the session list. While a session of the list is being renamed, it is drawn afterwards.
 * @param {Object[]} sessions - Sessions from the API.
 * @param {number|null} activeId - The open session.
 * @param {string|null} hint - Shown below the sessions.
 * @param {{onOpen: (id) => void, onRename: (id, name) => void, onDelete: (session) => void}} handlers - Called by the
 *   controls of a session.
 */
export function drawSessions(sessions, activeId, hint, handlers) {
  if (sessions.some(({ id }) => id === editedId)) {
    drawLater = () => drawSessions(sessions, activeId, hint, handlers);
    return;
  }
  drawLater = null;
  const nodes = sessions.map((session) => sessionNode(session, session.id === activeId, handlers));
  const list = $("session-list");
  const restoreFocus = keepFocus(list);
  list.replaceChildren(...nodes, ...(hint ? [el("p", { className: "hint", text: hint })] : []));
  restoreFocus();
}

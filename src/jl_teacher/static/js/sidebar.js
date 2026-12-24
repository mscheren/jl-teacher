// Session list in the sidebar with inline rename and delete.

import { el, inlineEdit } from "./dom.js";
import { icon } from "./icons.js";

function actionButton(iconName, title, name, onClick) {
  return el("button", {
    className: "icon-button",
    attrs: { type: "button", title, "aria-label": `${title} ${name}` },
    on: { click: (event) => { event.stopPropagation(); onClick(); } },
  }, [icon(iconName)]);
}

function sessionNode(session, active, handlers) {
  const name = el("span", { className: "name", text: session.name, attrs: { title: session.name } });
  const rename = async () => {
    const value = await inlineEdit(name, session.name);
    if (value && value !== session.name) handlers.onRename(session.id, value);
  };
  name.addEventListener("dblclick", (event) => { event.stopPropagation(); rename(); });
  const actions = el("span", { className: "actions" }, [
    actionButton("pencil", "Rename", session.name, rename),
    actionButton("close", "Delete", session.name, () => handlers.onDelete(session)),
  ]);
  return el("div", {
    className: `session-item${active ? " active" : ""}`,
    attrs: { role: "button", tabindex: "0" },
    on: {
      click: () => handlers.onOpen(session.id),
      keydown: (event) => { if (event.key === "Enter") handlers.onOpen(session.id); },
    },
  }, [name, actions]);
}

/**
 * Draw the session list.
 * @param {Object[]} sessions - Sessions from the API.
 * @param {number|null} activeId - The open session.
 * @param {string} emptyText - Shown if there are no sessions.
 * @param {{onOpen: (id) => void, onRename: (id, name) => void, onDelete: (session) => void}} handlers
 */
export function drawSessions(sessions, activeId, emptyText, handlers) {
  const nodes = sessions.map((session) => sessionNode(session, session.id === activeId, handlers));
  document.getElementById("session-list").replaceChildren(
    ...(nodes.length > 0 ? nodes : [el("p", { className: "hint", text: emptyText })]),
  );
}

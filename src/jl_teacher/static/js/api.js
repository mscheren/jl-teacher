// JSON API client. Every function throws an Error with a user-readable message on failure.

import { downscale } from "./downscale.js";

async function request(method, url, body) {
  const options = { method, headers: {} };
  if (body instanceof FormData) {
    options.body = body;
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.status === 204 ? null : response;
}

async function errorMessage(response) {
  try {
    const data = await response.json();
    return data.error || `Request failed (${response.status}).`;
  } catch {
    return `Request failed (${response.status}).`;
  }
}

export async function listSessions(kind) {
  return (await (await request("GET", `/api/sessions?kind=${kind}`)).json()).sessions;
}

export async function createSession(kind) {
  return (await request("POST", "/api/sessions", { kind })).json();
}

export async function getSession(id) {
  return (await request("GET", `/api/sessions/${id}`)).json();
}

export async function renameSession(id, name) {
  return (await (await request("PATCH", `/api/sessions/${id}`, { name })).json()).session;
}

export async function deleteSession(id) {
  await request("DELETE", `/api/sessions/${id}`);
}

export async function uploadRender(id, file) {
  const form = new FormData();
  form.append("image", await downscale(file));
  return (await request("POST", `/api/sessions/${id}/render`, form)).json();
}

export async function correctText(id, text) {
  return (await request("POST", `/api/sessions/${id}/correction`, { text })).json();
}

/** Say something in a conversation. Resolves with the session including the answer. */
export async function sendTurn(id, text) {
  return (await request("POST", `/api/sessions/${id}/turns`, { text })).json();
}

/** Recognize the speech in a recording. */
export async function transcribe(recording) {
  const form = new FormData();
  form.append("audio", recording, "recording");
  return (await (await request("POST", "/api/transcriptions", form)).json()).text;
}

export async function fetchAudio(url) {
  return (await request("GET", url)).blob();
}

/**
 * Send a chat message and call onEvent for every NDJSON event of the streamed answer.
 * @param {number} id - Session id.
 * @param {string} content - Message text.
 * @param {File[]} files - Image attachments.
 * @param {(event: Object) => void} onEvent
 */
export async function sendMessage(id, content, files, onEvent) {
  const form = new FormData();
  form.append("content", content);
  for (const file of files) form.append("images", await downscale(file));
  const response = await request("POST", `/api/sessions/${id}/messages`, form);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (line.trim()) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

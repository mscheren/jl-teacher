// HTTP requests to the app. They throw an Error with a user-readable message on failure.

const NOT_REACHABLE = "The app does not answer. Please start it again.";
export const INTERRUPTED = "The answer was interrupted. Please try again.";

/** Wait for the network. Browsers describe connection errors in their own words, so they get a readable message. */
async function connected(promise, message, signal) {
  try {
    return await promise;
  } catch (error) {
    throw signal?.aborted ? error : new Error(message);
  }
}

/**
 * @param {string} method
 * @param {string} url
 * @param {FormData|Blob|Object} [body] - Any other object than a form or a file is sent as JSON.
 * @param {{id?: string, signal?: AbortSignal}} [options]
 * @returns {Promise<Response|null>} Null if the answer has no content.
 */
export async function request(method, url, body, { id, signal } = {}) {
  const options = { method, headers: id ? { "X-Request-Id": id } : {}, signal };
  if (body instanceof FormData || body instanceof Blob) {
    options.body = body;
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await connected(fetch(url, options), NOT_REACHABLE, signal);
  if (!response.ok) throw await responseError(response);
  return response.status === 204 ? null : response;
}

/** The error of the API with its `status`. `cause` contains the messages for single fields, if there are any. */
async function responseError(response) {
  let data = {};
  try {
    data = await response.json();
  } catch {
    // no JSON, for example from a proxy
  }
  const error = new Error(data.error || `Request failed (${response.status}).`, { cause: data.fields });
  return Object.assign(error, { status: response.status });
}

/** Call onEvent for every NDJSON event of a streamed answer. */
export async function readEvents(response, onEvent, signal) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await connected(reader.read(), INTERRUPTED, signal);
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

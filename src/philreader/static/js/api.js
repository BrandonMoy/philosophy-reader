// API client: session token handling, error shape, ndjson streams (research R13).
//
// The token arrives in the URL fragment (#t=...), which never reaches the server or logs.
// It is moved into sessionStorage and the fragment is cleared.

const TOKEN_KEY = "pr-token";

export function captureToken() {
  const hash = window.location.hash || "";
  const match = hash.match(/(?:^#|&)t=([A-Za-z0-9_\-]+)/);
  if (match) {
    try { sessionStorage.setItem(TOKEN_KEY, match[1]); } catch (e) { /* storage blocked */ }
    window.__prToken = match[1];
    history.replaceState(null, "", window.location.pathname + "#/library");
  }
}

export function token() {
  if (window.__prToken) return window.__prToken;
  try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
}

export class ApiError extends Error {
  constructor(status, body) {
    const err = (body && body.error) || {};
    super(err.message || `Request failed (${status}).`);
    this.status = status;
    this.code = err.code || "http_error";
    this.retryable = !!err.retryable;
    this.body = body;
  }
}

function headers(extra) {
  return Object.assign({ "X-PR-Token": token() }, extra || {});
}

export async function request(method, path, body) {
  const opts = { method, headers: headers(), credentials: "same-origin" };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch (e) { data = { error: { code: "bad_json", message: text } }; }
  }
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b) => request("POST", p, b === undefined ? {} : b),
  put: (p, b) => request("PUT", p, b),
  patch: (p, b) => request("PATCH", p, b),
  del: (p) => request("DELETE", p),
};

export async function upload(path, file) {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await fetch(path, { method: "POST", headers: headers(), body: form });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

// Images are fetched with the token header and shown through blob: URLs.
export async function blobUrl(path) {
  const res = await fetch(path, { headers: headers() });
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null));
  return URL.createObjectURL(await res.blob());
}

// Reads an application/x-ndjson stream with fetch() (EventSource cannot send headers).
// Returns an object with cancel(). onEvent receives each parsed object.
export function streamEvents(path, onEvent, onEnd) {
  const controller = new AbortController();
  (async () => {
    try {
      const res = await fetch(path, { headers: headers(), signal: controller.signal });
      if (!res.ok || !res.body) throw new ApiError(res.status, null);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let nl;
        while ((nl = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, nl).trim();
          buffer = buffer.slice(nl + 1);
          if (line) {
            try { onEvent(JSON.parse(line)); } catch (e) { console.error("bad event", e); }
          }
        }
      }
      if (onEnd) onEnd(null);
    } catch (e) {
      if (e.name !== "AbortError" && onEnd) onEnd(e);
    }
  })();
  return { cancel: () => controller.abort() };
}

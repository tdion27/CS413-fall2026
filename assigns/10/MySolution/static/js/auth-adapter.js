// Authentication adapter: owns sign-in status and the CSRF token. It is the
// only module that talks to /api/v1/auth/*.
//
// The session identifier lives in an HttpOnly cookie that JavaScript cannot
// read; this module never sees it, never stores it, and never puts anything
// secret in localStorage, sessionStorage, URLs or the DOM. The CSRF token is
// kept in a closure variable (memory only) and is re-fetched from
// GET /auth/csrf after a reload, sign-in or password change.

import { ApiError, NetworkError } from "./errors.js";

export function createAuth({ baseUrl = "/api/v1", fetchImpl } = {}) {
  // status: "unknown" | "signed_in" | "signed_out" | "expired"
  const state = { status: "unknown", user: null };
  let csrf = null;
  const listeners = new Set();
  const emit = () => listeners.forEach((fn) => fn(state));

  async function request(method, path, body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET" && csrf) headers["X-CSRF-Token"] = csrf;
    const doFetch = fetchImpl ?? globalThis.fetch.bind(globalThis);
    let response;
    try {
      response = await doFetch(baseUrl + path, {
        method, headers, credentials: "same-origin",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (cause) {
      throw new NetworkError("Cannot reach the server", cause);
    }
    if (response.status === 204) return null;
    let payload;
    try {
      payload = await response.json();
    } catch (cause) {
      throw new NetworkError(`The server sent a response that is not JSON (HTTP ${response.status})`, cause);
    }
    if (!response.ok) {
      const err = payload && payload.error;
      const apiError = new ApiError({
        status: response.status,
        code: (err && err.code) || "unknown_error",
        message: (err && err.message) || `The server answered HTTP ${response.status}`,
        field: err && err.field,
      });
      const retry = response.headers && response.headers.get && response.headers.get("Retry-After");
      apiError.retryAfter = retry ? Number(retry) : null;
      throw apiError;
    }
    return payload;
  }

  // Ask the server for a CSRF token and learn whether a session is live.
  async function refreshCsrf() {
    const info = await request("GET", "/auth/csrf");
    csrf = info.csrf_token;
    return info.authenticated;
  }

  async function init() {
    const authenticated = await refreshCsrf();
    if (authenticated) {
      state.user = (await request("GET", "/auth/me")).user;
      state.status = "signed_in";
    } else {
      state.user = null;
      state.status = "signed_out";
    }
    emit();
    return state.status;
  }

  async function register(username, password) {
    if (!csrf) await refreshCsrf();
    try {
      return await request("POST", "/auth/register", { username, password });
    } catch (error) {
      if (error instanceof ApiError && error.code === "csrf_failed") {
        await refreshCsrf();
        return request("POST", "/auth/register", { username, password });
      }
      throw error;
    }
  }

  async function login(username, password) {
    if (!csrf) await refreshCsrf();
    let result;
    try {
      result = await request("POST", "/auth/login", { username, password });
    } catch (error) {
      if (error instanceof ApiError && error.code === "csrf_failed") {
        await refreshCsrf();
        result = await request("POST", "/auth/login", { username, password });
      } else {
        throw error;
      }
    }
    csrf = result.csrf_token; // bound to the new session
    state.user = result.user;
    state.status = "signed_in";
    emit();
    return result.user;
  }

  async function logout() {
    try {
      await request("POST", "/auth/logout");
    } finally {
      csrf = null;
      state.user = null;
      state.status = "signed_out";
      emit();
    }
  }

  async function changePassword(currentPassword, newPassword) {
    const result = await request("PUT", "/auth/password", {
      current_password: currentPassword,
      new_password: newPassword,
    });
    csrf = result.csrf_token; // the old token died with the old session
    return null;
  }

  return {
    state,
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    csrfToken: () => csrf,
    refreshCsrf,
    init, register, login, logout, changePassword,
    // Called by the storage adapter when the server answers 401: the session
    // is gone (expired, revoked, signed out elsewhere). Nothing is cleared
    // here except the sign-in status; unsaved edits belong to the studio.
    sessionRejected() {
      if (state.status === "signed_in") {
        state.status = "expired";
        csrf = null;
        emit();
      }
    },
  };
}

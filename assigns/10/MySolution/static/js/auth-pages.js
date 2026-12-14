// Sign-in and registration pages. Credentials go only to this origin's
// /api/v1/auth routes through the auth adapter. Password fields allow paste
// and password-manager autofill; nothing is stored in the browser.

import { createAuth } from "./auth-adapter.js";
import { ApiError } from "./errors.js";
import { h } from "./ui.js";

const auth = createAuth({ baseUrl: "/api/v1" });
const root = document.getElementById("app");
const mode = document.body.dataset.page; // "signin" | "register"

function show(box, kind, text) {
  box.className = kind === "error" ? "field-error" : "message message-ok";
  box.setAttribute("role", kind === "error" ? "alert" : "status");
  box.textContent = text;
}

function describe(error) {
  if (error instanceof ApiError) {
    if (error.code === "rate_limited") return error.message;
    return error.message;
  }
  return "Cannot reach the server. Check your connection and try again.";
}

function page(title, form, footer) {
  root.replaceChildren(
    h("main", { class: "auth-page" },
      h("h1", {}, "LAMBDA-studio"),
      h("div", { class: "card" }, h("h2", {}, title), form),
      h("p", { class: "muted small" }, footer)));
}

function signinPage(notice) {
  const user = h("input", { type: "text", name: "username", autocomplete: "username", required: true, autofocus: true });
  const pass = h("input", { type: "password", name: "password", autocomplete: "current-password", required: true });
  const out = h("div", { role: "status" }, notice || "");
  if (notice) out.className = "message message-ok";
  const button = h("button", { class: "primary wide", type: "submit" }, "Sign in");
  const form = h("form", { onSubmit: async (e) => {
    e.preventDefault();
    button.disabled = true;
    try {
      await auth.login(user.value, pass.value);
      location.assign("/");
    } catch (error) {
      show(out, "error", describe(error));
      button.disabled = false;
    }
  } },
    h("label", { class: "field" }, h("span", { class: "label" }, "Username"), user),
    h("label", { class: "field" }, h("span", { class: "label" }, "Password"), pass),
    out, button,
    h("p", {}, "No account? ", h("a", { href: "/register" }, "Create one")));
  page("Sign in", form,
    "This application manages its own accounts. There is no email verification or password reset: keep your password safe.");
}

function registerPage() {
  const user = h("input", { type: "text", name: "username", autocomplete: "username", required: true, autofocus: true });
  const pass = h("input", { type: "password", name: "password", autocomplete: "new-password", required: true });
  const out = h("div", { role: "status" });
  const button = h("button", { class: "primary wide", type: "submit" }, "Create account");
  const form = h("form", { onSubmit: async (e) => {
    e.preventDefault();
    button.disabled = true;
    try {
      await auth.register(user.value, pass.value);
      // The server answers the same way whether or not the name was free, so
      // the page cannot (and does not) say which: it sends the user to sign in.
      signinPage("Registration received. Sign in with your new username and password. If sign-in fails, that username may already be taken: go back and choose another.");
    } catch (error) {
      show(out, "error", describe(error));
      button.disabled = false;
    }
  } },
    h("label", { class: "field" }, h("span", { class: "label" }, "Username (3-32 letters, digits, _ or -)"), user),
    h("label", { class: "field" }, h("span", { class: "label" }, "Password (at least 15 characters; spaces and any characters are fine; paste is allowed)"), pass),
    out, button,
    h("p", {}, "Already registered? ", h("a", { href: "/signin" }, "Sign in")));
  page("Create account", form,
    "For privacy the server does not say whether a username is already taken. Common passwords are rejected. This classroom account system has no email verification, password reset or multi-factor sign-in.");
}

try {
  if ((await auth.init()) === "signed_in") location.replace("/");
  else if (mode === "register") registerPage();
  else signinPage();
} catch {
  page("Server unreachable", h("p", {}, "Cannot reach the server. Reload to try again."), "");
}

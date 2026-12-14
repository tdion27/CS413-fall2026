import { caseToDraft } from "./studio.js";

// DOM rendering for the studio. Reads `studio.state`, calls studio actions.
// No fetch, no routes, no HTTP: that is all behind the controller.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value === null || value === undefined) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "value") el.value = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

const EXPECT_LABEL = { value: "a value", syntax: "a syntax error", type: "a type error" };

export function expectedText(expected) {
  if (expected.kind === "value") return `value ${JSON.stringify(expected.value)}`;
  return `${expected.category} error`;
}

export function outcomeText(outcome) {
  if (outcome.kind === "value") return `value ${JSON.stringify(outcome.value)}`;
  if (outcome.kind === "error") return `${outcome.category} error: ${outcome.message}`;
  return `${outcome.reason} failure: ${outcome.message}`;
}

export function mountUi(root, studio, { confirmFn = (text) => window.confirm(text) } = {}) {
  const { state } = studio;
  let view = "programs"; // "programs" | "collections"
  let drafters = [];     // closures that refresh dirty indicators on keystrokes

  // -- helpers ------------------------------------------------------------

  const fieldError = (field) =>
    state.message && state.message.kind === "error" && state.message.field === field
      ? h("div", { class: "field-error", role: "alert" }, state.message.text)
      : null;

  const input = (key, value, onInput, attrs = {}) =>
    h("input", { type: "text", "data-key": key, value, onInput: (e) => onInput(e.target.value), ...attrs });

  const textarea = (key, value, onInput, rows = 8) =>
    h("textarea", { "data-key": key, rows, spellcheck: "false", onInput: (e) => onInput(e.target.value) }, value);

  const labelled = (text, control, field) =>
    h("label", { class: "field" }, h("span", { class: "label" }, text), control, fieldError(field));

  const discardOk = (what) => confirmFn(`You have unsaved edits to ${what}. Discard them?`);

  // -- header / banners -----------------------------------------------------

  function renderStatus() {
    const chip = (name, value) =>
      h("span", { class: `chip chip-${value}` }, `${name}: ${value === "unknown" ? "checking…" : value}`);
    const down = state.service === "down" || state.lambda === "down";
    return h("div", { class: "status" },
      chip("Database", state.service), chip("LAMBDA3", state.lambda),
      down ? h("button", { class: "link", onClick: () => studio.checkServices() }, "Retry connection") : null);
  }

  function renderMessage() {
    const m = state.message;
    if (!m || m.field) return h("div", { id: "message", role: "status" });
    return h("div", { id: "message", role: m.kind === "error" ? "alert" : "status", class: `message message-${m.kind}` },
      m.text, " ", h("button", { class: "link", onClick: () => studio.clearMessage() }, "Dismiss"));
  }

  // -- account area, session-expired prompt ----------------------------------

  function renderAccount() {
    if (!state.user) return null;
    return h("div", { class: "account" },
      h("span", { class: "muted" }, "Signed in as "), h("strong", { "data-testid": "username" }, state.user.username),
      h("button", { onClick: () => studio.toggleAccountPanel() }, "Change password"),
      h("button", { onClick: () => {
        if (studio.isDirty() && !discardOk("this work")) return;
        studio.signOut().then(() => { if (typeof location !== "undefined") location.assign("/signin"); });
      } }, "Sign out"));
  }

  function renderAccountPanel() {
    const a = state.account;
    if (!a.open) return null;
    const cur = h("input", { type: "password", autocomplete: "current-password", "data-key": "pw-current", required: true });
    const next = h("input", { type: "password", autocomplete: "new-password", "data-key": "pw-new", required: true });
    return h("form", { class: "card account-panel", onSubmit: (e) => {
      e.preventDefault();
      studio.changePassword(cur.value, next.value);
    } },
      h("strong", {}, "Change password"),
      h("label", { class: "field" }, h("span", { class: "label" }, "Current password"), cur),
      h("label", { class: "field" }, h("span", { class: "label" }, "New password (at least 15 characters; spaces and any characters are fine; paste is allowed)"), next),
      a.error ? h("div", { class: "field-error", role: "alert" }, a.error) : null,
      a.ok ? h("div", { class: "message message-ok", role: "status" }, a.ok) : null,
      h("button", { class: "primary", type: "submit", disabled: a.busy }, a.busy ? "Changing…" : "Change password"));
  }

  // Shown over the workspace when a request got 401. The workspace (and any
  // unsaved edits) stays rendered behind it; nothing is discarded.
  function renderAuthPrompt() {
    const p = state.authPrompt;
    if (!p) return null;
    const user = h("input", { type: "text", autocomplete: "username", "data-key": "again-user", required: true,
      value: state.user ? state.user.username : "" });
    const pass = h("input", { type: "password", autocomplete: "current-password", "data-key": "again-pass", required: true });
    return h("div", { class: "overlay", role: "dialog", "aria-modal": "true", "aria-labelledby": "again-title" },
      h("form", { class: "card dialog", onSubmit: (e) => { e.preventDefault(); studio.signInAgain(user.value, pass.value); } },
        h("h2", { id: "again-title" }, "Sign in again"),
        h("p", {}, "Your session ended. ", h("strong", {}, "Your unsaved edits are kept"),
          " and will still be here after you sign in; then save again."),
        h("label", { class: "field" }, h("span", { class: "label" }, "Username"), user),
        h("label", { class: "field" }, h("span", { class: "label" }, "Password"), pass),
        p.error ? h("div", { class: "field-error", role: "alert" }, p.error) : null,
        h("button", { class: "primary", type: "submit", disabled: p.busy }, p.busy ? "Signing in…" : "Sign in")));
  }

  // -- sidebar --------------------------------------------------------------

  function renderSidebar() {
    const tabs = h("div", { class: "tabs", role: "tablist" },
      ["programs", "collections"].map((name) =>
        h("button", {
          role: "tab", class: view === name ? "tab active" : "tab", "aria-selected": String(view === name),
          onClick: () => { view = name; render(); },
        }, name === "programs" ? "Programs" : "Test collections")));
    if (view === "programs") {
      return h("aside", { class: "sidebar" }, tabs,
        h("button", { class: "primary wide", onClick: () => {
          if (studio.isProgramDirty() && !discardOk("this program")) return;
          studio.newProgram();
        } }, "New program"),
        state.programs.length === 0 ? h("p", { class: "muted" }, "No saved programs yet.") : null,
        h("ul", { class: "items" }, state.programs.map((p) =>
          h("li", {}, h("button", {
            class: state.program && state.program.id === p.id ? "item active" : "item",
            onClick: () => {
              if (studio.isProgramDirty() && !discardOk("this program")) return;
              studio.openProgram(p.id);
            },
          }, p.name)))));
    }
    const nc = state.newCollection;
    return h("aside", { class: "sidebar" }, tabs,
      h("form", { class: "card", onSubmit: (e) => { e.preventDefault(); studio.createCollection(); } },
        h("strong", {}, "New collection"),
        labelled("Name", input("new-coll-name", nc.name, (v) => studio.editNewCollection("name", v)), "name"),
        labelled("Description", input("new-coll-desc", nc.description, (v) => studio.editNewCollection("description", v)), "description"),
        h("button", { class: "primary", type: "submit" }, "Create collection")),
      state.collections.length === 0 ? h("p", { class: "muted" }, "No collections yet.") : null,
      h("ul", { class: "items" }, state.collections.map((c) =>
        h("li", {}, h("button", {
          class: state.collection && state.collection.record.id === c.id ? "item active" : "item",
          onClick: () => {
            if (studio.isCollectionDirty() && !discardOk("this collection")) return;
            studio.openCollection(c.id);
          },
        }, `${c.name} (${c.cases.length})`)))));
  }

  // -- program editor ---------------------------------------------------------

  function renderProgram() {
    const p = state.program;
    if (!p) return h("p", { class: "muted" }, "Open a saved program or create a new one.");
    const badge = h("span", { class: "badge" });
    const save = h("button", { class: "primary", onClick: () => studio.saveProgram() }, "Save");
    const refresh = () => {
      const dirty = studio.isProgramDirty();
      badge.className = dirty ? "badge badge-dirty" : "badge badge-saved";
      badge.textContent = dirty
        ? "● Unsaved changes"
        : p.id === null ? "New (empty)" : `Saved · revision ${p.revision}`;
      if (p.id === null && !dirty) badge.className = "badge";
      save.disabled = !dirty;
    };
    drafters.push(refresh);
    refresh();
    const conflict = state.programConflict;
    return h("section", { class: "editor" },
      h("div", { class: "editor-head" }, h("h2", {}, p.id === null ? "New program" : "Program"), badge),
      conflict ? renderConflict(conflict, {
        what: "program",
        preview: conflict.serverCopy && h("pre", { class: "preview" }, conflict.serverCopy.source),
        onReload: () => studio.reloadProgram(),
        onOverwrite: () => studio.overwriteWithMine(),
        overwriteLabel: conflict.serverCopy ? "Save my version over it" : "Save my version as a new program",
      }) : null,
      labelled("Name", input("prog-name", p.draft.name, (v) => studio.editProgram("name", v)), "name"),
      labelled("Description", input("prog-desc", p.draft.description, (v) => studio.editProgram("description", v)), "description"),
      labelled("LAMBDA source", textarea("prog-source", p.draft.source, (v) => studio.editProgram("source", v), 14), "source"),
      h("div", { class: "row" }, save,
        h("button", { onClick: () => studio.checkProgram() }, "Run with LAMBDA3"),
        p.id !== null ? h("button", { onClick: () => {
          if (studio.isProgramDirty() && !discardOk("this program")) return;
          studio.reloadProgram();
        } }, "Reload from service") : null,
        p.id !== null ? h("button", { class: "danger", onClick: () => {
          if (confirmFn(`Delete program "${p.saved ? p.saved.name : p.draft.name}"?`)) studio.deleteProgram();
        } }, "Delete") : null),
      renderCheck());
  }

  function renderCheck() {
    const c = state.check;
    if (!c) return null;
    if (c.state === "running") return h("p", { class: "muted" }, "Running…");
    const o = c.outcome;
    const ok = o.kind === "value";
    return h("div", { class: ok ? "result ok" : "result bad", role: "status" },
      ok ? h("span", {}, "Value: ", h("code", {}, o.value), " : ", h("code", {}, o.type))
         : h("span", {}, outcomeText(o)));
  }

  function renderConflict(conflict, { what, preview, onReload, onOverwrite, overwriteLabel }) {
    return h("div", { class: "conflict", role: "alert" },
      h("strong", {}, "Conflict: "),
      conflict.serverCopy
        ? `the ${what} on the service is at revision ${conflict.serverCopy.revision}, newer than the copy you were editing. Nothing was overwritten.`
        : `the ${what} no longer exists on the service. Nothing was saved.`,
      preview ? h("div", {}, h("span", { class: "muted" }, "Server copy:"), preview) : null,
      h("div", { class: "row" },
        h("button", { class: "primary", onClick: onReload }, conflict.serverCopy ? "Reload server copy" : "Close"),
        onOverwrite ? h("button", { onClick: () => {
          if (confirmFn(`${overwriteLabel}? ${conflict.serverCopy ? "The newer saved version will be replaced." : ""}`)) onOverwrite();
        } }, overwriteLabel) : null));
  }

  // -- collection editor ------------------------------------------------------

  // `getDraft()` returns the CURRENT draft (it can be replaced after edits).
  function caseForm(keyPrefix, getDraft, edit) {
    const draft = getDraft();
    const valueInput = input(`${keyPrefix}-value`, draft.expectedValue, (v) => edit("expectedValue", v), { placeholder: "formatted value, e.g. 720" });
    const syncValue = () => { valueInput.hidden = getDraft().expectedKind !== "value"; };
    drafters.push(syncValue);
    syncValue();
    const select = h("select", { "data-key": `${keyPrefix}-kind`, onChange: (e) => { edit("expectedKind", e.target.value); } },
      Object.entries(EXPECT_LABEL).map(([value, label]) =>
        h("option", { value, selected: draft.expectedKind === value }, `Expect ${label}`)));
    return h("div", { class: "case-form" },
      labelled("Case name", input(`${keyPrefix}-name`, draft.name, (v) => edit("name", v)), "name"),
      labelled("LAMBDA source (snapshot)", textarea(`${keyPrefix}-source`, draft.source, (v) => edit("source", v), 4), "source"),
      h("div", { class: "row" }, select, valueInput),
      fieldError("expected.value"), fieldError("expected.category"), fieldError("expected"),
      labelled("Description", input(`${keyPrefix}-desc`, draft.description, (v) => edit("description", v)), "description"));
  }

  function renderCaseCard(c) {
    const saved = caseToDraft(c);
    // Edits are written into caseDrafts by the controller; read them from there.
    const live = () => studio.state.collection.caseDrafts[c.id] ?? saved;
    const form = caseForm(`case-${c.id}`, live, (field, value) => studio.editCase(c.id, field, value));
    const badge = h("span", { class: "badge" });
    const save = h("button", { class: "primary", onClick: () => studio.saveCase(c.id) }, "Save case");
    const discard = h("button", { onClick: () => studio.discardCaseEdits(c.id) }, "Discard edits");
    const refresh = () => {
      const dirty = studio.dirtyCaseIds().includes(c.id);
      badge.className = dirty ? "badge badge-dirty" : "badge";
      badge.textContent = dirty ? "● Unsaved" : "";
      save.disabled = !dirty;
      discard.hidden = !dirty;
    };
    drafters.push(refresh);
    refresh();
    return h("li", { class: "card case", "data-case": c.id },
      h("div", { class: "editor-head" }, h("strong", {}, c.name), badge),
      form,
      h("div", { class: "row" }, save, discard,
        h("button", { class: "danger", onClick: () => {
          if (confirmFn(`Delete case "${c.name}"?`)) studio.deleteCase(c.id);
        } }, "Delete case")));
  }

  function renderRun() {
    const run = state.run;
    const coll = state.collection;
    if (!run) return null;
    const current = new Map(coll.record.cases.map((c) => [c.id, c]));
    const rows = run.results.map((r) => {
      const now = current.get(r.caseId);
      const outdated = !now || now.source !== r.source || JSON.stringify(now.expected) !== JSON.stringify(r.expected);
      return h("tr", { class: r.passed ? "pass" : "fail", "data-result": r.caseId },
        h("td", {}, h("span", { class: r.passed ? "tag tag-pass" : "tag tag-fail" }, r.passed ? "PASS" : "FAIL")),
        h("td", {}, r.name, outdated ? h("div", { class: "muted small" }, now ? "edited since this run" : "deleted since this run") : null),
        h("td", {}, expectedText(r.expected)),
        h("td", {}, outcomeText(r.outcome)),
        h("td", {}, h("details", {}, h("summary", {}, "source run"), h("pre", { class: "preview" }, r.source))));
    });
    const s = run.summary;
    return h("div", { class: "run", "aria-live": "polite" },
      h("h3", {}, run.state === "running"
        ? `Running… ${run.results.length} of ${run.total}`
        : `${s.passed} of ${s.total} passed${s.failed ? `, ${s.failed} failed` : ""}`),
      run.total === 0 ? h("p", { class: "muted" }, "This collection has no cases.") : null,
      rows.length ? h("table", {}, h("thead", {}, h("tr", {}, ["", "Case", "Expected", "Actual", ""].map((t) => h("th", {}, t)))), h("tbody", {}, rows)) : null);
  }

  function renderCollection() {
    const c = state.collection;
    if (!c) return h("p", { class: "muted" }, "Open a collection or create a new one.");
    const badge = h("span", { class: "badge" });
    const save = h("button", { class: "primary", onClick: () => studio.saveCollectionMeta() }, "Save collection");
    const refresh = () => {
      const metaDirty = JSON.stringify(c.metaDraft) !== JSON.stringify({ name: c.record.name, description: c.record.description });
      const dirty = studio.isCollectionDirty();
      badge.className = dirty ? "badge badge-dirty" : "badge badge-saved";
      badge.textContent = dirty ? "● Unsaved changes" : `Saved · revision ${c.record.revision}`;
      save.disabled = !metaDirty;
    };
    drafters.push(refresh);
    refresh();
    const conflict = state.collectionConflict;
    const running = state.run && state.run.state === "running";
    return h("section", { class: "editor" },
      h("div", { class: "editor-head" }, h("h2", {}, "Test collection"), badge),
      conflict ? renderConflict(conflict, { what: "collection", onReload: () => studio.reloadCollection() }) : null,
      labelled("Name", input("coll-name", c.metaDraft.name, (v) => studio.editCollectionMeta("name", v)), "name"),
      labelled("Description", input("coll-desc", c.metaDraft.description, (v) => studio.editCollectionMeta("description", v)), "description"),
      h("div", { class: "row" }, save,
        h("button", { onClick: () => {
          if (studio.isCollectionDirty() && !discardOk("this collection")) return;
          studio.reloadCollection();
        } }, "Reload from service"),
        h("button", { class: "danger", onClick: () => {
          if (confirmFn(`Delete collection "${c.record.name}" and its ${c.record.cases.length} cases?`)) studio.deleteCollection();
        } }, "Delete collection")),
      h("div", { class: "row run-row" },
        h("button", { class: "primary", disabled: running, onClick: () => studio.runCollection() },
          running ? "Running…" : "Run collection with LAMBDA3"),
        h("span", { class: "muted small" }, "Runs the saved cases; unsaved case edits are not run.")),
      renderRun(),
      h("h3", {}, `Cases (${c.record.cases.length})`),
      c.record.cases.length === 0 ? h("p", { class: "muted" }, "No cases yet. Add one below.") : null,
      h("ol", { class: "cases" }, c.record.cases.map(renderCaseCard)),
      h("div", { class: "card" },
        h("strong", {}, "Add a case"),
        caseForm("new-case", () => studio.state.collection.newCase, (field, value) => studio.editNewCase(field, value)),
        h("div", { class: "row" },
          h("button", { class: "primary", onClick: () => studio.addCase() }, "Add case"),
          state.program ? h("button", { onClick: () => studio.useProgramSourceForNewCase() }, "Use open program's source") : null)));
  }

  // -- whole page -------------------------------------------------------------

  function captureFocus() {
    const el = document.activeElement;
    if (!el || !el.dataset || !el.dataset.key || !root.contains(el)) return null;
    return { key: el.dataset.key, start: el.selectionStart, end: el.selectionEnd };
  }
  function restoreFocus(saved) {
    if (!saved) return;
    const el = root.querySelector(`[data-key="${saved.key}"]`);
    if (!el) return;
    el.focus();
    try { el.setSelectionRange(saved.start, saved.end); } catch { /* select has no range */ }
  }

  function render() {
    const focus = captureFocus();
    drafters = [];
    // replaceChildren() turns a null argument into the text "null", so drop the
    // renderers that have nothing to show before passing the list on.
    root.replaceChildren(...[
      h("header", { class: "top" }, h("h1", {}, "LAMBDA-studio"), renderAccount(), renderStatus()),
      h("div", { class: "notice", role: "note" },
        h("strong", {}, "This application manages your password and session. "),
        "Your passwords are stored only as salted Argon2id hashes and your sign-in lives in a server-side session. ",
        "Saved programs and collections are stored in a durable database: they survive page reloads and service restarts, ",
        "and can be recovered from the administrator's backup."),
      renderAccountPanel(),
      renderMessage(),
      h("main", { class: "layout" }, renderSidebar(),
        h("div", { class: "content" }, view === "programs" ? renderProgram() : renderCollection())),
      renderAuthPrompt()].filter((node) => node !== null && node !== undefined));
    restoreFocus(focus);
  }

  studio.subscribe((kind) => {
    if (kind === "draft") drafters.forEach((fn) => fn());
    else render();
  });

  // Warn before the tab closes with unsaved edits.
  window.addEventListener("beforeunload", (event) => {
    if (studio.isDirty()) { event.preventDefault(); event.returnValue = ""; }
  });

  render();
  return { render };
}

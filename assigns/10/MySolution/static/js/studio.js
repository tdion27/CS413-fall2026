// Studio controller: all state and workflows, no DOM and no HTTP details.
// It talks to the database only through the storage adapter and to LAMBDA3
// only through the RPC client, so the UI layer (ui.js) just renders `state`.
//
// subscribe(fn) calls fn("structure") after any change that needs a re-render
// and fn("draft") after a keystroke-level edit (the UI then only refreshes
// indicators and buttons, so text fields keep focus).

import { ApiError, NetworkError } from "./storage-adapter.js";
import { outcomeFromError, outcomeFromResult, runCases, summarize } from "./runner.js";

export const emptyProgram = () => ({ name: "", source: "", description: "" });
export const emptyCase = () => ({
  name: "", source: "", description: "", expectedKind: "value", expectedValue: "",
});

export function caseToDraft(c) {
  return {
    name: c.name,
    source: c.source,
    description: c.description,
    expectedKind: c.expected.kind === "value" ? "value" : c.expected.category,
    expectedValue: c.expected.kind === "value" ? c.expected.value : "",
  };
}

export function draftToCaseBody(d) {
  return {
    name: d.name,
    source: d.source,
    description: d.description,
    expected:
      d.expectedKind === "value"
        ? { kind: "value", value: d.expectedValue }
        : { kind: "error", category: d.expectedKind },
  };
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const programFields = (r) => ({ name: r.name, source: r.source, description: r.description });
const metaFields = (r) => ({ name: r.name, description: r.description });

export function createStudio({ storage, rpc, auth = null }) {
  const state = {
    service: "unknown",   // database service: "unknown" | "up" | "down"
    lambda: "unknown",    // LAMBDA3 service
    programs: [],
    collections: [],
    program: null,        // { id|null, revision|null, saved|null, draft }
    programConflict: null, // { serverCopy: record | null (deleted elsewhere) }
    check: null,          // result of running the open program once
    newCollection: { name: "", description: "" },
    collection: null,     // { record, metaDraft, caseDrafts, newCase }
    collectionConflict: null,
    run: null,            // { state, results, summary, collectionName, revision, total }
    message: null,        // { kind: "error"|"ok"|"info", text, field }
    user: auth ? auth.state.user : null,  // { id, username } while signed in
    authPrompt: null,     // { error: string|null, busy: bool } when the session ended
    account: { open: false, busy: false, error: null, ok: null }, // change-password panel
  };
  let sessionUserId = state.user ? state.user.id : null;
  const listeners = new Set();
  const emit = (kind = "structure") => listeners.forEach((fn) => fn(kind));
  const say = (kind, text, field = null) => { state.message = { kind, text, field }; };

  // Run a storage operation; translate failures into UI state, never throw.
  async function guard(work, onConflict) {
    try {
      const value = await work();
      state.service = "up";
      return { ok: true, value };
    } catch (error) {
      if (error instanceof NetworkError) {
        state.service = "down";
        say("error", `${error.message}. Your unsaved edits are still here.`);
      } else if (error instanceof ApiError) {
        state.service = "up";
        if (error.status === 401) {
          // The session ended (idle/absolute expiry, revoked, signed out elsewhere).
          // Nothing is cleared: drafts stay in state and the sign-in prompt
          // lets the user authenticate again and retry the action.
          state.authPrompt = state.authPrompt || { error: null, busy: false };
          say("error", "Your session has ended. Your unsaved edits are still here: sign in again, then retry.");
        } else if ((error.isConflict || error.isNotFound) && onConflict) {
          // stale revision, or the record vanished: look at the server copy
          try { await onConflict(error); } catch (inner) {
            if (inner instanceof NetworkError) {
              state.service = "down";
              say("error", `${inner.message}. Your unsaved edits are still here.`);
            } else throw inner;
          }
        } else {
          say("error", error.message, error.field);
        }
      } else {
        throw error;
      }
      return { ok: false, error };
    } finally {
      emit();
    }
  }

  // ---- sign-in, sign-out, account ----------------------------------------

  // Re-authenticate after the session ended, keeping every draft.
  async function signInAgain(username, password) {
    if (!auth || !state.authPrompt || state.authPrompt.busy) return;
    state.authPrompt = { error: null, busy: true };
    emit();
    try {
      const user = await auth.login(username, password);
      const changed = sessionUserId !== null && user.id !== sessionUserId;
      state.user = user;
      sessionUserId = user.id;
      state.authPrompt = null;
      if (changed) {
        // Saved records belong to the other account: keep the text of the open
        // program as an unsaved new one, and close what cannot carry over.
        if (state.program) state.program = { id: null, revision: null, saved: null, draft: state.program.draft };
        state.programConflict = null;
        state.collection = null;
        state.collections = [];
        state.programs = [];
        say("info", `Signed in as ${user.username}, a different account. Your open program text was kept as an unsaved new program; the previous account's collection was closed.`);
      } else {
        say("ok", "Signed in again. Your unsaved edits were kept: save to retry.");
      }
      emit();
      await Promise.all([refreshPrograms(), refreshCollections()]);
    } catch (error) {
      const text = error instanceof ApiError || error instanceof NetworkError
        ? error.message : "Sign-in failed.";
      state.authPrompt = { error: text, busy: false };
      emit();
    }
  }

  async function signOut() {
    if (!auth) return;
    try { await auth.logout(); } catch (error) {
      if (!(error instanceof ApiError || error instanceof NetworkError)) throw error;
    }
    // Everything account-specific is dropped from memory.
    state.user = null; sessionUserId = null;
    state.programs = []; state.collections = [];
    state.program = null; state.collection = null; state.run = null; state.message = null;
    emit();
  }

  function toggleAccountPanel() {
    state.account = { open: !state.account.open, busy: false, error: null, ok: null };
    emit();
  }

  async function changePassword(current, next) {
    if (!auth || state.account.busy) return;
    state.account = { ...state.account, busy: true, error: null, ok: null };
    emit();
    try {
      await auth.changePassword(current, next);
      state.account = { open: true, busy: false, error: null, ok: "Password changed. Your other sessions were signed out." };
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        state.authPrompt = { error: null, busy: false };
        state.account = { open: false, busy: false, error: null, ok: null };
      } else if (error instanceof ApiError || error instanceof NetworkError) {
        state.account = { open: true, busy: false, error: error.message, ok: null };
      } else throw error;
    }
    emit();
  }

  // ---- dirty tracking ---------------------------------------------------

  const isProgramDirty = () => {
    const p = state.program;
    if (!p) return false;
    return p.saved ? !same(p.draft, p.saved) : !same(p.draft, emptyProgram());
  };
  const dirtyCaseIds = () => {
    const c = state.collection;
    if (!c) return [];
    return Object.keys(c.caseDrafts).filter((id) => {
      const current = c.record.cases.find((x) => x.id === id);
      return current && !same(c.caseDrafts[id], caseToDraft(current));
    });
  };
  const isCollectionDirty = () => {
    const c = state.collection;
    if (!c) return false;
    return (
      !same(c.metaDraft, metaFields(c.record)) ||
      dirtyCaseIds().length > 0 ||
      !same(c.newCase, emptyCase())
    );
  };

  // ---- connection -------------------------------------------------------

  async function checkServices() {
    state.service = (await settle(storage.health())) ? "up" : "down";
    state.lambda = (await settle(rpc.health())) ? "up" : "down";
    emit();
  }
  const settle = (promise) => promise.then(() => true, () => false);

  // ---- programs ---------------------------------------------------------

  async function refreshPrograms() {
    const r = await guard(() => storage.listPrograms());
    if (r.ok) { state.programs = r.value; emit(); }
  }

  function setProgram(record) {
    state.program = { id: record.id, revision: record.revision, saved: programFields(record), draft: programFields(record) };
  }

  function newProgram() {
    state.program = { id: null, revision: null, saved: null, draft: emptyProgram() };
    state.programConflict = null;
    state.check = null;
    state.message = null;
    emit();
  }

  async function openProgram(id) {
    const r = await guard(() => storage.getProgram(id));
    if (r.ok) {
      setProgram(r.value);
      state.programConflict = null;
      state.check = null;
      state.message = null;
      emit();
    }
  }

  function editProgram(field, value) {
    if (!state.program) return;
    state.program.draft[field] = value;
    if (state.message && state.message.field === field) state.message = null;
    emit("draft");
  }

  async function programConflict() {
    const p = state.program;
    try {
      state.programConflict = { serverCopy: await storage.getProgram(p.id) };
    } catch (error) {
      if (error instanceof ApiError && error.isNotFound) state.programConflict = { serverCopy: null };
      else throw error;
    }
    say("error", state.programConflict.serverCopy
      ? "This program was changed since you opened it. Your edits were NOT saved."
      : "This program was deleted since you opened it. Your edits were NOT saved.");
  }

  async function saveProgram() {
    const p = state.program;
    if (!p) return;
    const fields = { ...p.draft };
    const r = await guard(
      () => (p.id === null ? storage.createProgram(fields) : storage.updateProgram(p.id, p.revision, fields)),
      programConflict,
    );
    if (r.ok) {
      setProgram(r.value);
      state.programConflict = null;
      say("ok", `Saved (revision ${r.value.revision}).`);
      emit();
      await refreshPrograms();
    }
  }

  // Take the server's version; the user's unsaved edits are discarded by this
  // explicit action.
  async function reloadProgram() {
    const p = state.program;
    if (!p || p.id === null) return;
    if (state.programConflict && state.programConflict.serverCopy === null) {
      state.program = null; state.programConflict = null; state.message = null;
      emit();
      await refreshPrograms();
      return;
    }
    const r = await guard(() => storage.getProgram(p.id));
    if (r.ok) {
      setProgram(r.value);
      state.programConflict = null;
      say("info", `Reloaded the server copy (revision ${r.value.revision}).`);
      emit();
    }
  }

  // Explicit user choice after a conflict: save my text on top of the newer
  // revision (or re-create the program if it was deleted).
  async function overwriteWithMine() {
    const p = state.program;
    const conflict = state.programConflict;
    if (!p || !conflict) return;
    if (conflict.serverCopy === null) { p.id = null; p.revision = null; p.saved = null; }
    else p.revision = conflict.serverCopy.revision;
    state.programConflict = null;
    await saveProgram();
  }

  async function deleteProgram() {
    const p = state.program;
    if (!p || p.id === null) return;
    const r = await guard(() => storage.deleteProgram(p.id, p.revision), programConflict);
    if (r.ok) {
      state.program = null; state.programConflict = null;
      say("ok", "Program deleted.");
      emit();
      await refreshPrograms();
    }
  }

  // Run the open program's current text once through LAMBDA3.
  async function checkProgram() {
    const p = state.program;
    if (!p) return;
    const source = p.draft.source;
    state.check = { state: "running", source };
    emit();
    let outcome;
    try { outcome = outcomeFromResult(await rpc.interpret(source)); }
    catch (error) { outcome = outcomeFromError(error); }
    state.check = { state: "done", source, outcome };
    emit();
  }

  // ---- collections ------------------------------------------------------

  async function refreshCollections() {
    const r = await guard(() => storage.listCollections());
    if (r.ok) { state.collections = r.value; emit(); }
  }

  function setCollection(record, { keepDrafts = false } = {}) {
    const old = state.collection && state.collection.record.id === record.id ? state.collection : null;
    const caseIds = new Set(record.cases.map((c) => c.id));
    state.collection = {
      record,
      metaDraft: keepDrafts && old ? old.metaDraft : metaFields(record),
      caseDrafts: keepDrafts && old
        ? Object.fromEntries(Object.entries(old.caseDrafts).filter(([id]) => caseIds.has(id)))
        : {},
      newCase: keepDrafts && old ? old.newCase : emptyCase(),
    };
  }

  function editNewCollection(field, value) {
    state.newCollection[field] = value;
    emit("draft");
  }

  async function createCollection() {
    const fields = { ...state.newCollection };
    const r = await guard(() => storage.createCollection(fields));
    if (r.ok) {
      state.newCollection = { name: "", description: "" };
      setCollection(r.value);
      state.collectionConflict = null;
      state.run = null;
      say("ok", `Created collection "${r.value.name}".`);
      emit();
      await refreshCollections();
    }
  }

  async function openCollection(id) {
    const r = await guard(() => storage.getCollection(id));
    if (r.ok) {
      if (!state.collection || state.collection.record.id !== id) state.run = null;
      setCollection(r.value);
      state.collectionConflict = null;
      state.message = null;
      emit();
    }
  }

  async function collectionConflict() {
    const c = state.collection;
    try {
      state.collectionConflict = { serverCopy: await storage.getCollection(c.record.id) };
    } catch (error) {
      if (error instanceof ApiError && error.isNotFound) state.collectionConflict = { serverCopy: null };
      else throw error;
    }
    say("error", state.collectionConflict.serverCopy
      ? "This collection was changed since you loaded it. Your last change was NOT saved; reload it from the service."
      : "This collection was deleted since you loaded it. Your last change was NOT saved.");
  }

  // Shared tail of every successful collection mutation.
  async function afterMutation(record, text, { resetMeta = false } = {}) {
    setCollection(record, { keepDrafts: true });
    if (resetMeta) state.collection.metaDraft = metaFields(record);
    state.collectionConflict = null;
    say("ok", text);
    emit();
    await refreshCollections();
  }

  function editCollectionMeta(field, value) {
    if (!state.collection) return;
    state.collection.metaDraft[field] = value;
    emit("draft");
  }

  async function saveCollectionMeta() {
    const c = state.collection;
    if (!c) return;
    const r = await guard(
      () => storage.updateCollection(c.record.id, c.record.revision, { ...c.metaDraft }),
      collectionConflict,
    );
    if (r.ok) await afterMutation(r.value, `Saved collection (revision ${r.value.revision}).`, { resetMeta: true });
  }

  async function deleteCollection() {
    const c = state.collection;
    if (!c) return;
    const r = await guard(() => storage.deleteCollection(c.record.id, c.record.revision), collectionConflict);
    if (r.ok) {
      state.collection = null; state.collectionConflict = null; state.run = null;
      say("ok", "Collection deleted.");
      emit();
      await refreshCollections();
    }
  }

  async function reloadCollection() {
    const c = state.collection;
    if (!c) return;
    if (state.collectionConflict && state.collectionConflict.serverCopy === null) {
      state.collection = null; state.collectionConflict = null; state.run = null; state.message = null;
      emit();
      await refreshCollections();
      return;
    }
    const r = await guard(() => storage.getCollection(c.record.id));
    if (r.ok) {
      setCollection(r.value);
      state.collectionConflict = null;
      say("info", `Reloaded the collection from the service (revision ${r.value.revision}).`);
      emit();
    }
  }

  function editCase(caseId, field, value) {
    const c = state.collection;
    if (!c) return;
    if (!c.caseDrafts[caseId]) {
      const current = c.record.cases.find((x) => x.id === caseId);
      if (!current) return;
      c.caseDrafts[caseId] = caseToDraft(current);
    }
    c.caseDrafts[caseId][field] = value;
    emit("draft");
  }

  function editNewCase(field, value) {
    if (!state.collection) return;
    state.collection.newCase[field] = value;
    emit("draft");
  }

  function useProgramSourceForNewCase() {
    const c = state.collection;
    if (!c || !state.program) return;
    c.newCase.source = state.program.draft.source;
    if (!c.newCase.name) c.newCase.name = state.program.draft.name;
    emit();
  }

  async function addCase() {
    const c = state.collection;
    if (!c) return;
    const body = draftToCaseBody(c.newCase);
    const r = await guard(() => storage.addCase(c.record.id, c.record.revision, body), collectionConflict);
    if (r.ok) {
      setCollection(r.value, { keepDrafts: true });
      state.collection.newCase = emptyCase();
      await afterMutation(r.value, `Added case "${body.name.trim()}" (revision ${r.value.revision}).`);
    }
  }

  async function saveCase(caseId) {
    const c = state.collection;
    if (!c || !c.caseDrafts[caseId]) return;
    const body = draftToCaseBody(c.caseDrafts[caseId]);
    const r = await guard(
      () => storage.updateCase(c.record.id, caseId, c.record.revision, body),
      collectionConflict,
    );
    if (r.ok) {
      delete c.caseDrafts[caseId];
      await afterMutation(r.value, `Saved case "${body.name.trim()}" (revision ${r.value.revision}).`);
    }
  }

  function discardCaseEdits(caseId) {
    if (state.collection) { delete state.collection.caseDrafts[caseId]; emit(); }
  }

  async function deleteCase(caseId) {
    const c = state.collection;
    if (!c) return;
    const r = await guard(() => storage.deleteCase(c.record.id, caseId, c.record.revision), collectionConflict);
    if (r.ok) {
      delete c.caseDrafts[caseId];
      await afterMutation(r.value, `Deleted case (revision ${r.value.revision}).`);
    }
  }

  // Fetch the stored cases, then send each to LAMBDA3 and compare with its
  // stored expectation. Unsaved case edits are NOT run: only saved cases are.
  async function runCollection() {
    const c = state.collection;
    if (!c || (state.run && state.run.state === "running")) return;
    const fresh = await guard(() => storage.getCollection(c.record.id));
    if (!fresh.ok) return;
    const record = fresh.value;
    setCollection(record, { keepDrafts: true });
    state.collectionConflict = null;
    const run = {
      state: "running", results: [], summary: summarize([]),
      collectionId: record.id, collectionName: record.name, revision: record.revision,
      total: record.cases.length,
    };
    state.run = run;
    state.message = null;
    emit();
    run.results = await runCases(record.cases, (source) => rpc.interpret(source), {
      onResult: (result) => {
        run.results = [...run.results, result];
        run.summary = summarize(run.results);
        emit();
      },
    });
    run.summary = summarize(run.results);
    run.state = "done";
    emit();
  }

  return {
    state,
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    isProgramDirty, isCollectionDirty, dirtyCaseIds,
    isDirty: () => isProgramDirty() || isCollectionDirty(),
    checkServices, signInAgain, signOut, toggleAccountPanel, changePassword,
    refreshPrograms, newProgram, openProgram, editProgram, saveProgram,
    reloadProgram, overwriteWithMine, deleteProgram, checkProgram,
    refreshCollections, editNewCollection, createCollection, openCollection,
    editCollectionMeta, saveCollectionMeta, deleteCollection, reloadCollection,
    editCase, editNewCase, useProgramSourceForNewCase, addCase, saveCase,
    discardCaseEdits, deleteCase, runCollection,
    // explicitly discard drafts (called after the user confirms)
    clearMessage() { state.message = null; emit(); },
  };
}

// Wires the DOM to the Player. Rendering lives here; search, transport and
// board logic live in their own modules. mountApp takes the document and its
// dependencies as arguments so tests can run it under jsdom with a fake fetch.

import { createRpcClient } from "./rpc-client.js";
import { Player } from "./player.js";
import { cellStates, speedToDelay } from "./board.js";

const MAX_LOG_LINES = 200;

export function mountApp(doc, { fetchImpl, sleep, url = "/rpc", batchSize, seekBatchSize } = {}) {
  const $ = (id) => {
    const element = doc.getElementById(id);
    if (!element) throw new Error(`missing element #${id}`);
    return element;
  };
  const el = {
    board: $("board"),
    size: $("size"),
    speed: $("speed"),
    speedLabel: $("speed-label"),
    start: $("btn-start"),
    step: $("btn-step"),
    play: $("btn-play"),
    next: $("btn-next"),
    reset: $("btn-reset"),
    status: $("status"),
    error: $("error"),
    solutions: $("stat-solutions"),
    phase: $("stat-phase"),
    events: $("stat-events"),
    placements: $("stat-placements"),
    backtracks: $("stat-backtracks"),
    log: $("log"),
  };

  const client = createRpcClient({ url, fetchImpl });
  let renderedSize = 0;
  let cellElements = [];

  function buildBoard(size) {
    el.board.textContent = "";
    el.board.style.setProperty("--n", String(size));
    cellElements = [];
    for (let i = 0; i < size * size; i++) {
      const cell = doc.createElement("div");
      cell.setAttribute("role", "gridcell");
      el.board.appendChild(cell);
      cellElements.push(cell);
    }
    renderedSize = size;
  }

  function renderBoard(state) {
    if (renderedSize !== state.size) buildBoard(state.size);
    const cells = cellStates(state);
    cells.forEach((cell, index) => {
      const target = cellElements[index];
      target.className = ["cell", cell.dark ? "dark" : "light", ...cell.classes].join(" ");
      target.textContent = cell.glyph;
      target.setAttribute("aria-label", cell.label);
    });
    el.board.classList.toggle("solved", state.solution);
    el.board.classList.toggle("complete", state.finished);
  }

  function phaseText(state) {
    if (state.finished) return "Complete";
    if (state.streamId === null) return "Not started";
    return state.playing ? "Running" : "Paused";
  }

  function render(state) {
    renderBoard(state);
    el.status.textContent = state.message;
    el.error.textContent = state.error ?? "";
    el.error.hidden = state.error === null;
    el.solutions.textContent = String(state.solutions);
    el.phase.textContent = phaseText(state);
    el.phase.dataset.phase = phaseText(state).toLowerCase().replace(" ", "-");
    el.events.textContent = String(state.events);
    el.placements.textContent = String(state.placements);
    el.backtracks.textContent = String(state.backtracks);
    el.start.textContent = state.streamId === null ? "Start" : "Restart";
    el.play.textContent = state.playing ? "Pause" : "Play";
    el.play.setAttribute("aria-pressed", String(state.playing));
    el.step.disabled = state.finished;
    el.play.disabled = state.finished;
    el.next.disabled = state.finished;
  }

  function logLine(text, className = "") {
    const item = doc.createElement("li");
    item.textContent = text;
    if (className) item.className = className;
    el.log.appendChild(item);
    while (el.log.children.length > MAX_LOG_LINES) el.log.removeChild(el.log.firstChild);
    el.log.scrollTop = el.log.scrollHeight;
  }

  let lastLoggedError = null;
  const player = new Player({
    client,
    size: Number(el.size.value),
    delayMs: speedToDelay(el.speed.value),
    sleep,
    batchSize,
    seekBatchSize,
    onChange: (state) => {
      render(state);
      if (state.error && state.error !== lastLoggedError) logLine(state.error, "error");
      lastLoggedError = state.error;
    },
    onEvent: (event, { skipped }) => {
      const state = player.state;
      const prefix = `#${state.events}`;
      if (skipped > 0) logLine(`${prefix} (skipped ${skipped - 1} events) ${state.message}`, event.event);
      else logLine(`${prefix} ${state.message}`, event.event);
    },
  });

  el.start.addEventListener("click", () => { player.start(); });
  el.step.addEventListener("click", () => { player.step(); });
  el.play.addEventListener("click", () => {
    if (player.state.playing) player.pause();
    else player.play();
  });
  el.next.addEventListener("click", () => { player.nextSolution(); });
  el.reset.addEventListener("click", () => {
    el.log.textContent = "";
    player.reset();
  });
  el.size.addEventListener("change", () => {
    el.log.textContent = "";
    player.setSize(Number(el.size.value));
  });
  const updateSpeed = () => {
    player.setDelay(speedToDelay(el.speed.value));
    el.speedLabel.textContent = `${speedToDelay(el.speed.value)} ms per event`;
  };
  el.speed.addEventListener("input", updateSpeed);
  updateSpeed();

  render(player.state);
  return { player, client };
}

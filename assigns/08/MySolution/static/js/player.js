// Playback state machine: owns the stream, the event buffer, and the counters.
// No DOM. The only dependencies are an RPC client (open/next/close) and a
// `sleep` function, both injectable, so it is testable without a browser.
//
// Events are requested incrementally: a batch is fetched only when the buffer
// is empty and the next event is needed. The full trace is never downloaded.

import { NetworkError, RpcFailure, UNKNOWN_STREAM, TOO_MANY_STREAMS } from "./rpc-client.js";
import { describeEvent } from "./board.js";

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function friendlyError(error) {
  if (error instanceof NetworkError) {
    return `Network problem: ${error.message}. Check that the server is running, then try again.`;
  }
  if (error instanceof RpcFailure) {
    if (error.code === UNKNOWN_STREAM) {
      return "This search expired or was closed on the server. Press Reset, then Start.";
    }
    if (error.code === TOO_MANY_STREAMS) {
      return "The server has too many open searches. Wait a moment and try again.";
    }
    return `The server rejected the request (${error.code}): ${error.message}`;
  }
  return `Unexpected error: ${error?.message ?? error}`;
}

function freshState(size) {
  return {
    size,
    streamId: null,   // null until the stream is opened
    board: [],        // queens currently shown (index = row)
    marker: null,     // last try/place/reject/backtrack event, for highlighting
    solution: false,  // board is a just-reported complete solution
    solutions: 0,
    events: 0,
    placements: 0,
    backtracks: 0,
    finished: false,  // the `done` event has been consumed
    playing: false,
    error: null,
    message: "Press Start to begin the search.",
    lastEvent: null,
  };
}

export class Player {
  constructor({
    client,
    size = 8,
    batchSize = 16,
    seekBatchSize = 32,
    delayMs = 300,
    sleep = defaultSleep,
    onChange = () => {},
    onEvent = () => {},
  }) {
    this.client = client;
    this.batchSize = batchSize;
    this.seekBatchSize = seekBatchSize;
    this.delayMs = delayMs;
    this.sleep = sleep;
    this.onChange = onChange;
    this.onEvent = onEvent;
    this._buffer = [];        // fetched but not yet shown
    this._serverDone = false; // the server reported done:true
    this._generation = 0;     // bumps on reset: stale responses are dropped
    this._run = 0;            // bumps on pause/reset: running loops stop
    this._chain = Promise.resolve();
    this.state = freshState(size);
  }

  // ----------------------------------------------------------------- queries
  get started() { return this.state.streamId !== null; }
  get buffered() { return this._buffer.length; }

  // ---------------------------------------------------------------- settings
  setDelay(ms) { this.delayMs = ms; }

  /** Change the board size; this discards the current search. */
  async setSize(size) {
    await this.reset();
    this.state.size = size;
    this._emit();
  }

  // ---------------------------------------------------------------- commands
  /** Begin a fresh search and play it. */
  async start() {
    await this.reset();
    return this.play();
  }

  /** Reveal exactly one event. Pauses playback. Resolves to the event, or null. */
  async step() {
    this._stopLoops();
    this.state.playing = false;
    const run = this._run;
    return this._exclusive(async () => {
      const event = await this._advance(this.batchSize, run, { quiet: false });
      this._emit();
      return event;
    });
  }

  /** Play event by event at the current speed until paused or complete. */
  async play() {
    if (this.state.playing || this.state.finished) return;
    const run = ++this._run;
    this.state.playing = true;
    this.state.error = null; // pressing Play again is a retry
    this._emit();
    while (this._run === run && !this.state.finished && !this.state.error) {
      const stepped = await this._exclusive(async () => {
        if (this._run !== run) return false;
        await this._advance(this.batchSize, run, { quiet: false });
        this._emit();
        return true;
      });
      if (!stepped || this._run !== run) break;
      if (!this.state.finished && !this.state.error) await this.sleep(this.delayMs);
    }
    if (this._run === run) {
      this.state.playing = false;
      this._emit();
    }
  }

  pause() {
    if (!this.state.playing) return;
    this._stopLoops();
    this.state.playing = false;
    this._emit();
  }

  /** Run (quickly) until the next solution event or the end of the search. */
  async nextSolution() {
    this._stopLoops();
    const run = this._run;
    this.state.playing = false;
    this.state.error = null; // pressing the button again is a retry
    return this._exclusive(async () => {
      let skipped = 0;
      let reached = null;
      while (this._run === run && !this.state.finished && !this.state.error) {
        const event = await this._advance(this.seekBatchSize, run, { quiet: true });
        if (!event) break;
        skipped += 1;
        if (event.event === "solution" || event.event === "done") {
          reached = event;
          break;
        }
        if (skipped % 64 === 0) this._emit(); // keep the UI alive on long searches
      }
      if (reached) this.onEvent(reached, { skipped });
      this._emit();
      return reached;
    });
  }

  /** Close the stream (best effort) and return to the initial state. */
  async reset() {
    this._stopLoops();
    this._generation += 1;
    const old = this.state.streamId;
    const size = this.state.size;
    this._buffer = [];
    this._serverDone = false;
    this.state = freshState(size);
    this._emit();
    if (old !== null) {
      try {
        await this.client.close(old);
      } catch {
        /* already closed, expired, or unreachable: nothing to clean up */
      }
    }
  }

  // ---------------------------------------------------------------- internals
  _stopLoops() { this._run += 1; }

  _emit() { this.onChange(this.state); }

  /** Serialise operations: one request in flight, state changes in order. */
  _exclusive(task) {
    const result = this._chain.then(task, task);
    this._chain = result.catch(() => {});
    return result;
  }

  /** Make sure a stream exists. */
  async _ensureOpen(generation) {
    if (this.state.streamId !== null) return true;
    const opened = await this.client.open(this.state.size);
    if (generation !== this._generation) {
      // Reset while opening: do not adopt the stream; release it.
      this.client.close(opened.stream_id).catch(() => {});
      return false;
    }
    this.state.streamId = opened.stream_id;
    return true;
  }

  /** Consume one event: from the buffer, fetching a batch only if it is empty.
   *  Returns the event, or null if nothing was consumed. Errors are recorded in
   *  state, never thrown. */
  async _advance(batch, run, { quiet }) {
    const generation = this._generation;
    if (this.state.finished) return null;
    try {
      if (!(await this._ensureOpen(generation))) return null;
      if (this._buffer.length === 0) {
        if (this._serverDone) {
          this.state.finished = true;
          return null;
        }
        const result = await this.client.next(this.state.streamId, batch);
        if (generation !== this._generation) return null; // stale: discard
        this._buffer.push(...result.events);
        this._serverDone = result.done;
        if (this._buffer.length === 0) {
          this.state.finished = true;
          return null;
        }
      }
      this.state.error = null;
      const event = this._buffer.shift();
      this._apply(event, quiet);
      return event;
    } catch (error) {
      if (generation !== this._generation) return null;
      this.state.error = friendlyError(error);
      this.state.playing = false;
      return null;
    }
  }

  _apply(event, quiet) {
    const s = this.state;
    s.events += 1;
    s.lastEvent = event;
    s.solution = false;
    switch (event.event) {
      case "try":
      case "reject":
        s.board = event.board;
        s.marker = event;
        break;
      case "place":
        s.board = event.board;
        s.marker = event;
        s.placements += 1;
        break;
      case "backtrack":
        s.board = event.board;
        s.marker = event;
        s.backtracks += 1;
        break;
      case "solution":
        s.board = event.board;
        s.marker = null;
        s.solution = true;
        s.solutions += 1;
        break;
      case "done":
        s.marker = null;
        s.finished = true;
        s.playing = false;
        break;
      default:
        throw new Error(`unknown event ${event.event}`);
    }
    s.message = describeEvent(event, s.size);
    if (event.event === "solution") s.message += ` (solution ${s.solutions})`;
    if (!quiet) this.onEvent(event, { skipped: 0 });
  }
}

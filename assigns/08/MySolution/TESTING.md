# Testing

How to run: see [`README.md`](./README.md#test). Names below are pytest names
(`file::test`) or Node test titles (`client_tests/file`). "Observed" results are
from the final run recorded at the bottom.

Every successful solver test runs the real LAMBDA3 implementation. Test doubles
are used only for the clock (expiry), injected network/RPC failures in the
client, and to inject one unexpected server exception.

## Requirements to tests

| # | Required test area | Tests | Observed |
| --- | --- | --- | --- |
| 1 | **Safety checks**: same line, both diagonals, safe placement | `test_solver.py::test_empty_board_is_safe`, `test_same_column_conflicts`, `test_diagonal_conflicts` (6 cases: both directions, distances 1–3), `test_safe_placements`, `test_check_safe_stops_at_first_conflict`, `test_check_safe_agrees_with_reference_everywhere`, `test_extend_and_event_constructors` | pass. The assignment's "same row" is the same *column* in this indexing, because rows are search levels. |
| 2 | **CPS success and failure paths**, resumption at next candidate | `test_success_continuation_receives_board_and_resume` (a success continuation that drops `resume` ends the search at solution 1), `test_success_continuation_resume_continues_the_search`, `test_failure_continuation_at_root_decides_how_the_stream_ends`, `test_conflict_path_resumes_at_next_candidate`, `test_failure_path_backtracks_then_tries_next_column` | pass |
| 3 | **All 8×8 solutions**, count 92, deterministic order, no duplicates | `test_solver.py::test_8x8_has_exactly_92_distinct_boards_in_deterministic_order` (also lexicographic and equal to an independent reference), `test_8x8_trace_is_deterministic`, `test_solution_counts_for_small_sizes` (1–7), `test_end_to_end.py::test_8x8_flow_open_to_92_solutions_and_done` | pass: 92 distinct boards in order; first `[0,4,7,5,2,6,1,3]`, last `[7,3,0,2,5,1,6,4]` |
| 4 | **Each event kind, correct snapshot and coordinates** | `test_first_events_for_4x4_have_exact_snapshots_and_coordinates`, `test_every_event_kind_appears_with_required_fields`, `test_place_snapshot_includes_the_queen_and_try_snapshot_excludes_it`, `test_done_is_emitted_exactly_once_and_last`, `test_whole_trace_matches_an_independent_model_of_the_search` (sizes 1–6), `test_whole_8x8_trace_matches_the_model`, `test_unsolvable_sizes_still_report_done`, `test_rpc.py::test_event_payloads_contain_only_documented_json_fields` | pass |
| 5 | **Lazy construction**: opening does no search; forcing a cell does not force its tail; a bounded prefix leaves later work unforced | `test_laziness.py::test_opening_a_stream_forces_nothing`, `test_forcing_one_cell_does_not_force_its_tail` (sizes 4, 8, 10), `test_forcing_a_tail_runs_only_the_work_for_the_next_event`, `test_bounded_prefix_leaves_later_work_unforced` (k events cost exactly 2k−1 forces), `test_work_beyond_the_prefix_would_fail_the_probe` (meta-test), `test_a_large_board_gives_a_prefix_without_enumerating_the_tree`, `test_stream_can_be_abandoned_after_the_first_solution_without_the_rest`, `test_forced_cells_are_memoised`, `test_a_failing_thunk_in_a_custom_continuation_stays_unforced_until_demanded`, `test_stack_depth_is_bounded_independent_of_search_depth`; also `test_streams.py::test_open_does_not_force_the_stream`, `test_next_never_forces_beyond_the_requested_events`; `test_rpc.py::test_open_does_not_force_the_stream` | pass. Evidence is a counter (`tests/lazy_probe.py` counts forced lazy cells and raises past a budget) and a delayed failing computation, never a formatted `<lazy>` string. |
| 6 | **Exhaustion, repeated `next`, close, unknown ID, cleanup, expiry** | `test_streams.py::test_exhaustion_sets_done_with_the_final_event_and_returns_fewer`, `test_repeated_next_after_exhaustion_is_empty_and_done`, `test_exhaustion_releases_the_lazy_stream_but_keeps_the_id`, `test_close_removes_the_stream`, `test_close_twice_is_an_error`, `test_unknown_ids_are_rejected`, `test_stream_expires_after_the_inactivity_lifetime`, `test_activity_extends_the_lifetime`, `test_expiry_is_swept_whenever_the_table_is_touched`, `test_expired_exhausted_marker_is_cleaned_up_too`, `test_open_stream_cap`, `test_expiry_frees_slots`, `test_a_failure_while_forcing_removes_the_stream`, thread tests `test_concurrent_next_calls_on_one_stream_neither_skip_nor_repeat` and `test_close_racing_with_next_is_safe`; over HTTP: `test_rpc.py::test_exhaustion_done_flag_and_repeat_next`, `test_close_then_next_is_an_application_error`, `test_expired_stream_is_an_application_error`, `test_exhausted_streams_are_cleaned_up_by_close_or_expiry`, `test_stream_cap_is_a_documented_error` | pass (expiry uses a fake clock) |
| 7 | **JSON-RPC IDs, malformed envelopes, unknown methods, invalid params, notifications, application errors** | `test_rpc.py::test_ids_are_preserved`, `test_error_responses_preserve_the_id`, `test_parse_error`, `test_invalid_requests` (15 malformed envelopes), `test_unknown_methods` (13 names incl. Assign07's `lambda.*`), `test_open_rejects_out_of_range_sizes`, `test_open_rejects_non_integer_sizes`, `test_open_requires_size_and_params`, `test_open_rejects_unknown_parameters_including_source_text`, `test_next_rejects_*`, `test_array_params_are_rejected_for_every_method`, `test_notification_gets_204_and_no_body`, `test_notification_still_performs_its_side_effect`, `test_notification_errors_are_not_reported`, `test_a_null_id_is_a_call_not_a_notification`, `test_unknown_well_formed_id_is_an_application_error`, `test_unexpected_failure_is_a_generic_internal_error`, `test_responses_never_contain_tracebacks_paths_or_closures`, batches (`test_batch_*`, `test_empty_batch_and_oversized_batch_are_invalid_requests`), transport (`test_media_type_must_be_json`, `test_non_post_methods_get_405`, `test_oversized_body_gets_413`, `test_unknown_paths_get_404`) | pass |
| 8 | **`queens.next` limits 1 and 32; never more than requested** | `test_rpc.py::test_next_returns_exactly_limit_events_mid_stream` (1, 2, 31, 32), `test_next_rejects_out_of_range_limits` (0, −1, 33, 100), `test_next_limit_defaults_to_one`; `test_streams.py::test_next_respects_limits_1_and_32`; `test_end_to_end.py::test_8x8_flow_open_to_92_solutions_and_done` asserts no batch exceeds 32 | pass |
| 9 | **HTTP client flow from open through all 92 solutions to completion** | `test_end_to_end.py::test_8x8_flow_open_to_92_solutions_and_done`, `test_8x8_after_completion_next_is_empty_and_done_then_close`, `test_every_small_size_end_to_end` (4–7), `test_a_9x9_and_10x10_prefix_is_served_without_finishing_the_search`, `test_real_socket_full_6x6_flow` and `test_real_socket_concurrent_clients_get_independent_complete_streams` (real TCP sockets) | pass: 92 distinct solutions, `done` last, then `{"events": [], "done": true}`, then close, then `-32020` |
| 10 | **Browser controls**: start/reset, step, play/pause, next solution, visible RPC failure handling | automated under jsdom, `client_tests/app.test.mjs` (13 tests): initial page, size change, Step, distinct visual state per event kind, Play/Pause, Next solution (solution is not completion), Restart after completion, Reset, log, RPC failures shown as an alert and retried (network, HTTP 500, RPC error), connection lost during Play, speed slider. Plus `client_tests/integration.test.mjs::full UI run against the real service` | pass |

## Client logic

| Area | Tests | Observed |
| --- | --- | --- |
| Transport | `client_tests/rpc-client.test.mjs` (8): request shape, increasing ids, `RpcFailure` fields, `NetworkError` for rejected fetch / HTTP error / non-JSON / wrong id or version | pass |
| Board logic | `client_tests/board.test.mjs` (7): conflict explanation, event descriptions, speed mapping, per-square visual states | pass |
| Incremental playback | `client_tests/player.test.mjs` (27): a new batch only when the buffer is empty (40 stepped events → 3 requests), strict ordering, counters, Next solution, pause/resume, no double play loop, reset (including discarding a late response and an in-flight open), restart, size change, error handling and retry, overlapping commands serialised | pass |
| Client against the real service | `client_tests/integration.test.mjs` (6): client reference trace equals the real service's 4×4 trace; first 8×8 solution via `Next solution`; a whole 5×5 search; unreachable server → visible error; page and scripts are served; full UI run | pass |
| Static assets | `tests/test_client.py::test_index_html_and_assets_are_served`, `test_client_has_no_external_dependencies` | pass |

## Manual checks

Automated tests cannot judge how the animation looks. A short manual
checklist (run `MySolution/.venv/bin/python MySolution/app.py`, open
http://127.0.0.1:8000/):

1. Page loads with an empty 8×8 board, five buttons, status line, counters.
2. **Step** a few times: dashed amber `?` on the candidate, then either a red
   `✕` with the attacking queen outlined, or a green placed queen.
3. **Play**, change **Speed** while playing; **Pause** stops immediately.
4. **Next solution**: gold board, 8 gold queens, `Solutions found` = 1, badge
   still *Paused* (not *Complete*).
5. Let a 4×4 run finish (**Start**, size 4): badge turns *Complete*, Step/Play/
   Next disable, **Start** reads *Restart*; **Restart** begins again from 0.
6. **Reset** empties the board, log and counters.
7. Stop the server while the page is open and press **Step**: a red alert
   appears; restart the server, press **Step** again: it retries (a new
   stream is needed after a restart: press **Reset**, then **Start**).

Only item 1 (initial render, in headless Chrome) was inspected visually while
building; items 2–7 are covered by the jsdom tests above but were not
re-checked by eye in a browser.

## Final run

Both commands from `assigns/08/`, after the setup in the README:

```
MySolution/.venv/bin/python -m pytest MySolution/tests -q
238 passed in about 46 s

(cd MySolution && node --test client_tests/)
61 tests (QUEENS_URL set by the pytest wrapper): 61 pass, 0 fail, 0 skipped
55 pass, 0 fail, 6 skipped when run directly (the 6 need QUEENS_URL)
```

Solver measurements behind the test design (tree-walking interpreter): full 8×8
trace 33,589 events (about 13 s); first 8×8 solution after about 1,860 events
(3,715 lazy forces); 9×9 about 60 s and 10×10 several minutes, so those sizes
are tested by prefix only.

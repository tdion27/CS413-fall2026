# Testing

All API tests go through Flask's HTTP test client (`app.test_client()`), i.e.
real requests and responses with headers, never direct calls into the service
layer. The studio-level tests use the real adapter, controller and RPC client
against a real running server, with the real LAMBDA3 service.

## How to run

From `assigns/09/MySolution/` (setup in `README.md`):

```bash
.venv/bin/python -m pytest -q           # everything, including the live-server Node run
node --test client_tests/               # Node suite alone (5 integration tests skip without STUDIO_URL)
```

## Observed results

Recorded on 2026-11-29: macOS, Python 3.14.7, Flask 3.1.3, pytest 9.2.0,
Node.js 26.13.0, jsdom 27.4.0.

| Command | Result |
| --- | --- |
| `pytest -q` | **253 passed** in about 8 s (0 failed, 0 skipped) |
| `node --test client_tests/` (no server) | 64 tests: **59 passed, 0 failed, 5 skipped** (the 5 integration tests need `STUDIO_URL`) |
| Node suite via `tests/test_client_integration.py` (live server) | **64 of 64 passed, 0 skipped** (asserted by the test) |
| `pytest tests/test_revisions_concurrency.py` repeated 15 times | 15 of 15 runs: 21 passed (no flakiness seen) |

Per Python module: `test_http_basics` 29, `test_programs` 20,
`test_collections_cases` 16, `test_validation` 104, `test_pagination` 37,
`test_revisions_concurrency` 21, `test_openapi_conformance` 12, `test_host` 13,
`test_client_integration` 1 (parametrized cases counted individually).
Per Node module: `adapter` 10, `runner` 10, `studio` 27, `ui` 12,
`integration` 5.

Observed during development: two of my own first-draft tests were wrong (a
`json=None` request sends no body; an update arriving after a delete is a 404
and not a 409) and were corrected; no service bug was behind them. A smoke test
of the UI in jsdom found a real bug (`onClick` was registered as the event
`"Click"`), which was fixed before the UI tests were written.

Live demonstration output (from the integration test): a collection with
`factorial 6` (expects `720`), a syntax-error case, a type-error case, a case
with a deliberately wrong expectation and a case after it ran as
`factorial 6=PASS, syntax error=PASS, type error=PASS, wrong expectation=FAIL,
after the failure=PASS`: 4 of 5 passed, and the run continued after the failure.

## Behavior to test map

The numbering follows the assignment's required test list (Task 4).

### 1. Health, content types, malformed and invalid requests

| Behavior | Tests |
| --- | --- |
| `GET /health` returns `{status, version}` as JSON | `test_http_basics::test_health` |
| Unknown route is 404 JSON; unversioned path is 404 | `test_unknown_route_is_404_json`, `test_unversioned_route_is_404` |
| Known route, wrong method is 405 with `Allow` | `test_known_route_wrong_method_is_405` |
| Missing or wrong `Content-Type` is 415 (POST and PUT) | `test_post_without_json_content_type_is_415`, `test_post_with_wrong_content_type_is_415`, `test_put_with_wrong_content_type_is_415` |
| `charset=utf-8` accepted | `test_charset_parameter_is_accepted` |
| Malformed JSON, `NaN`/`Infinity`, non-object body is 400 | `test_malformed_json_is_400`, `test_nonstandard_json_constants_are_400`, `test_non_object_json_body_is_400` |
| Oversized body is 413 JSON (checked before media type) | `test_oversized_body_is_413_json`, `test_oversized_body_checked_before_content_type` |
| Error envelope shape; 500 hides internals | `test_error_envelope_shape`, `test_unexpected_failure_is_500_without_details` |

### 2. Create, list, get, update, delete (programs and collections)

| Behavior | Tests |
| --- | --- |
| Create returns 201, full representation, `ETag`, `Location` | `test_programs::test_create_returns_201_full_representation`, `test_collections_cases::test_create_collection_representation` |
| Get returns record and `ETag`; unknown ID is 404 | `test_get_returns_program_and_etag`, `test_get_unknown_is_404`, `test_get_collection_includes_cases_and_etag`, `test_get_unknown_collection_is_404` |
| Update increments revision, keeps `created_at`/ID, new `ETag` | `test_update_increments_revision_and_etag`, `test_successive_updates_increment_by_one` |
| PUT replaces fields (omitted description resets) | `test_update_without_description_resets_it` |
| Collection PUT is metadata only | `test_update_collection_metadata_only_keeps_cases` |
| Delete is 204; second delete is 404; name reusable | `test_delete_returns_204_and_removes`, `test_delete_twice_second_is_404`, `test_name_reusable_after_delete`, `test_delete_collection_204` |
| Trimming, exact source, Unicode, defaults, unique IDs | `test_name_is_trimmed_and_returned_trimmed`, `test_source_is_stored_exactly`, `test_unicode_round_trip`, `test_description_defaults_to_empty`, `test_ids_are_unique` |
| Listing order is creation order and stable across updates | `test_list_is_in_creation_order`, `test_update_does_not_reorder_list` |

### 3. Cases: add, update, delete, ordered retrieval

| Behavior | Tests |
| --- | --- |
| Add appends, 201, bumps collection revision | `test_add_case_appends_and_bumps_revision` |
| Insertion order preserved in get and list | `test_cases_keep_insertion_order`, `test_collection_list_entries_include_ordered_cases` |
| Update in place keeps ID and position | `test_update_case_in_place_keeps_id_and_position`, `test_update_case_may_keep_its_own_name` |
| Delete keeps remaining order, bumps revision | `test_delete_case_preserves_order_and_bumps_revision` |
| All three `expected` variants round-trip | `test_all_expected_variants_round_trip` |
| Case IDs unique, scoped to their collection | `test_case_ids_unique_within_collection`, `test_case_ids_are_scoped_to_their_collection` |
| Unknown collection or case is 404 regardless of `If-Match` | `test_case_ops_on_unknown_collection_are_404`, `test_case_ops_on_unknown_case_are_404_regardless_of_if_match` |

### 4. Validation: missing, wrong type, blank, oversized, unknown fields

| Behavior | Tests |
| --- | --- |
| 21 invalid program bodies (each names its field; nothing created) | `test_validation::test_program_create_rejects_invalid_body` |
| Collection bodies, including `cases` and `revision` rejected as unknown | `test_collection_create_rejects_invalid_body`, `test_collection_update_rejects_cases_field` |
| 25 invalid case bodies for add and for update (`expected` shapes, unknown nested fields, wrong categories); no change | `test_add_case_rejects_invalid_body_without_change`, `test_update_case_rejects_invalid_body_without_change` |
| Limits are inclusive; length measured after trimming | `test_program_limits_are_inclusive`, `test_name_length_is_measured_after_trimming` |
| Failed update leaves record unchanged | `test_program_update_validation_and_no_partial_change` |
| Malformed `If-Match` is 400 | `test_malformed_if_match_is_400` |

### 5. Duplicate names, unknown IDs, page and cursor boundaries

| Behavior | Tests |
| --- | --- |
| Duplicate program, collection and case names are 409 `duplicate_name` (after trimming, case-sensitive) | `test_duplicate_program_name_is_409`, `test_duplicate_detected_after_trimming`, `test_names_are_case_sensitive`, `test_duplicate_collection_name_is_409`, `test_duplicate_case_name_within_collection_is_409` |
| Rename to another record's name is 409 and unchanged | `test_update_to_another_programs_name_is_409_and_unchanged`, `test_update_case_to_sibling_name_is_409` |
| Equal names across kinds and collections allowed | `test_equal_names_across_kinds_and_collections_are_allowed` |
| Capacity limits are 409 `capacity_limit` | `test_case_capacity_limit_is_409`, `test_program_capacity_limit_is_409`, `test_collection_capacity_limit_is_409`, `test_real_case_limit_is_200` |
| Empty list, default limit 50, limit 1 and 100, invalid limits | `test_empty_list`, `test_default_limit_is_50`, `test_limit_boundaries`, `test_invalid_limit_is_400` |
| Pages cover all records once; no trailing empty page; single page has null cursor | `test_pages_cover_everything_once_in_order`, `test_exact_multiple_has_no_trailing_empty_page`, `test_single_page_has_null_cursor` |
| Malformed, forged, wrong-list and expired cursors are 400 | `test_malformed_or_unknown_cursor_is_400`, `test_cursor_with_offset_beyond_snapshot_is_400`, `test_cursor_is_not_valid_for_the_other_list`, `test_snapshots_do_not_survive_a_new_store` |
| Snapshot: later additions excluded; updated and deleted records keep captured representation | `test_snapshot_excludes_later_additions`, `test_snapshot_keeps_captured_version_of_updated_records`, `test_snapshot_retains_deleted_records`, `test_cursor_reusable_and_stable`, `test_two_chains_are_independent_snapshots`, `test_collection_pages_snapshot_cases_too` |
| Snapshot lifetime: LRU eviction, use keeps alive, none stored for one-page lists | `test_oldest_snapshot_is_evicted`, `test_using_a_cursor_keeps_its_snapshot_alive`, `test_no_snapshot_is_kept_for_single_page_lists` |

### 6. Revisions, conflicts, no partial mutation

| Behavior | Tests |
| --- | --- |
| Missing `If-Match` is 428 for every mutating route and changes nothing | `test_missing_if_match_is_428_and_changes_nothing`, `test_missing_if_match_428_for_collections_and_cases` |
| Check order: 404, then 428, then 409, then validation | `test_428_precedes_body_validation_but_404_precedes_428`, `test_conflict_checked_before_body_validation` |
| Stale update, delete, collection and case mutations are 409 with `current_revision`; record unchanged | `test_stale_revision_is_409_with_current_revision`, `test_future_revision_is_also_a_conflict`, `test_stale_delete_is_409_and_keeps_record`, `test_stale_collection_and_case_mutations_are_409` |
| Each case mutation bumps the collection revision by exactly one | `test_every_case_mutation_bumps_collection_revision_by_one` |
| Failed mutations (duplicate, invalid, stale) change no revision, timestamp or content | `test_failed_mutations_do_not_change_revision_or_timestamps` |
| `updated_at` moves, `created_at` does not | `test_updated_at_changes_created_at_does_not` |

### 7. Atomicity under concurrent updates

| Behavior | Tests |
| --- | --- |
| 8 threads, same `If-Match`: exactly one 200, seven 409; final record equals the winner's | `test_concurrent_updates_same_revision_exactly_one_wins` |
| Concurrent deletes: one 204, rest 404 | `test_concurrent_deletes_exactly_one_succeeds` |
| Concurrent update vs delete: consistent outcome | `test_concurrent_update_and_delete_same_revision` |
| Concurrent case adds: one wins; revision 2, one case | `test_concurrent_case_adds_same_collection_revision` |
| Concurrent creates with the same name: one wins | `test_concurrent_creates_with_same_name_only_one_succeeds` |
| Retrying writers lose no update (revisions 2..N+1 all distinct) | `test_retried_updates_after_conflict_serialise_without_lost_updates` |

### 8. Deleting a collection and a program

| Behavior | Tests |
| --- | --- |
| Deleting a collection removes its cases; IDs do not resurface; same name gives a new record | `test_deleting_collection_removes_cases_and_ids_do_not_resurface` |
| Deleting a collection leaves another untouched | `test_deleting_one_collection_does_not_touch_another` |
| Deleting a program leaves case snapshots unchanged | `test_deleting_program_leaves_case_snapshots_unchanged`; live: `integration.test.js` "case snapshots survive deleting the program they were copied from" |
| Editing a program leaves case snapshots unchanged | `test_editing_program_does_not_change_case_snapshots` |

### 9. Studio-level integration demonstration

| Behavior | Tests |
| --- | --- |
| Save a program, edit, save, reload in a new session; program runs through LAMBDA3 (`720`) | `integration.test.js` "save a program, then reload it in a 'later browser session'" |
| Stale revision across two sessions never overwrites; reload resolves it | "stale revision across two sessions never overwrites silently" |
| Create and run a collection through real LAMBDA3: expected value, expected syntax error, expected type error, a failing case, and a case after the failure | "create a collection and run it through LAMBDA3: expected success and expected errors" |
| A timeout and an unexpected server error are failures, never a pass and never an expected error | "timeouts and unexpected server errors are failures…" (about 5 s: a real 5 s LAMBDA3 deadline) |
| Run inside pytest against a started server, nothing skipped | `test_client_integration::test_node_client_suite_against_live_server` |

### Client unit and UI tests (adapter, runner, controller, DOM)

| Behavior | Tests |
| --- | --- |
| Adapter: `If-Match` formatting, URL encoding, 204, cursor following, `ApiError`/`NetworkError` mapping | `adapter.test.js` (10) |
| Runner: matching rules, timeout/transport/server never match, one failure never stops the run, results tied to the snapshot (edits and reordering mid-run cannot mislabel) | `runner.test.js` (10), `studio.test.js` "edits and deletes during a run do not mislabel its results" |
| Controller: dirty tracking, stale-revision conflict keeps edits and server copy, reload, explicit overwrite, deleted-elsewhere, network error keeps edits, validation feedback, run only runs saved cases, double run ignored | `studio.test.js` (27) |
| UI: in-memory warning, unsaved badge, Save enabled only when dirty, focus survives typing, conflict panel, confirmations, PASS/FAIL table and summary, "edited since this run" | `ui.test.js` (12) |

### Contract and structure

| Behavior | Tests |
| --- | --- |
| Real responses and error bodies validate against `schema/openapi.yaml`; documented routes equal served routes | `test_openapi_conformance.py` (12) |
| `/rpc` and the studio page are served; path traversal refused; hostile source stored verbatim and never run | `test_host.py` (13) |
| The database package never imports LAMBDA3 | `test_host::test_database_package_does_not_import_lambda3` |

## Not covered

* Real-browser rendering and layout (the UI is tested in jsdom only).
* Multiple server processes or multiple users (single-process, single-user by design).
* Load or performance testing.

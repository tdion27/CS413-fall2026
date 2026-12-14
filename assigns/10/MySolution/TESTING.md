# Testing

How to run: `pytest` (Python, 362 tests; includes one test that starts the real
server and runs the Node suite against it) and `node --test client_tests/`
(browser client, 89 tests; the 11 that need a server skip when run alone).

## Observed results (this submission)

| Command | Result |
| --- | --- |
| `pytest -q` | **362 passed**, 0 failed, 0 skipped (about 15 s) |
| `node --test client_tests/` (no server) | 89 tests: 78 pass, 11 skipped (need a live server), 0 fail |
| same suite started by `tests/test_client_integration.py` against `app.py` | 89 tests: **89 pass**, 0 skipped, 0 fail |
| `openapi-spec-validator` on `schema/openapi.yaml` | valid OpenAPI 3.0 (run once by hand; not part of the suite) |

### Which tests use test-only helpers

* `tests/conftest.py` (`build_config`, `Clock`, `Client`): minimal Argon2 cost
  (8 KiB, 1 iteration) and generous rate limits so 362 tests are fast, and a
  controllable clock for expiry and throttle tests. **The Argon2id algorithm
  and the verification code are the real ones**; only the cost is lowered. The
  real cost (19 MiB, t=2) is exercised by the Node integration suite, which
  runs `app.py` with production settings, and was benchmarked by hand.
* `Database.before_commit` / `after_commit` hooks (production code, used only
  by tests) simulate a failed commit; `tests/crash_child.py` is a test-only
  subprocess that `os._exit`s around COMMIT.
* `client_tests/browser.js` (cookie jar + `Origin`) stands in for a browser's
  cookie handling because Node `fetch` has neither. `client_tests/fakes.js`
  and the scripted fetches in `auth.test.js` are unit-test doubles. **The
  integration demonstration uses none of them for passwords or LAMBDA3**: real
  Argon2 verification, real sessions, real `/rpc`.

## Requirement to test map

Test names are in the files shown (`T` = `tests/`, `C` = `client_tests/`).

| # | Requirement | Tests |
| --- | --- | --- |
| 1 | Registration validation, duplicates, length, blocklist, normalization, password change | T`test_auth.py`: `test_bad_usernames_rejected`, `test_username_is_trimmed`, `test_register_is_a_generic_acknowledgement`, `test_duplicate_username_keeps_the_original_password`, `test_password_length_bounds_in_code_points`, `test_64_plus_characters_are_not_truncated`, `test_oversize_password_rejected_before_hashing`, `test_blocklisted_passwords_rejected_with_message`, `test_password_containing_username_rejected`, `test_no_composition_rules_and_unicode_and_spaces_accepted`, `test_nfc_normalization_before_hashing`, `test_password_change_*` |
| 2 | Correct/wrong/unknown generic errors; malformed verifier fails closed; Argon2id with parameters; upgrade | `test_wrong_password_and_unknown_user_are_indistinguishable`, `test_bad_password_values_are_generic_failures`, `test_malformed_or_unsupported_verifier_fails_closed`, `test_non_argon2id_verifier_is_refused_even_if_valid`, `test_stored_verifier_is_argon2id_with_parameters`, `test_hash_is_upgraded_after_successful_login`; C`integration`: `wrong password and unknown user give the same generic error` |
| 3 | Session creation, cookie flags, rotation, expiry, logout/password-change revocation, restart | `test_login_sets_httponly_samesite_cookie_without_domain`, `test_secure_origin_uses_host_prefix_and_secure_flag`, `test_non_loopback_http_origin_is_a_config_error`, `test_only_a_hash_of_the_session_id_is_stored`, `test_login_rotates_session_and_revokes_the_old_one`, `test_idle_timeout_expires_session`, `test_absolute_timeout_expires_even_an_active_session`, `test_logout_revokes_server_side`, `test_password_change_rotates_session_and_revokes_others`, `test_sessions_survive_a_restart_because_they_are_durable`, `test_disabled_account_sessions_and_login_rejected` |
| 4 | Missing/malformed/expired/revoked rejection; no secret disclosure in responses or logs | `test_unknown_or_forged_session_cookie_is_401_json`, `test_malformed_cookie_values_are_401`, `test_unknown_api_paths_are_401_not_redirects`, `test_no_secrets_in_any_auth_response_or_log`; C`integration`: `no session identifier or CSRF token reaches studio state or browser storage` |
| 5 | CSRF + Origin for register, login, logout, password, every library mutation; reads do not mutate | `test_register_and_login_require_origin_and_csrf`, `test_anonymous_token_needs_its_cookie_context`, `test_anonymous_token_expires`, `test_every_state_change_needs_csrf_and_origin[...]` (11 routes), `test_csrf_failure_does_not_mutate`, `test_missing_session_beats_csrf_check_with_401`, `test_csrf_endpoint_for_signed_in_user_returns_session_token`; T`test_http_basics.py`/`test_pagination.py` (reads) |
| 6 | Every database route (incl. nested case routes) needs auth | `test_every_registered_api_route_is_protected_or_explicitly_public` (walks the Flask URL map), `test_every_protected_operation_documents_401` |
| 7 | No cross-account list/get/update/delete/inference; cursors and snapshots isolated | T`test_ownership.py`: `test_other_users_records_are_404_exactly_like_unknown_ids` (9 operations), `test_lists_show_only_own_records`, `test_names_are_unique_per_account_not_globally`, `test_capacity_is_per_account`, `test_cursors_are_bound_to_their_account`, `test_body_cannot_set_owner`, `test_ownership_survives_username_manipulation`; C`integration`: `one account cannot read another account's records over HTTP` |
| 8 | Assign09 behavior per account: validation, duplicates, revisions, conflicts, pagination, atomicity, snapshots | the roughly 225 retained Assign09 tests (`test_programs`, `test_collections_cases`, `test_validation`, `test_revisions_concurrency`, `test_pagination`, `test_http_basics`) now run through a signed-in client; `test_snapshots_expire_after_their_lifetime`, `test_oldest_snapshot_is_evicted`, `test_using_a_cursor_keeps_its_snapshot_alive`, `test_cases_keep_their_order_and_expected_json_roundtrips` |
| 9 | Throttling enforced, never a permanent lockout | `test_login_failures_are_throttled_then_recover`, `test_requests_during_a_lock_do_not_extend_it`, `test_lock_is_bounded_even_after_many_failures`, `test_unknown_usernames_throttle_the_same_way`, `test_address_key_throttles_spraying_across_usernames`, `test_registration_is_rate_limited`, `test_password_change_failures_are_throttled` |
| 10 | Restart persistence, interruption consistency, backup/restore/integrity | `test_data_survives_restart`, `test_failed_commit_leaves_the_prior_state_and_is_not_reported_as_saved`, `test_case_mutation_is_all_or_nothing_inside_the_store`, `test_process_killed_around_commit_is_consistent[before/after]` (subprocess killed with `os._exit`), `test_backup_is_outside_live_db_private_and_secret_free`, `test_backup_refuses_the_live_file_or_overwrite`, `test_restore_brings_back_data_and_revokes_sessions`, `test_restore_is_validated_before_touching_live_data`, `test_restore_refuses_while_a_write_is_in_flight`, `test_restore_cannot_detect_an_idle_open_service`, `test_command_line_roundtrip`, `test_integrity_check_and_wal_settings`, `test_database_refuses_a_newer_schema`, `test_foreign_keys_enforced_and_data_scoped_in_schema` |
| 11 | Studio demo: password-authenticated, LAMBDA3-backed; unsaved edits survive an auth failure | C`integration`: `save a program, then reload it in a 'later browser session'`, `create a collection and run it through LAMBDA3: expected success and expected errors` (value, syntax, type, wrong expectation), `unsaved edits survive a revoked session; the user signs in again and saves`; C`auth.test.js`: `401 keeps every unsaved edit...`, `signing in again as the same user keeps the drafts...`, `a failed re-sign-in shows the error...`, `signing in as a different account never carries saved records across`, `UI: the session-expired dialog sits over the editor...` |
| - | API contract matches code | `test_documented_routes_match_the_implementation`, `test_responses_conform`, `test_auth_responses_conform` |
| - | Public pages, CSP, /rpc stays public and cookie-free | `test_signin_and_register_pages_are_public_with_strict_csp`, `test_pages_contain_no_inline_script_or_secrets`, `test_rpc_stays_public_and_cookie_free`, `test_database_package_does_not_import_lambda3` |
| - | Browser adapters: CSRF header on writes only, refresh-and-retry once, 401 handling, Retry-After | C`auth.test.js` (adapter and storage tests) |

## Demonstration flow (run by `tests/test_client_integration.py`)

Register a fresh account, sign in (real Argon2id, real session cookie), save
and reload a program, check it through the real LAMBDA3 service (`fact(6)` is
`720`), create a collection with a value case, a syntax-error case, a
type-error case, a deliberately wrong expectation and a case after the failure,
run it, and observe `PASS` for four and `FAIL` for the wrong expectation
(`{total: 5, passed: 4, failed: 1}`), each result tied to its case ID and
source snapshot.

## What was not verified (honest gaps)

* **No manual browser session.** The studio UI was exercised in jsdom and
  through the real adapters against the real server, but I did not open it in
  Chrome/Firefox/Safari, so visual layout of the new sign-in pages and the
  expired-session dialog, real password-manager autofill, and real cookie
  behavior (including Safari's treatment of `localhost`) are unchecked.
* **HTTPS path is tested only structurally**: `__Host-` names and the `Secure`
  flag are asserted on a configured `https://` origin through the Flask test
  client; no real TLS terminator was used.
* **Crash tests kill a Python process with `os._exit` at the commit hook**.
  They do not cut power or kill the OS, so they cannot prove the underlying
  `fsync` behavior; that rests on SQLite's documented WAL + `synchronous=FULL`.
* **Restore does not detect an idle running service.** Found during the video
  demo: restore ran successfully while the server was up but idle, because the
  guard only fails when a writer is active. Behaviour is now documented and
  pinned by `test_restore_cannot_detect_an_idle_open_service`; stopping the
  service first is a manual step. The restored data was still valid and
  sessions were cleared, but running it against a live service is unsupported.
* **Backup under concurrent write load** was exercised while the service
  holds the database open, but not with sustained concurrent writers.
* **Argon2 at full cost inside pytest** is not used (speed); the Node
  integration suite runs it at full cost.
* Throttling uses a fake clock; no real-time wait was tested.
* **Public deployment bonus** not attempted, so there are no outside-network
  checks.
* The one warning in the Python run comes from Werkzeug's test client: the
  deliberately oversized (5000-byte) cookie used in
  `test_malformed_cookie_values_are_401[junk2]`. It is expected.

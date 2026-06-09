# Bring-Up Session Log - 2026-06-09

This log summarizes the stabilization work for the current branch. It records
final evidence and remaining limitations; it is not a full local terminal
transcript.

## Final State

- Core BA simulation workflow works from the documented command path.
- Web UI starts locally and is reachable through this machine's Tailscale IP
  during verification.
- The main webpage workflow works end to end: create BA experiment, click
  Start, poll backend, and inspect generated result files.
- The bounded Apollo short-route workflow works end to end through the webpage:
  create Apollo experiment, click Start, poll backend, and inspect generated
  route-only result files.
- Automated backend, frontend unit, frontend build, and Playwright E2E checks
  pass, including an opt-in live Apollo/CARLA webpage E2E.
- Apollo is not claimed as generally working. The bounded Apollo short-route
  `sim_runner.py --agent apollo` and webpage smoke now complete on this branch
  when the external runtime dependencies are present and the tracked Leaderboard
  patch in `patches/leaderboard/apollo_agent_capco.patch` is applied.
  Medium/default Apollo routes still need dedicated simulator/planning
  lifecycle work.

## Major Changes

- Replaced hard-coded local runtime paths with project-relative defaults in
  `env_config.json` and backend/simulation config loading.
- Fixed launcher scripts so they preserve runtime environment overrides, resolve
  relative paths correctly, discover the CARLA Python egg dynamically, and pass
  Leaderboard arguments through `conda run -n lb -- python`.
- Added `scripts/apply_runtime_patches.sh` and
  `patches/leaderboard/apollo_agent_capco.patch` so ignored external dependency
  edits are reproducible from a clean checkout.
- Hardened `sim_runner.py` so invalid simulator runs are not reported as valid
  successes. Invalid results now include `valid_result`,
  `simulation_exit_code`, and `invalid_reason`, and are not eligible for best
  solution selection.
- Added route-only random-search handling for no-scenario Apollo smoke routes.
  A successful Leaderboard checkpoint is accepted as a valid route-only result
  when no fuzzable parameters and no epoch metrics exist.
- Hardened `ExperimentService` lifecycle handling: serialized start capacity,
  returned updated start/stop statuses, process-group cleanup on cancel/failure,
  and failed status when a subprocess exits nonzero or writes invalid result
  files.
- Fixed REST and WebSocket log lookup to use configured project output paths and
  service-recorded experiment output directories.
- Fixed repeat SQLite migration startup probes so current schemas do not log
  duplicate-column warnings.
- Added frontend endpoint resolution so the browser targets the current page
  host on backend port `8089`, which supports Tailscale access without
  `localhost:8089` calls.
- Fixed the legacy `/api/results/files/{experiment_id}` endpoint so result file
  listings serialize `FileInfo` models instead of returning HTTP 500 after a
  completed run.
- Added focused backend tests, frontend utility tests, and a Playwright E2E test
  that covers experiment creation and Start through the page.
- Added an opt-in live Playwright E2E test for the Apollo short-route web
  workflow.
- Updated setup, run, test, troubleshooting, and current-status docs.

## Final Verification

Direct core simulation smoke:

```bash
timeout 900 env -u PYTHONPATH conda run --no-capture-output -n capco \
  python src/simulation/sim_runner.py 1 \
  --method random --iterations 1 --route-file default \
  --timeout 300 --headless --agent ba
```

Result: exited 0. Output directory:
`output/fuzzing_default_1_random_20260609_173320`.

Evidence from `fuzzing.log` and result files:

- `Simulation completed successfully.`
- `Valid runs: 1`
- `Successful runs: 1`
- `best_solution.json`: `best_reward=1.44`, `collision_found=false`,
  `total_iterations=1`.

Apollo short-route smoke:

```bash
CAPCO_APOLLO_AGENT_LOG="$PWD/output/apollo_short_smoke_20260609_201536_route_only.log" \
  timeout 1000 env -u PYTHONPATH conda run --no-capture-output -n capco \
  python src/simulation/sim_runner.py 1 \
  --method random --iterations 1 \
  --route-file capco_route1_short_no_scenarios \
  --timeout 700 --headless --agent apollo
```

Result: exited 0. Output directory:
`output/fuzzing_capco_route1_short_no_scenarios_1_random_20260609_201537`.

Evidence from `fuzzing.log`, `experiment_results.csv`, `best_solution.json`,
and `dependencies/leaderboard/results.json`:

- `Simulation completed successfully.`
- `Valid runs: 1`
- `Successful runs: 1`
- `leaderboard_entry_status=Finished`
- `leaderboard_status=Perfect`
- `leaderboard_route_score=100`
- `simulation_exit_code=0`
- `valid_result=True`
- `best_solution.json`: `best_reward=1000.0`, `best_parameters={}`,
  `collision_found=false`, `total_iterations=1`.

Tailscale web workflow:

- Tailscale IP used for verification: `100.107.200.30`.
- Backend command shape: `uvicorn main:app --app-dir src/backend --host 0.0.0.0 --port 8089`
  with `FUZZING_ALLOWED_ORIGINS` including `http://100.107.200.30:3000`.
- Frontend command: `npm --prefix src/frontend run preview -- --host 0.0.0.0 --port 3000`.
- Health: `curl -fsS http://100.107.200.30:8089/health` returned
  `{"status":"healthy","version":"1.0.0"}`.
- Frontend: `curl -fsSI http://100.107.200.30:3000` returned `HTTP/1.1 200 OK`.
- CORS preflight from `http://100.107.200.30:3000` returned `HTTP/1.1 200 OK`
  with matching `access-control-allow-origin`.
- Browser workflow created experiment `183725cc-0b61-4104-b22c-49636d0e0c33`,
  clicked Start, and reached backend status `completed`.
- Web output directory: `output/fuzzing_default_1_random_20260609_173849`.
- Web output evidence: `best_reward=1.0`, `collision_found=false`,
  `leaderboard_status=Perfect`, `leaderboard_success=True`, `Valid runs: 1`,
  `Successful runs: 1`.
- Browser request audit: no HTTP or WebSocket backend request targeted
  `localhost:8089`.

Apollo Tailscale web workflow:

```bash
CAPCO_RUN_LIVE_APOLLO_E2E=1 \
E2E_BASE_URL=http://100.107.200.30:3000 \
CAPCO_LIVE_APOLLO_MAX_WAIT_MS=960000 \
npm --prefix src/frontend run test:e2e -- e2e/apollo-live-smoke.spec.ts --project=chromium
```

Result: passed, `1 passed (2.4m)`.

Evidence:

- Browser created Apollo experiment `af0a82b6-5f80-4548-a251-5082f24506c9`
  through `http://100.107.200.30:3000`.
- Backend command:
  `sim_runner.py 1 --method random --iterations 1 --route-file capco_route1_short_no_scenarios --timeout 700 --seed 42 --reward-function ttc --agent apollo --headless`.
- Backend status: `completed`, `current_iteration=1`, `total_iterations=1`,
  `best_reward=1000.0`, `error_message=null`.
- Output directory:
  `output/fuzzing_capco_route1_short_no_scenarios_1_random_20260609_203407`.
- `experiment_results.csv`: `leaderboard_success=True`,
  `leaderboard_entry_status=Finished`, `leaderboard_status=Perfect`,
  `leaderboard_route_score=100`, `simulation_exit_code=0`,
  `valid_result=True`.
- `best_solution.json`: `best_reward=1000.0`, `best_parameters={}`,
  `collision_found=false`, `total_iterations=1`.
- `/api/results/files/af0a82b6-5f80-4548-a251-5082f24506c9` returned
  `fuzzing.log`, `best_solution.json`, `search_history.csv`, and
  `experiment_results.csv`.
- Browser request audit in the live E2E found no `localhost:8089` backend
  calls.

Automated checks:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 conda run --no-capture-output -n capco pytest tests -q
npm --prefix src/frontend run type-check
npm --prefix src/frontend test -- --run
npm --prefix src/frontend run build
npm --prefix src/frontend run test:e2e
CAPCO_RUN_LIVE_APOLLO_E2E=1 E2E_BASE_URL=http://100.107.200.30:3000 CAPCO_LIVE_APOLLO_MAX_WAIT_MS=960000 npm --prefix src/frontend run test:e2e -- e2e/apollo-live-smoke.spec.ts --project=chromium
./scripts/apply_runtime_patches.sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 conda run --no-capture-output -n capco pytest tests/test_apollo_runtime_validation.py -q
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 conda run --no-capture-output -n capco pytest tests/test_results_file_routes.py -q
git diff --check
```

Final results:

- Python tests: `56 passed, 47 warnings`.
- Frontend unit tests: 3 files / 7 tests passed.
- Frontend build: pass; warning only that Browserslist data is stale.
- Playwright E2E: default suite `1 passed, 1 skipped`; opt-in live Apollo E2E
  `1 passed (2.4m)`.
- Runtime patch script: pass; reported the Leaderboard patch was already
  applied in this local dependency checkout.
- Apollo runtime validation tests: `7 passed`.
- Results file route regression test: `1 passed`.
- `git diff --check`: pass.
- Disk check: 478G available on `/`.
- Final listener check after simulations: backend on `0.0.0.0:8089`, frontend
  on `0.0.0.0:3000`, and no CARLA ports open on `2000`, `2001`, or `2002`.

## Remaining Limitations

- Existing Pydantic v2 and SQLAlchemy deprecation warnings remain in test output.
- `npm install` reports existing transitive dependency audit findings. They were
  not force-upgraded to avoid broad dependency churn.
- Apollo medium/default routes are not certified on this branch. The verified
  Apollo path is the short no-scenario route-only smoke, not a scenario-bearing
  Apollo fuzzing campaign.
- The Apollo short-route path depends on external CARLA/Apollo/Leaderboard
  runtime checkouts and applying `scripts/apply_runtime_patches.sh`; those
  large dependencies remain intentionally ignored by git.

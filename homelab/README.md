# Homelab fork of Endurain

This is John's fork of [endurain-project/endurain](https://github.com/endurain-project/endurain),
for features the training-analysis project needs that upstream will not build (upstream is in
a declared feature freeze, with its roadmap on social/ActivityPub). It runs in production on
the homelab Mac mini at `https://tempo.thegainzlab.com` and `https://tempo.thegainzlab.dev`.

**Two repos, split by where a fix lands.** This repo holds the app. The deployment — compose
file, `.env` template, nginx vhosts, backups, Gatus and Healthchecks — lives in
[`johntevans/homelab-ops`](https://github.com/johntevans/homelab-ops) under
`mac-mini/endurain/`, and its README is the operational reference (Garmin linking traps, the
`.dev` hostname trick, the import bugs found during the Strava backfill). A feature is fixed
here; a port, env var or vhost is fixed there.

Everything the fork adds lives under `homelab/`, in `backend/app/homelab/` (fork backend code
and its database migrations; the image only ships `backend/`), in
`frontend/src/features/activityTags/`, `frontend/src/features/trainingLog/`,
`frontend/src/features/lapIntensity/`, `frontend/src/features/lapPauses/`,
`frontend/src/features/trainingLoad/` and `frontend/src/features/trainingPlan/` and their
`activityTags.json` / `trainingLog.json` / `lapIntensity.json` / `lapPauses.json` /
`trainingLoad.json` / `trainingPlan.json` locale files,
in `frontend/src/features/gearMileage/`, `frontend/src/features/healthCharts/`,
`frontend/src/features/activityGap/` and `frontend/src/features/streamAxis/` (with its
`streamAxis.json` locale file), in `frontend/vite.config.homelab.ts`, in `backend/app/.gitignore`, in
`.github/workflows/homelab-image.yml` and in `CLAUDE.md`. Keep it that way where possible:
**a new file never conflicts with an upstream merge; an edit to an upstream file can.** The
unavoidable edits to upstream files are small and marked with a `homelab fork` comment, so
`git grep -il "homelab fork" -- backend/app frontend/src` lists the upstream files to check after
a merge.

## Branches

| Branch | What | Rules |
|---|---|---|
| `homelab` | **the default branch**, and what production runs | Started at upstream `v0.19.3` (the deployed release). Commit here, push, CI builds the image |
| `master` | a clean mirror of upstream `master` | Never commit to it. Update with `git fetch upstream && git push origin upstream/master:master` |

The `upstream` remote is fetch-only: its push URL is set to `DISABLE`, so nothing from this
checkout can be pushed to endurain-project (GitHub would refuse anyway; this account has read
access only there). In a fresh clone, set it up again with
`git remote add upstream https://github.com/endurain-project/endurain.git && git remote set-url --push upstream DISABLE`.
Contributions to upstream go only through a pull request opened on purpose.

**Take upstream releases by MERGING a tag, never by rebasing:**

```sh
git fetch upstream --tags
git checkout homelab && git merge v0.20.2     # resolve, run tests, push
git push origin v0.20.2                       # the tag too: CI names the image after it
```

CI's checkout sees only the fork's tags, so a merged upstream tag that is not pushed to
`origin` builds the image under the previous one: the first v0.20.2 build was pushed as
`v0.19.3-homelab-35f1ca2`, and `homelab/deploy`, which works the tag out locally, could not
find it. Push release tags only, not betas: `git describe` would pick those up too.

Rebasing rewrites the commits that deployed images were built from — each image carries its
commit in `org.opencontainers.image.revision` — and needs a force-push. Merging keeps every
deployed revision reachable. Read the release notes first; a release that says "back up your
DB" means a schema migration (see Database below).

### Upstream v0.20

`homelab` took upstream **v0.20.2** on 2026-11-18 (with v0.19.4, v0.20.0 and v0.20.1). v0.20.0
moved every domain package under `backend/app/modules/` (`modules.activities.activity.models`,
not `activities.activity.models`) and split activities into services, events and background
jobs. What that changed for the fork:

- **Logging.** `core.logger.print_to_log` is gone; fork modules log through
  `logger = core_logger.get_logger(__name__)`. Production still writes JSON lines with the same
  messages to `logs/app.log`, which homelab-ops' `hc-endurain-garmin.sh` reads.
- **httpx.** Upstream dropped Apprise, which was what put `httpx` in the image, and uses
  `httpx2`. The Eight Sleep and Withings clients `import httpx2 as httpx`.
- **Activity lists.** `GET /activities` and `/activities/users/{id}` return a page with its
  total; the separate count endpoint is gone. `?tag=` is applied in
  `_apply_user_activity_filters`, which every list, page and count query shares.
- **Visibility.** `_visible_to_requester_condition` now takes the requester's accepted followee
  ids (`followers_integration.list_accepted_followee_ids`), not a user id. Passing a user id
  raises nothing and answers wrongly.
- **Laps are paged** (200 a page by default). GAP is attached in the laps service by
  `homelab/lap_gap.py`, anchored to the activity's first lap so a later page still lines up
  with the streams.
- Upstream's architecture test `test_outsiders_use_the_published_surface` exempts `homelab.*`,
  which reads upstream tables by design (Database below).
- **Backend tests**: upstream pins uv 0.12.24 (`required-version`), so with another uv run
  `uvx uv@0.12.24 sync ...`. Run pytest from `backend/`, not `backend/app`: the architecture
  tests use paths relative to it.

**Deploying the first v0.20 image** was tried on a copy of production (the 2026-11-18 dump and
`backend/data`) on an isolated Docker network:

- **`.env` first.** Delete `RATE_LIMIT_STORAGE_URI` and `AUTH_SECURITY_STORAGE_URI`: v0.20
  refuses to start while either is set. Do not move the value to `REDIS_URL`, as upstream's
  message suggests: the default image has no Redis client and stops with `'redis' prerequisite
  not available` (that needs `--build-arg PYTHON_EXTRAS=distributed` in the CI build). Without
  Redis, rate limits and login lockout live in process memory, the same protection with one
  worker but reset on restart, and the `redis` service is unused. `homelab/deploy` refuses to
  run while any of these, or `REDIS_URL`, are in `.env`.
- **It rewrites files, not just the DB.** Upstream's schema migrations took about 1 s and the
  fork's chain ran nothing (still `hl0008`), but data migration 8 converted the 1,456 activity
  thumbnails in `backend/data` to WebP in 2 min 22 s. Startup completed after 2 min 25 s, with
  no warnings or errors. Copy `backend/data` first; on macmini an APFS clone is instant:
  `cp -cR ~/Server/endurain/backend/data ~/Server/endurain/backend/data.pre-v0.20`.
- **Rollback.** Upstream's `ghcr.io/endurain-project/endurain:v0.20.2@sha256:045af8835f82df64203b4e025baa2c603512da9c2e17babd0044533452cc20d6`
  started on the migrated copy in 8 s. Going back to any v0.19.3-based image, the fork's
  included, needs the pre-deploy dump restored AND `backend/data` put back (upstream's release
  notes say the same).
- **Reverse geocoding.** v0.20 adds an hourly backfill for GPS activities with no city, town or
  country: 290 in the copy, looked up at Nominatim's 1 request a second, 200 an hour.
- Since v0.20.2 a login without the `X-Client-Type` header is a 400, not a 401, so the deploy
  probe sends one.

**Bug fixes that upstream would want go upstream.** Branch from `upstream/master`, open a PR
against endurain-project, and the fix comes back with the next release tag; every one merged is
one fewer diff to carry. Candidates found so far, documented in homelab-ops
`mac-mini/endurain/README.md`: TCX lap pace stored in km/h (3.6× too fast), one bad file
silently ending a Strava bulk import, `tcxreader`'s `only_gps=True` dropping indoor sessions,
and a fractional FIT `total_ascent` failing the `int` schema. Also the installed PWA never
reloading onto a new deploy: the injected `registerSW.js` only registers the worker, so the
open page keeps the old bundle (an iOS home-screen app resumes rather than reloads, so it
showed old frontends for days). The fork registers from the bundle instead
(`frontend/src/lib/registerServiceWorker.ts`, `injectRegister: false`): it reloads when a new
worker takes over and checks for one whenever the app returns to the foreground. If one is needed in production
before upstream releases it, cherry-pick it onto `homelab`; git drops the duplicate on the next
merge.

## The database: the one decision that is hard to undo

The backend runs `alembic upgrade head` on every start (`main.py`, `_run_alembic_migrations`).
If the fork adds a revision to upstream's chain:

- **Upstream's image can no longer start against the database.** Its Alembic does not know the
  fork's revision and refuses to run, so "roll back to vanilla Endurain" stops being a digest
  change.
- **Upstream's next migration branches from the same parent**, giving two heads to merge on
  every release that touches the schema.

So, for fork features:

1. **Never add a revision to `backend/app/alembic/versions/`, and never alter an upstream table.**
2. Store fork data in **fork-owned tables in their own Postgres schema** (e.g. `homelab`),
   keyed to upstream ids (`activities.id`, `users.id`). Upstream never sees them, so the
   upstream image keeps working against the same database.
3. Manage that schema with **a second Alembic environment** (its own `script_location` and
   `version_table`), run at startup after upstream's. See below.
4. Derived numbers (training load, PRs, pace zones) that can be recomputed from upstream's
   tables are better computed than stored. A table you don't create is one you never migrate.

### The `homelab` schema and its Alembic environment

| Piece | Where |
|---|---|
| Fork models (own `HomelabBase`, `MetaData(schema="homelab")`) | `backend/app/homelab/database.py`, `backend/app/homelab/*/models.py` |
| Alembic environment (`env.py`, revisions in `versions/`) | `backend/app/homelab/alembic/` |
| Version table | `homelab.alembic_version` (upstream's stays `public.alembic_version`) |
| Startup hook | `homelab.db_migrations.run_homelab_migrations()`, called in `main.py` right after `_run_alembic_migrations()` |
| CLI config (not read at runtime) | `backend/app/homelab/alembic.ini` |

- **Startup.** `main.py` runs upstream's `alembic upgrade head`, then the fork's. Like
  upstream's, a failure aborts startup. `env.py` creates the `homelab` schema if it is missing
  (the version table lives in it), so the first start of a fork image against a production copy
  that has never seen the fork just works; `hl0001` also runs `CREATE SCHEMA IF NOT EXISTS`.
  `docker/Dockerfile` copies all of `backend/app`, so the environment ships in the image.
- **Fork models use their own declarative base**, not `core.database.Base`, so upstream's
  autogenerate and `create_all` never see them. A foreign key into upstream's tables (e.g.
  `activities.id ... ON DELETE CASCADE`) can't be declared on such a model; write it by hand in
  the migration. The fork `env.py` limits autogenerate to the `homelab` schema and ignores those
  hand-written FKs, so `alembic check` stays clean.
- **Rolling back to vanilla Endurain** keeps working: upstream's image ignores the `homelab`
  schema. To remove the fork's data entirely: `DROP SCHEMA homelab CASCADE`.
- **Backups**: the nightly `pg_dump` dumps the whole database, `homelab` included.

**Adding a revision.** Use readable ids (`hl0002`, `hl0003`, ...). From `backend/app`, with a
database to compare against (the dev stack, or a throwaway Postgres):

```sh
uv run --no-sync alembic -c homelab/alembic.ini revision --rev-id hl0002 -m "what changed"
# or, with DB_* env vars pointing at a database at the current head:
uv run --no-sync alembic -c homelab/alembic.ini revision --autogenerate --rev-id hl0002 -m "..."
uv run --no-sync alembic -c homelab/alembic.ini check      # model vs database
```

Every table and index takes `schema="homelab"`; never reference upstream tables except by
foreign key. `backend/tests/homelab/test_migrations.py` checks the chain and the SQL it emits.
The backend tests run on SQLite, where `ATTACH DATABASE ':memory:' AS homelab` stands in for
the schema (see `backend/tests/homelab/test_activity_tags.py`).

**Tables so far:**

| Table | Holds | Revision |
|---|---|---|
| `homelab.activity_tags` | Activity tags: `(activity_id → activities.id ON DELETE CASCADE, tag ∈ race/workout/long_run/nsm_short/nsm_medium/nsm_long/daniels_2q, created_at)`, PK `(activity_id, tag)` | `hl0001`, CHECK widened by `hl0002` and `hl0008` |
| `homelab.lap_intensity_overrides` | The owner's lap intensity corrections: `(lap_id → activity_laps.id ON DELETE CASCADE, intensity ∈ FIT's active/interval/warmup/cooldown/recovery/rest/other, updated_at)`, PK `lap_id` | `hl0003` |
| `homelab.training_load_settings` | The owner's Intervals.icu thresholds: `(user_id → users.id ON DELETE CASCADE, resting_hr, threshold_hr, max_hr, threshold_pace s/km, updated_at)`, PK `user_id` | `hl0004` |
| `homelab.threshold_paces` | The owner's threshold pace over time: `(user_id → users.id ON DELETE CASCADE, effective_from date, threshold_pace s/km, source, source_activity_id)`, PK `(user_id, effective_from)` | `hl0010` |
| `homelab.activity_loads` | Cache of each activity's training load: `(activity_id → activities.id ON DELETE CASCADE, load, source ∈ pace/hr/none, pace_load, hr_load, activity_type, computed_at)`, PK `activity_id` | `hl0004` |
| `homelab.sleep_hrv` | Nightly HRV from Eight Sleep: `(user_id → users.id ON DELETE CASCADE, date, hrv_ms, avg_7d_ms, baseline_ms, range_low_ms, range_high_ms, source)`, PK `(user_id, date)`. Rebuilt by the sync's daily history run | `hl0005` |
| `homelab.withings_tokens` | One row per user who linked Withings: `(user_id → users.id ON DELETE CASCADE, withings_userid, access_token, refresh_token, expires_at, scope, updated_at)`, both tokens Fernet-encrypted with `FERNET_KEY`. Dropping it only unlinks Withings | `hl0007` |
| `homelab.sleep_heart_rate` | Nightly sleeping heart rate from Eight Sleep, same shape in bpm: `(user_id, date, hr_bpm, avg_7d_bpm, baseline_bpm, range_low_bpm, range_high_bpm, source)`, PK `(user_id, date)`. `hr_bpm` duplicates `health_sleep.resting_heart_rate`; the rest has no upstream column | `hl0006` |
| `homelab.activity_gaps` | Each run's grade-adjusted pace: `(activity_id → activities.id ON DELETE CASCADE, gap_pace s/m like activities.pace, status ∈ ok/indoor/no_data, activity_type, computed_at)`, PK `activity_id`. A cache; `gap_pace` is null unless `status` is `ok` | `hl0009` |
| `homelab.training_plans` | Uploaded training plans: `(id, user_id → users.id ON DELETE CASCADE, slug, name, start_date, end_date, race_date, document JSONB, uploaded_at)`, unique `(user_id, slug)`. The plan is the validated document; progress is never stored | `hl0011` |

**Lap intensity and training-log quality.** A lap's effective intensity is its override, else
the recorded `activity_laps.intensity`, else `active` (FIT's default, what a lap of an
unstructured run is). The default is applied when reading, not written into upstream's table,
so the ~7,000 laps imported without an intensity (GPX, TCX, Strava) need no backfill and stay
as imported. The training log's quality time, distance and elevation are the laps with an effective
intensity of `active` or `interval` (Garmin marks structured reps `active` and every lap of a
free run `interval`), counted only for activities tagged race, workout or NSM; such an activity
with no laps counts whole. Quality elevation is those laps' `total_ascent` (the activity's
`elevation_gain` when it has no laps); a lap without a recorded ascent adds nothing.
A long run counts only when it is also tagged workout.
With the Time measure, the log also shows **aerobic time**: every activity except workout,
yoga, strength training, CrossFit, HIIT and physical therapy (types 10, 14, 19, 20, 46, 1001;
`NON_AEROBIC_TYPES` in `features/trainingLog/utils/trainingLog.ts`). **Quality % is quality
over aerobic time**, not over the total, so strength sessions don't dilute it (for distance and
elevation the aerobic and total are the same). Both follow the
sport filter: tick Run and aerobic time is running time. The Measure pulldown picks the metric
and how quality shows in one go (Time – Quality Time / Percent, Distance – Quality Miles /
Percent, Elevation – Quality Feet / Percent), stored as `?metric=` and `?quality=percent`. The log's filters are saved in
the browser (`endurain:trainingLog:settings`, cleared on logout) and restored when the page is
opened without any; a link that names a filter wins. Safari draws a native `<select>` shorter
than the menu buttons beside it unless it has `appearance-none` (upstream's `Select` doesn't, so
every native select in the app is short there); `TrainingLogSelect.vue` adds it for the log.

**Work intervals (the activity page's Workout tab).** For a structured session, the Workout tab
shows the laps grouped as Garmin's Intervals tab does with its step filter on Run, instead of
upstream's list of planned FIT steps. Consecutive laps with an effective intensity of `active` or
`interval` form one interval (a 10-minute rep auto-lapped at the mile is one row with its two
laps under it); any other intensity ends it. Each interval row sums time and distance, takes
pace as time over distance, and averages GAP, heart rate and cadence by time; a total row closes
the table. Times show tenths, so the laps visibly add up. The tab appears only when the laps mix
work and non-work intensities, the work covers distance, and the sport is not swimming; strength
sessions keep upstream's sets table. Grouping follows the owner's intensity overrides. Code:
`frontend/src/features/lapIntensity/utils/intervals.ts` and `components/WorkoutIntervalsTable.vue`;
the tab wiring in `ActivityDetailView.vue` is marked `homelab fork`.

**Paused laps.** A lap the watch was paused during (elapsed time at least 1 s over lap time) has
a ⚠️ left of its avg pace on the Laps and Workout tabs, with the pause's length on hover; on the
Workout tab its interval has one too, and the total row never does. Upstream's Time column showed
elapsed time while a device's lap pace is over lap (timer) time, so the two disagreed on a paused
lap. The fork shows lap time, with Elapsed beside it as the last two columns, and totals, paces
and averages over lap time: the Active total line, the Workout tab's rows and its cumulative time.
The data cannot tell a manual pause from auto-pause, Zwift's timer stops count, and laps from
Strava's API carry moving time as lap time, so a stop would be flagged there without a pause. Code:
`frontend/src/features/lapPauses/`; computed from the lap, nothing stored.

The tag keys match Strava's run `workout_type` (1 race, 2 long run, 3 workout). A later
Strava-sourced comparison should store Strava's value in its own table (for example
`homelab.activity_strava_workout_type`) rather than as rows here, so the user's own tags and
Strava's stay separately comparable.

### Grade-adjusted pace (GAP)

Each run's GAP, shown as a tile beside Avg pace on the activity page (not on the home feed,
which shares the tile grid) and stored in `homelab.activity_gaps` for other workspaces. Code in
`backend/app/homelab/activity_gap/` and `frontend/src/features/activityGap/`.

- **Rule.** GAP is `activities.pace` divided by the run's grade-adjusted to actual distance
  ratio, from the laps' Strava-curve model (`activity_laps/gap.py`). Starting from the recorded
  pace keeps both on timer time, so they differ only by the hills. Training load's GAP speed is
  over moving time (Intervals' rule), so the two differ on a run with long stops: id 895 (7:57/mi,
  15 min stopped) is 7:56 here and 7:04 there. The owner chose timer time on 2026-11-22.
- **No GAP** (null, no tile) for indoor runs (types 3 and 40, and tracker `zwift`: the 102 Zwift
  runs of 2023-24 are typed as ordinary runs with the virtual course's elevation), and, as
  `no_data`, for a run with no GPS track, no speed or elevation stream, or a speed stream that
  covers under 90% of its distance (ids 1858 and 2134). Walks and hikes have no row.
- **Checked on 2026-11-22** on a copy of production: 1,157 of 1,446 runs have one. It is 1-2 s/mi
  quicker than pace on a typical run, 31 s/mi on `50m Hilly` (id 2462, 10:11 to 9:40).
- **Filled without anyone opening a run.** `sync.py` computes missing rows, and rows whose
  activity changed type, at startup (the first start does all history in a few seconds) and every
  5 minutes. The owner's activity page also computes a missing row. To recompute everything,
  `DELETE FROM homelab.activity_gaps`; do that after rewriting speed streams
  (`fit_speed_backfill`).
- **Other viewers** see it when pace, speed and elevation are all visible to them.
- **From another workspace**, one join (seconds per mile; the local-time and read-only rules are in that
  workspace's docs):

  ```sql
  SELECT a.id, a.name, a.pace * 1609.344 AS pace_s_mi, g.gap_pace * 1609.344 AS gap_s_mi
  FROM activities a LEFT JOIN homelab.activity_gaps g ON g.activity_id = a.id
  WHERE a.activity_type IN (1, 2, 3, 34, 40);
  ```

  Over the API it is `GET /api/v1/homelab/activity_gap?activity_id=`.
- **Upstream edits**: job registration in `main.py`, an `after-<tile>` slot in
  `ActivityMetricsGrid.vue`, and its use in `ActivityDetailView.vue`.

### Training load (Intervals.icu-style)

Phase 1 of reproducing Intervals.icu's fitness and fatigue: a load per activity, shown as a
**Load** tile on the activity page (owner only) and as a weekly total and per-activity value in
the training log. Code in `backend/app/homelab/training_load/` (`calculate.py` holds the rules)
and `frontend/src/features/trainingLoad/`.

- **Rules, matched to the owner's Intervals.icu account** (Run load priority "Pace, HR, Power",
  threshold pace 7:00/mi, threshold HR 159, max 175, resting 43). Runs (types 1, 2, 3, 34, 40)
  score **pace load** = timer hours × (GAP speed ÷ threshold speed)² × 100, with GAP from the
  Strava-curve model in `modules/activities/activity_laps/gap.py` over the moving samples. Timer time,
  not moving time: Intervals counts standing with the timer running. Other sports score **HR
  load** (HRSS: per-second Banister TRIMP ÷ one hour at threshold HR × 100). Workout, yoga,
  strength and physical therapy show **Load 0** with the HR load beside it, as Intervals does.
- **Checked on 2026-10-22** against Intervals' values for Sep 21 – Oct 17: 15 of 23 runs exact,
  7 within ±1 (ours tends low; hilly runs differ most, probably Intervals' elevation
  correction), one off by 2; 8 of 9 strength/prehab HR loads exact; weekly totals 407/426/402/463
  against Intervals' 407/425/404/466.
- **Not covered yet:** power load. Intervals would score virtual rides by power if a Ride FTP is
  set; here they get HR load.
- **Cache, not source data.** `homelab.activity_loads` is rebuilt from upstream's tables and
  the settings. Readers (`crud.ensure_loads`, called by the training log and the activity
  endpoint) compute rows that are missing, or stale because the settings or the activity's type
  changed, at most 50 per request. So new imports need no hook in upstream's import code.
- **Threshold pace changes over time.** `homelab.threshold_paces` holds the owner's threshold
  pace from each race or time trial on (VDOT-derived, imported 2026-11-28 from a CSV covering
  CIM 2021 to the 2026-09-21 5k time trial). A run uses the row in effect on its local date;
  one before the first row uses the first row's pace (CIM 2021's 7:08/mi covers Aug–Dec 2021).
  Without rows, runs use the settings' single pace. Heart-rate thresholds stay constant.
  **The latest row (6:35/mi) is faster than the 7:00/mi set in Intervals**, so since the import
  run loads read about 12% below Intervals' and the 2026-10-22 checks below no longer hold
  exactly. That was the owner's choice: the VDOT paces everywhere, not scaled to Intervals'.
  To change a pace, edit the CSV and import it again (it replaces every row).
- **Loads start at `crud.LOAD_START` (2021-08-01)**, the month the owner's history starts. To
  go further back, move it and run the backfill with `--since`.
- **Settings, paces and backfill**, in the backend container from `/app/backend` (about 13 s
  for ~2,500 activities). The CSV needs the columns `effective_from` and
  `threshold_pace_s_per_km` (optional `source`, `source_activity_id`; others are ignored). The
  backfill only writes `homelab.activity_loads`; undo is deleting its rows:

  ```sh
  python -m homelab.training_load.cli settings --user-id 1 --resting-hr 43 --threshold-hr 159 --max-hr 175 --threshold-pace 7:00/mi
  python -m homelab.training_load.cli paces --user-id 1 --csv - < threshold_paces.csv   # docker exec -i
  python -m homelab.training_load.cli backfill            # dry run: counts and the last 15
  python -m homelab.training_load.cli backfill --apply
  ```

  Rerun the backfill after changing settings or paces; readers would otherwise recompute 50 at
  a time.

**Fitness, fatigue and form** (phase 2) are on the **Fitness** page (`/fitness`, under
Activities): today's Fitness, Fatigue, Form and Ramp, charts over 6 weeks to a year or all
time, and a weekly table laid out like Intervals' week summaries. Nothing is stored:
`fitness_crud.py` rebuilds the series from `homelab.activity_loads` on each request
(`GET /api/v1/homelab/training_load/fitness?start_date&end_date`; no `start_date` means from
`LOAD_START`), starting from zero at `LOAD_START`, which is why the page warns that values read
low until about 84 days later. All time (~1,950 days) takes about 0.1 s. Over 400 days the load
chart shows weekly totals and the dates carry their year.

- **Rules** (`fitness.py`): fitness and fatigue are exponentially weighted daily loads over 42
  and 7 days (`today = yesterday · e^(-1/days) + load · (1 − e^(-1/days))`, the day's own load
  included). Form is fitness minus fatigue on the same day, and Ramp is the change in fitness
  over 7 days. Workout, strength and physical therapy add their **HR load to fatigue only**,
  and yoga adds nothing. That is the owner's Intervals table "Weight Training 0% fitness, 100%
  fatigue", and without it fatigue fits much worse.
- **Checked on 2026-10-22** against Intervals' week values (Sep 27 to Nov 1): fitness rounds to
  Intervals' number every week (49, 51, 52, 54, today's 49, Nov 1's projected 39), and fatigue
  in 5 of 6 (Oct 18: 63.4 vs 64), consistent with the run loads' slight low bias. A past
  week's values are its last day's; the current week's are today's, which is how Intervals
  shows them.
- The chart provider gained a `hoverIndex` option (marked `homelab fork`), which shows every
  series at the hovered date.
- **Form zones**, as on Intervals' absolute form scale: Transition above +20, Fresh +5 to +20,
  Grey Zone −10 to +5, Optimal −30 to −10 and High Risk below −30. A value is judged on the whole
  number shown. The Form chart colours each line segment by zone over tinted bands, with the
  zone edges as its ticks. Today's Form tile names its zone, a legend lists the zones, and the
  weekly table marks each week's zone. Colours are per theme (`FORM_ZONE_COLORS` in
  `utils/fitness.ts`) and passed the dataviz palette validator against both card surfaces;
  every zone also has its name, so nothing depends on colour alone. The provider options
  behind this, all marked `homelab fork`: `yBands`, `yTicks`, a series' `segmentColor` and
  `fill: false`. The provider's `update()` now also refreshes the y-axis and bands.
- **Colours follow Intervals:** fitness is sky blue (a filled area), fatigue a purple line,
  and today's Form number is drawn in its zone's colour. Blue and purple only stay apart for
  red-green colour-blind readers when their lightness differs, so `FITNESS_FATIGUE_COLORS`
  is per theme and validated like the zone colours.

### Training plan

The **Plan** page (`/plan`, under Activities) and a card on the home page track a training plan
week by week: past weeks scored against their targets, the current week's progress and what is
left of it, the weeks ahead, and the countdown to the goal race and the races on the way. Code
in `backend/app/homelab/training_plan/` (`progress.py` holds the rules) and
`frontend/src/features/trainingPlan/`; the home card is one marked line in `HomeView.vue`.

- **Where the plan comes from.** The owner's planning workspace (athletic-training) keeps the
  plan and uploads it whole: `PUT /api/v1/homelab/training_plans/{slug}` with a
  `TrainingPlanDocument` (weeks of time targets in seconds, elevation in metres, strength and
  prehab counts, and sessions with their kind, full duration and rep time). An upload with the
  same slug replaces the plan. **The plan's content is never in this repo**: tests use a
  made-up plan, and no plan is seeded. `GET /api/v1/homelab/training_plans` lists the plans,
  `DELETE .../{slug}` removes one.
- **Targets are weekly, never daily.** "Time left" is the week's total less what was run; it
  splits into the sessions and long run still to do and the easy running that would hit the
  total, with the days left shown but no assumption about which are run.
- **Progress is computed on every read** (`GET .../progress?today=`), from the training log's
  activities (local dates, tags, quality laps). Nothing is cached, so a new upload or sync, an
  edit, a tag, a type change or a lap-intensity override shows on the next read. The frontend
  keys the query under the activities prefix (every activity mutation refreshes it), the
  lap-intensity mutation invalidates it too, and the page polls every 5 minutes for activities
  the server syncs.
- **How a week is measured** (runs only, types 1, 2, 3, 34, 40):
  - Total is timer time. Sessions are runs tagged race, workout or a method tag; `nsm_short`,
    `nsm_medium`, `nsm_long` and `race` fill planned sessions of their kind, and a session no
    kind claims fills any open one, in plan order. Beyond that they are extras.
  - Quality is the sessions' quality laps, as in the training log.
  - The long run is the longest non-session run. In the current week it counts only from 90%
    of its target, because the namer's `long_run` tag marks the longest run *so far*.
  - **Easy is the total less quality and the long run**: the easy runs plus the sessions'
    warm-ups, rest and cool-downs, so the three add up to the total. The easy *target* is
    derived the same way (`total - quality - long_run`) whatever `easy_s` the upload sends: the
    owner's plan file sends its easy runs alone, which leaves the session warm-ups uncounted.
  - Untagged runs on a race day (separately recorded warm-up and cool-down) count in the total
    and as easy, but never as the long run. A session marked `excluded_from_totals` (a race the
    plan's totals leave out) is dropped from every figure but distance, with its race-day runs.
  - Strength is types 19 and 20, prehab 1001.
- **Scoring** a finished week: within 5% of a target either way is on target, within 10% amber,
  beyond red. Over counts like under: the plan says to hold the total rather than push it.
- **Which plan.** The current one is the plan running today (the latest-starting if they
  overlap), else the next to start, else the last to end.

### Fork-only activity types

`activities.activity_type` is a plain integer that upstream numbers sequentially (1–47 as of
v0.19.3), so the fork's own types start at **1001**. Taking upstream's next number would let a
later release reuse it, and every activity already stored with it would silently change type.
No migration is involved; the id only needs adding to the two mappings, both marked
`homelab fork`: `ACTIVITY_ID_TO_NAME` / `ACTIVITY_NAME_TO_ID` in
`backend/app/modules/activities/activity/constants.py` and `ACTIVITY_TYPE_LABEL_KEYS` (plus
`NON_DISTANCE_TYPES` where it applies) in `frontend/src/features/activities/utils/activityType.ts`,
with an English label in `activities.json` (other locales fall back to it). Tests are in
`backend/tests/homelab/test_activity_types.py` and `frontend/src/__tests__/homelabActivityTypes.spec.ts`.

| Id | Type |
|---|---|
| 1001 | Physical therapy |

On a rollback to vanilla Endurain these activities show as "Workout" in the frontend (and
"Unknown" in the backend's per-type counts); nothing fails.

### Speed and pace streams

Upstream's FIT importer ignores the record's `enhanced_speed` and derives speed from the
distance between consecutive 1 s GPS fixes, which is mostly position error: on a 9:23/mi run
the samples swing from 7:00 to 14:12 (1st–99th percentile) where the watch's own speed stays
within 8:33–11:03. The fork's importer (`_handle_record_frame` in `fit_utils.py`, marked
`homelab fork`) stores the device speed and keeps GPS only as the fallback. Indoor runs with a
device speed now also get a speed/pace stream.

**Backfill for older imports.** `backend/app/homelab/fit_speed_backfill.py` re-reads each
activity's `processed/<id>.fit` and rewrites only its existing speed (5) and pace (6) stream rows,
cut to the activity's start/end. It only parses record messages, because the importer's session
handler geocodes over the network. Data only, no schema; a rollback to vanilla keeps working.
In the backend container, from `/app/backend` (about 6 min for 1,400 files):

```sh
python -m homelab.fit_speed_backfill                    # dry run, prints counts
python -m homelab.fit_speed_backfill --apply [--activity-id N]
```

Run on production on 2026-10-16 right after deploying `d8791c5` (`updated 1403, not_fit 69`:
the GPX/TCX imports keep their GPS-derived streams). The old rows are saved on macmini; see the
deploy log in homelab-ops for the file and how to undo it. Imports since then need no backfill.

**Pace chart.** `frontend/src/features/activities/utils/homelabPaceChart.ts` shapes the pace chart
like Garmin's: faster pace on top, a y-axis from the 1st–99th percentile snapped to clock-friendly
steps, speed-averaged smoothing (5 samples, or 21 when the series is GPS-derived), a dashed
average-pace line, and at most six x-axis labels on every stream chart. It needs the chart
provider options `yRange`, `xMaxTicks` and a series' `legend: false` (upstream edits in
`useChartProvider.ts` and `chartJsChartProvider.ts`).

**Chart axis: distance or time.** A Distance | Time toggle above the activity charts
(`frontend/src/features/streamAxis/`) switches every stream chart's x-axis; each activity opens
on Distance, and one without a distance shows time with no toggle. Upstream spread the
distance evenly over the sample index, so stops and pace changes skewed it. Now each sample sits
at its real position, from the `time` every stored waypoint carries (UTC, no zone suffix):

- **Time is moving time.** A gap of more than 10 s between samples is a pause and counts as
  zero, since the watch writes no samples while paused. On the Garmin runs checked this lands
  within ~20 s of the timer time.
- **Distance** integrates the speed stream over moving time (GPS positions when there is no
  speed stream), scaled to end at the activity's recorded distance; unscaled it was within
  0.2%. When the viewer may not see pace or speed, distance grows evenly with moving time
  instead, so the two axes can't be compared to recover the pace.

It draws on a linear x-axis through the chart provider options `xValues`, `xRange`, `xTicks`
and `xFormat`. The ticks are computed (clock steps for time, 1/2/5 steps for distance, then the
axis end) and set exactly, because with a fixed min, max and `stepSize` Chart.js spreads the
ticks evenly over the range instead. The chart panels are keyed by the axis, so a switch
remounts them with a fresh axis and zoom.

### Eight Sleep sleep sync

`backend/app/homelab/eight_sleep/` makes Eight Sleep the source of sleep data. It is on when
`EIGHT_SLEEP_EMAIL` and `EIGHT_SLEEP_PASSWORD` are in the environment, and does nothing
without them, which is why the dev stack never syncs. There is no public API, so it uses the
private endpoints the mobile app uses (the per-day `trends` call, as the maintained pyEight
fork does). A change on Eight Sleep's side stops it, and the homelab-ops monitoring is what
notices.

- **One row per date, from the day's main session** (`mainSessionId`). Eight Sleep's day totals
  cover only that session, so a second session the same day changes nothing. Eight Sleep's score
  is stored as the overall score, so it matches the app, and the quality label follows it.
- **HRV and resting HR are Eight Sleep's own figures**, from the day's `sleepQualityScore`
  block, not recomputed from the timeseries. `hrv.current` is the number the app shows (71.5
  on 2026-10-08, shown as "72"). The mean of the `rmssd` series was 74, and the `hrv` series is
  a different, much larger quantity. The same block carries the 7-day average
  (`inclusive7DayAverage`), the long-run `average` and the usual range
  (`lowerRange`–`upperRange`), back to the first night in 2022. `±9999` marks an open-ended
  bound and is stored as null. Upstream has no columns for any of it except the night's heart
  rate, so HRV goes in `homelab.sleep_hrv` and heart rate in `homelab.sleep_heart_rate`
  (one `NightlyMetric` shape, one reconcile routine over the same window as the sleep rows).
  `heartRate.current` is also written to `resting_heart_rate`, which feeds upstream's Resting
  HR dashboard tile. It is Eight Sleep's sleeping heart rate (43 that night, against a series
  minimum of 41), not a clinical resting HR. At startup the full-history run fills any
  per-night table that is still empty.
- **The HRV and Resting HR zones are one view** (`frontend/src/features/sleepMetrics/`,
  `NightlyMetricView` with `kind` `hrv` or `heartRate`; what differs per metric is the
  `NIGHTLY_METRICS` entry in `metrics.ts`). Routes are `/health/hrv` and `/health/rhr`; the
  latter replaces upstream's `HealthRestingHeartRateView`, which is left in place unused. The
  API is `/api/v1/homelab/sleep_hrv` and `/api/v1/homelab/sleep_heart_rate`, each with
  `/latest`. Each page charts the nightly value, the dashed 7-day average, and the usual range
  as two faint lines. The range is drawn per night because it moves: HRV's was about
  88–108 ms in 2022 against 65–80 ms in 2026. Below the chart is a list flagging nights
  outside the range. The dashboard gets an HRV tile with the latest night, dated, since it
  need not be last night. The chart fetches the whole window and the list one page, so the
  trend is never cut to a page. Because the Resting HR page now reads only Eight Sleep's
  table, a resting HR typed into a sleep record by hand would not appear on it (there are
  none).
- **The dashboard showed no Eight Sleep sleep at all** until `hl0005`'s release. Upstream's
  `/health/stats/daily` built its sleep block only when `hrv_status` was set, which only
  Garmin fills. The condition is now any sleep row (marked `homelab fork` in `modules/health/router.py`).
- **Daytime sessions are skipped**: a main session starting 06:00–18:00 local is not imported.
  On days with no overnight session Eight Sleep promotes whatever else it recorded to "main",
  and in October 2026 that was someone else on the bed (avg HR ~75 against ~47, scoring
  28–31). A genuine afternoon nap is skipped too.
- **Only `processing` means unfinished.** `incomplete: true` is not: 51 finished 2024 nights
  carry it permanently, alongside a full score and stages.
- **Corrections arrive by re-reading.** Eight Sleep sends no change feed, so the job re-syncs
  the last 30 days hourly and the full history (to 2022-08 here, about 1 min) daily. Each run
  reconciles its window: created or overwritten from Eight Sleep, and an `eight_sleep` row
  whose night is gone is deleted. Rows from another source are never deleted, rows entered by
  hand are never overwritten, a failed fetch writes nothing, and an empty answer for a window
  that holds Eight Sleep rows deletes nothing. At startup it backfills if no Eight Sleep rows
  exist yet, and syncs the last 30 days otherwise. Since `hl0005`, "no rows" means any per-night
  table empty (HRV in `hl0005`, heart rate in `hl0006`), so the first start after each of those
  releases refills that table for every night.
- **Garmin stands aside.** When Eight Sleep is configured, upstream's Garmin health sync skips
  its sleep fetch (marked `homelab fork` in `modules/garmin/health_utils.py`). Both write one row per
  date and the last writer would win. Weight and steps still come from Garmin.
- **Upstream edits**: the `eight_sleep` value in the sleep `Source` enum (`health_sleep/schema.py`;
  without it upstream's read schema rejects the rows), the Garmin gate above, job
  registration in `main.py`, the dashboard condition in `modules/health/router.py`, and for the two
  zones their routes (`router/index.ts`, including pointing `health-rhr` at the fork view),
  the HRV nav entry (`healthNav.ts`), the HRV dashboard tile (`HealthDashboardView.vue`) and
  the translation namespace (`i18n/index.ts`). The translation file `sleepMetrics.json` is
  English in every locale, because the parity test requires the file to exist in each. No
  upstream schema; both metrics are in the fork's own tables. Rolling back to vanilla leaves rows whose
  `source` upstream's enum rejects, so delete `source = 'eight_sleep'` rows before doing that.
  The frontend shows them without the Garmin icon and needs no change.
- Testing against real data without repointing the shared dev stack: run the code in a
  throwaway `endurain-dev:local` container on the `endurain-dev_default` network, with the
  checkout's `backend/app` mounted read-only and the credentials in a temporary `--env-file`.
  `import main` first, so every model is mapped. Delete the rows afterwards: the served dev
  backend may run code without the enum value. A change that adds a fork migration must not
  run against the shared dev database at all, because the served backend would then refuse a
  revision it does not know. For `hl0005` the dev DB was copied (`pg_dump | pg_restore`) into a
  throwaway `postgres:18` and `redis:8-alpine` (network alias `redis`) on a private network,
  and the throwaway backend container pointed there with `DB_HOST`/`DB_PASSWORD`. The frontend
  checks ran the same way, in a throwaway `node:24-slim` container with an anonymous volume
  over `node_modules`. Run it as root, or `npm ci` cannot write that volume and `npx`
  silently fetches other tool versions.

### Withings (body weight)

`backend/app/homelab/withings/` makes Withings the source of body weight. Withings has an
official OAuth 2.0 API, so no password is stored:

- **The sync** (`sync.py`, `mapping.py`) mirrors the Eight Sleep one. It re-reads the last
  30 days hourly and the full history daily, backfills at startup when no Withings rows exist,
  and reconciles each window. A `withings` row is created or overwritten from Withings, and
  deleted when its day no longer has a weigh-in. Hand-entered rows are never overwritten,
  other sources are never deleted, a failed fetch writes nothing, and an empty answer for a
  window holding Withings rows deletes nothing. It runs only when configured **and** linked.
  An unlinked run logs `Withings sync (...) skipped: ... not linked`, which the homelab-ops
  check treats as a failure.
- **One row per local day: the first weigh-in** (the morning one, decided 2026-10-23). Body
  composition comes from that same measurement group and is never mixed across groups. Of the
  417 days to 2026-10-10, 24 have weight only, because that day's first weigh-in had no body
  composition and a later one did. Days follow the account's timezone (`America/Los_Angeles`),
  not UTC.
- **Mapping**: weight (type 1) → `weight`, fat ratio (6) → `body_fat` %, muscle (76) →
  `muscle_mass`, bone (88) → `bone_mass`, visceral fat (170) → `visceral_fat`, and hydration
  (77, **kg**) → `body_water` as a **percentage** of weight, which is what Endurain stores.
  Values arrive as `value * 10^unit`. BMI is left empty, so upstream's crud computes it from
  the user's height.
- **Skipped**: groups with `attrib` 1 ("measured, but ambiguous whose": a guest on the scale).
  Hand entries in the Withings app (`attrib` 2) are kept.
- **Garmin stands aside** once Withings is configured and linked: upstream's Garmin
  body-composition import is skipped (marked `homelab fork` in `modules/garmin/health_utils.py`), as
  Garmin sleep is for Eight Sleep. The `withings` value in the weight `Source` enum is the
  other upstream edit. **Rolling back to vanilla** needs `source = 'withings'` weight rows
  deleted first, as with Eight Sleep's.
- **Forwarding to Garmin Connect** (`garmin_push.py`, on with `WITHINGS_GARMIN_PUSH=true`).
  After each Withings sync, the window's weigh-ins Garmin lacks are uploaded as one FIT weight
  file through the Garmin session Endurain already holds, so there is no second login. **Garmin
  is the record of what is there**: a Withings weigh-in counts as present when Garmin holds one
  within 120 s and 0.05 kg. On 2026-10-26 Garmin held 364 of the 434 at the identical second,
  from an earlier forwarder that stopped in January 2026. The other 70 were missing: 15 from
  Oct–Nov 2024 and 55 since 2026-01. Nothing is stored locally and nothing is deleted from
  Garmin. Garmin-only weigh-ins (6 manual entries from 2021–2024) are left alone. It forwards
  **every** weigh-in, not only each day's first: weight, BMI (from the Endurain height), body
  fat %, water %, bone, muscle and visceral fat. A forwarding failure is logged as
  `Withings to Garmin (...) failed` and never fails the weight sync; the next run retries.
  `cli garmin-push --dry-run | --limit N | --since YYYY-MM-DD` does it by hand.
  **Timestamps must be Unix seconds**: garminconnect's `FitEncoder.timestamp` converts a
  datetime with `time.mktime`, which ignores tzinfo and reads the container's local time, so
  a UTC datetime lands 7–8 h off. A test runs the encoder under three timezones.
- **Tested on real data without touching the tokens.** Copying the encrypted tokens into a
  test database would let a refresh there spend the single-use refresh token and break
  production's link. Instead the weigh-ins were fetched once, read-only, through production's
  link into a temporary file, and a throwaway Postgres ran the sync with the fetch patched to
  return them.

- **Configured by** `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET` and `WITHINGS_REDIRECT_URI`.
  The last is the callback exactly as registered in the Withings developer dashboard:
  `https://tempo.thegainzlab.dev/api/v1/public/homelab/withings/callback`.
- **Linking**: `python -m homelab.withings.cli link` prints an approval URL, valid 10 minutes.
  After approval, Withings sends the browser to the public callback (`public_router.py`),
  which exchanges the code at once, because **a Withings authorization code lasts 30 s**. It
  stores both tokens Fernet-encrypted in `homelab.withings_tokens`. `cli status` shows the
  link without printing a token. `cli refresh` forces a refresh to prove one works.
- **When the registered callback is not Endurain's**, `cli link` waits for the address to be
  pasted back instead (run it with `docker exec -it`, approve, and paste within 30 s). It checks
  the `state` matches the link it just issued. This was built for the January app's
  `http://localhost:8765/callback` but was not needed. The dashboard badged that callback
  **Restricted**, and Withings rejected even an exact match with `redirect_uri_mismatch`,
  meaning a restricted callback is disabled. Changing it to Endurain's `.dev` callback saved
  fine, so **Withings does not probe the callback URL** (the name is NXDOMAIN publicly). The
  app is linked that way, since 2026-10-26.
- **The `state` is the authorisation.** The callback has to be unauthenticated (it is a
  browser redirect from Withings), so `link.py` issues a Fernet token over
  `withings-link:<user_id>` with a 10-minute TTL. It cannot be forged without `FERNET_KEY`,
  needs no server-side storage, and is the only thing the callback trusts. A bare GET or HEAD
  with no parameters answers 200, in case the dashboard checks the URL when it is saved.
- **Each refresh replaces the refresh token** (access tokens last 3 h, refresh tokens
  12 months), which is why they live in the database and not in `.env`. `tokens.access_token`
  refreshes 10 minutes before expiry under a `SELECT … FOR UPDATE`. A refresh token works
  once, so two concurrent refreshes would leave the loser holding a dead one. A failed
  refresh keeps the old row, and the fix is `cli link` again.
- Tried before release on a throwaway Postgres copy of the dev DB, through `main.app`
  (migration, callback, encrypted storage, row-locked refresh, CLI), as for `hl0005`.

### Gear mileage

Each shoe's row on the gear list shows its total distance, so shoes due for retirement show
without opening each one. Upstream's list endpoint has no totals and its detail endpoint totals
one gear at a time, so `GET /api/v1/homelab/gear_mileage` (`backend/app/homelab/gear_mileage/`)
sums every gear in one query: its activities' distance, hidden ones included, plus
`initial_kms`, the same sum as the detail page. Nothing is stored. The one upstream frontend edit
is the `GearMileage` row in `GearListItem.vue`. It sits on the row's second line because a
right-hand column left about 12 characters of nickname on a phone. The list stays in
upstream's nickname order.

### Health charts

Upstream's Weight, Sleep, Steps, Water and Bowel zones plot the list's current page, so with
`num_records_per_page` at 25 "Last year" and "All time" showed only the newest 25 records, and
paging the list moved the chart. The fork's `useHealthChartWindow.ts` adds a second query per
zone that omits pagination, which the backend answers with the whole window, as the HRV and
Resting HR zones already did. The list stays paged. Upstream edits, all marked `homelab fork`:
optional `page` and `numRecords` in `health/services/health.ts`, the chart query in each
`Health*View.vue`, and the chart options in each `Health*Chart.vue`.

- **Bars become a line past 100 records** (`healthChartKind`). At 1,400 nights a bar is under a
  pixel wide and the chart fades into stripes. Hover shows the record at the pointer's x
  position, and the x-axis has at most six labels.
- **All-time sleep is about 5.6 MB uncompressed**, because each record carries its sleep stages
  and the chart reads only the total. It took 130–350 ms from the backend on a local copy in
  October 2026, and only when that window is chosen. nginx does not gzip JSON (`gzip_types` is
  commented out in homelab-ops), so if this ever feels slow, enabling that is the first fix.
- **The x-axis is categorical**, here and on the HRV and Resting HR charts: records sit evenly
  spaced, so a stretch with no records takes no width and the tick dates are unevenly apart.

### Garmin token refresh

**Upstream lets the Garmin link die after its refresh token expires**, and the fork fixes it in
`backend/app/homelab/garmin_tokens.py`. garminconnect refreshes the DI access token in memory
about once a day, and every refresh returns a new refresh token valid for 30 days
(`refresh_token_expires_in: 2591999`). Upstream saves tokens only when the account is linked,
so every sync reloaded the link-day refresh token and discarded the new ones. Production's link
of 2026-10-13 died that way on 2026-12-14 (a 401, then "Unlinking account"), about 62 days in.
The login-issued token evidently outlives 30 days; its real lifetime is not known.

- **Every successful refresh is saved**, access token included, so a sync starts with a valid
  access token and Garmin sees one refresh a day rather than one per run. One upstream edit:
  `login_garminconnect_using_tokens` in `modules/garmin/utils.py`, marked `homelab fork`. It
  covers every caller: activities, health, gear and the Withings push.
- **It hooks garminconnect's private `Client._refresh_di_token`** on each client instance.
  If an upgrade renames it, the fork logs a warning and `tests/homelab/test_garmin_tokens.py`
  fails, since those tests drive the real library through `_refresh_session`.
- **The row is matched by the encrypted refresh token it was loaded with**, and is updated only
  while it still holds it, so an unlink or a re-link in the meantime wins.
- **A rotated refresh token kept working** in one test on 2026-12-14. Treat that as unproven:
  see the next bullet.
- **That fix alone did not hold** (2026-12-16). The link made at 23:08 UTC on 2026-12-14 died
  at its first refresh, about 25 h later: a 401 at 00:26 UTC on 12-16, and no refresh was ever
  saved. garminconnect swallows a refused refresh and logs it only at DEBUG, so what Garmin
  answered was lost, and the 30-day-expiry explanation above is in doubt (the 10-13 link had
  refreshed from one token for 62 days). Since the deploy of 2026-12-16 (the commit after
  `4811c58`) every refresh is logged by `_refresh_logged`:
  - `Garmin Connect token refresh refused: HTTP <status>: '<body>'` (WARNING; the old refresh
    token is masked in the body), or `... refresh failed: <error>` with no HTTP answer;
  - `Garmin Connect tokens refreshed: access iat …, access exp …, expires_in …,
    refresh_token_expires_in …, refresh token rotated|unchanged` (INFO; never a token).
- **A refused token no longer unlinks the account** (`report_refused_token`, two upstream
  edits marked `homelab fork` in `activity_utils.py` and `health_utils.py`). Upstream deleted
  the token on any `GarminConnectAuthenticationError`, which forces an MFA re-link and
  destroys the evidence. Now it logs `Garmin Connect refused the stored token for user N
  (activities|wellness data). Keeping the link …` at ERROR and the next hourly run tries
  again. No in-app notification is raised; homelab-ops' `endurain-garmin` check pages instead.
  To re-link a dead token, unlink and link again in Settings.
- Upstream has the same bug, so this is a candidate for an upstream pull request.

## Dev stack

Runs on the Claude session host (`johns-mac-mini-old`) in OrbStack, with a **copy of
production** in it. One script drives it:

```sh
homelab/dev/dev up          # first run: build the image, copy prod, start
homelab/dev/dev seed        # re-copy prod (last night's dump); --fresh for a live pg_dump
homelab/dev/dev down | logs [svc] | psql | status | rebuild | reset
```

| URL | Serves |
|---|---|
| `http://johns-mac-mini-old.local:5173` | **use this.** Vite dev server: frontend from this checkout, hot-reloaded, proxying `/api` and the media mounts to the backend |
| `http://johns-mac-mini-old.local:8092` | the backend directly: backend code from this checkout (auto-reload) plus the frontend baked into `endurain-dev:local` at its last build. `/docs` is the live OpenAPI UI |

Log in with your **production** username and password; it is a copy of the production DB.

- **Backend edits apply on save** (uvicorn reload). A change to `backend/pyproject.toml` or
  `uv.lock` needs `dev rebuild`. **Frontend edits hot-reload**; `package-lock.json` changes are
  picked up on the next frontend container start.
- **The copy can never talk to Garmin or Strava.** `dev seed` nulls every Garmin and Strava
  token before the backend starts, and `dev up` refuses to start if one is present. The
  backend pulls Garmin on startup and hourly, and a second session from the home IP is what
  got Garmin's 429s in October 2026. The dev `FERNET_KEY` also differs from production's, so a
  token copied in by any other route would not decrypt. To work on the Garmin integration
  itself, link a dev session deliberately and expect it to compete with production's.
- **Seeding is read-only on macmini**: an `scp` of `kopia-hot/endurain.dump` (or `pg_dump`
  with `--fresh`) and an `rsync` pull of `backend/data/`.
- **Whichever checkout last ran `dev up` is what is served.** The compose project name is
  fixed, so a session in a worktree repoints the stack at its own tree.
- **Data lives outside `~/code`**, in `~/.local/share/endurain-dev` (secrets in its `.env`,
  ~1.5 GB of photos and files) and two Docker volumes, because `~/code` is a Kopia source.
- Running a migration in dev (see Database) changes only the dev copy; `dev seed` resets it.
- OrbStack on this host also holds the **old homelab's 27 containers, all `restart=no`**, left
  from the September 2026 migration. Starting OrbStack does not start them; don't start them.

## Release to production

**`homelab/deploy` does steps 2–4** once the push has built an image: it waits for the build,
pins the tag and digest in homelab-ops (commit and push), takes the dump, pulls, restarts,
waits for healthy, lists the migrations that ran and any new startup errors, and probes both
hostnames. `homelab/deploy <commit>` deploys or rolls back to that commit's image, and
`--dry-run` checks without changing anything. It refuses to run if production's compose file
has drifted from homelab-ops. In a Claude session, `/deploy-homelab` wraps it.
It also stops if `git pull --ff-only` fails in the homelab-ops checkout, which another
session's uncommitted edit to a file the incoming commits touch is enough to cause. Don't
touch that edit: point the script at a fresh clone instead
(`HOMELAB_OPS=<clone> homelab/deploy ...`), which commits and pushes to `main` the same way.
That is how v0.20.2 was deployed on 2026-11-18.

**If a push builds nothing** (deploy says "no image build for <sha>", and the commit has no
workflow runs at all), GitHub may have disabled workflows on the fork "due to the scale of
GitHub Actions usage", as it did on 2026-11-07. The API then answers 422 "Actions has been
disabled for this repository" while `actions/permissions` and the workflow still read enabled
and active; only the signed-in Actions page shows why. The owner re-enables them there ("I
understand my workflows..."); a session can't. The missed push does not build on its own
afterwards: start it with `gh workflow run homelab-image.yml -R johntevans/endurain --ref
homelab`.

The steps by hand:

1. Push to `homelab`. The **Homelab image** workflow runs the backend and frontend tests and
   then pushes `ghcr.io/johntevans/endurain:<upstream tag>-homelab-<sha7>` plus a moving
   `homelab` tag. The run summary prints the exact `image:` line to use, with its digest.
2. In homelab-ops, set that line in `mac-mini/endurain/docker-compose.yml` (pinned by digest,
   per that repo's convention), commit, and copy the file to `macmini:~/Server/endurain/`.
3. On macmini: take a dump first
   (`~/Server/kopia/hooks/pre-endurain-pgdump.sh`), then
   `docker compose pull && docker compose up -d`, and watch `docker compose logs -f endurain`
   until startup completes.
4. Check: Gatus `endurain` green, a login on both hostnames, and if the frontend's
   `window.env` keys changed, the hand-written `/env.js` in the `.dev` nginx vhost
   (`pi4-core/nginx/sites-available/endurain` in homelab-ops).

**Rollback** is the previous digest in the compose file, or upstream's
`ghcr.io/endurain-project/endurain:<tag>@<digest>`, which works only while the Database rules
above have been kept. Not back across an upstream schema change, though: from a v0.20 image to
a v0.19.3-based one is a restore of the dump and `backend/data` (Upstream v0.20 above).

---
name: garmin-sync-efficiency
description: Use when fetching Garmin data (activities, sleep, HRV, training readiness, health metrics) via the garmin MCP server. Prevents context-window bloat — fetch specific dates only, persist to Markdown immediately, never dump raw JSON into the conversation.
---

# Garmin Sync Efficiency

Garmin MCP responses are verbose JSON. Pulling wide date ranges or raw payloads into the conversation causes rapid context-window exhaustion (observed: 5 context compressions in a single coaching session). Follow these rules strictly.

## Shell in an unattended run

An unattended run (`/garmin-daily-sync`) only allows Bash for **one** engine command per call, from the current directory (already the workspace), and only the commands this sync needs: `arc_index.py` (index, `--validate`, `splits`, `gear`, `gear-attribution`, `garmin-gear-status`, `equipment`, `decisions`, `hrv-baseline`, `sleep-debt`), `arc_guardrails.py`, `arc_weight_sync.py plan`, `arc_cycle.py mode`, `download_fit.py`, and the source-specific commands named below. Put the subcommand first, before any option. No `cd`, no chaining or pipes (`;`, `&&`, `|`), no `$?`, no heredoc, no `python3 -c`, no `cat`, `ls`, `head`, `date` or loop. Read a file with Read, list with Glob, search with Grep.

A denied command refuses **that command, not Bash**. Never stop on it: use the dedicated tool, or split it into single `python3` calls, and carry on with the fetch. If a step really cannot run, finish the rest and name that step in your summary. Never ask to widen the permissions: the restriction is deliberate.

## Tool Access

All Garmin tools are exposed by the `garmin` MCP server (direct mode) or via `leanproxy_invoke_tool(server="garmin", ...)` (power-user mode). Useful tools include `get_sleep_data`, `get_hrv_data`, `get_rhr_day`, `get_training_readiness`, `get_daily_weigh_ins` / `get_weigh_ins` (#222, read-only), `get_activities`, `upload_course`, `upload_workout`, `get_courses`.

**`[data].source = "intervals"` (#68):** this whole skill still applies (check
local files first, one date per call, persist immediately, no raw JSON) —
against the `intervals` MCP server instead, whose tools cover the same needs
with fewer calls: `icu_get_wellness_for_date` alone returns sleep + HRV + resting
HR (rules 3 above still apply, one call is still "one fetch"), `icu_get_recent_activities`
replaces `get_activities` (all tools of the `intervals` server are prefixed `icu_`). No equivalent for `get_training_readiness`, `upload_course`
or `upload_workout` — see the correspondence table in `skills/data-source-mapping/SKILL.md`.

**`[data].source = "strava"` (#164):** same discipline against the `strava` MCP server
(community `strava-mcp` server by r-huijts, hyphenated tool names — see the Garmin ↔ Strava table in
`skills/data-source-mapping/SKILL.md`): `get-recent-activities` lists (text, one line per activity with `(ID: n)`),
`get-activity-details` per activity. Mind the Strava API rate limits (default read limit: 100 requests / 15 min,
1000 / day per app, shared with `download_fit.py`): never loop over `get-activity-details` for a whole history, fetch only
the dates still missing. No health data exists (HRV/resting HR/sleep/readiness): say so, never
fetch a substitute. Marker "not yet synced" = no `strava_activity_id` in the file.

**`[data].source = "coros"` (#168):** this whole skill applies as written — COROS is Garmin-like —
against the `coros` MCP server (project relay, camelCase tools — see the Garmin ↔ COROS table in
`skills/data-source-mapping/SKILL.md`): `querySportRecords(startDate, endDate)` lists activities (`LabelId`, start/end
timestamps), `getActivityDetail` per new activity, `querySleepHrv` + `queryRestingHeartRate` +
`querySleepOverview` + `queryRecoveryStatus` for the day's health. Health dates are **wake-up days**
(last night = today). A day whose night is not computed yet (`Sleep Score: 0`, HRV « No data found »)
is NOT synced: write no health file headless, the next run retries. `queryRestingHeartRate` takes a
number of days, not a date: one call with the smallest `days` that covers the missing dates. Recovery
and sleep score go to `provider_scores` (never `readiness_score` / `sleep_score`), `health_source:
"coros"`. Sleep keys: pipe the `querySleepOverview` text into `python3 scripts/arc_coros_sleep.py --date D`
(main sleep only, naps never added; `split_suspected` = night probably cut in two by COROS). Marker "not yet synced" = no `coros_activity_id` in the file. No weigh-in, gear or HRR
exists: never fetch a substitute.

**`[health].source = "openwearables"` (#221, opt-in; at `primary` — the default — ignore this paragraph and never mention it):** the health keys (sleep, HRV, resting HR, native score) of a day come from ONE call, `python3 scripts/arc_openwearables.py health-day --date <date> --json`, never from the Garmin or intervals.icu health tools (one health source per day); activities still follow `[data].source`. Persist its `arc` object as is. A health file with no night yet (no `sleep_total_s` and no HRV) is not written (headless) so the next run retries. Such a file carries no Garmin-only key: no `body_battery_*`, `stress_avg`, `sleep_score` or `readiness_*` (the contract rejects them), so the « Body » extraction below does not apply to it. See `agents/coach.md`, HEALTH SOURCE.

> **Resting HR:** use `get_rhr_day(date)`. It returns the value directly. `get_sleep_data` also contains it, but that payload can exceed 400 KB — never pull it just to read resting HR.

## Rules

1. **Check local files first — but "exists" is not "synced".** Before invoking any Garmin
   tool, look for today's file in `activities/` (`YYYY-MM-DD_type.md`) or `medical/`
   (`YYYY-MM-DD_health.md`). If it exists AND carries the "synced" marker below, work from
   the file — do NOT re-fetch. If it exists but does NOT carry that marker, it is **not yet
   synced** — go fetch it like a missing date, then MERGE (rule 1a) rather than skip.
1a. **"Not yet synced" marker (#67).** The `/log` skill may create a minimal `activities/`
   or `medical/` file, before any sync ran that day, holding only athlete-declared
   fields. That file is "not yet synced": an `activities/*.md` file with **no activity id
   for the configured source** — `garmin_activity_id` at `[data].source = "garmin"` (default),
   `intervals_activity_id` at `"intervals"` (#68 — check the field matching the CONFIGURED
   source, never both, never the wrong one: an intervals-mode file with no
   `intervals_activity_id` is not yet synced even if it happens to carry an unrelated
   `garmin_activity_id` from before a source switch) — or a `medical/*.md` file with **none of**
   `hrv_overnight_ms`, `hrv_sdnn_ms`, `resting_hr_bpm`, `readiness_score`, `provider_scores`, `sleep_total_s` (health keys are
   the SAME regardless of source — see the correspondence table in `skills/data-source-mapping/SKILL.md`; no
   source-specific health marker exists). **Exception for an Open Wearables file** (`health_source: "openwearables"`): a day-level
   `resting_hr_bpm` or `provider_scores` alone does not make it synced — it needs `sleep_total_s`, `hrv_overnight_ms` or `hrv_sdnn_ms`
   (the night), otherwise the next sync fetches it again and merges. Its presence must never suppress
   that day's fetch. Once fetched, MERGE the fetched fields into that SAME file — never write
   a second file for the same date/session — and **never overwrite an athlete-declared key**:
   `carbs_g`, `fluid_intake_ml`, `rpe`, `gear_id`, `gear_ids`, `weight_pre_kg`, `weight_post_kg`
   (activity) and `pain` (health) come from the athlete, so the merge is a plain union — add the
   new keys, keep the declared ones byte-for-byte. Exception to "neither source has such a field"
   (#133): Garmin can attach gear to an activity (`get_activity_gear`, see rule 7) — but a
   `gear_id` already in the file always stays, the Garmin gear never overrides it.
   A file that already carries the marker (a real prior sync) is fresh and final — merge
   never applies to it, only to a not-yet-synced one. A synced health file that genuinely has
   no HRV/RHR that day (the source returned nothing, e.g. watch not worn overnight), or a manual
   activity with no watch involved at all, will keep matching this marker and so gets
   re-fetched on every run within `lookback_days` — harmless (an idempotent no-op merge, at
   most a wasted API call), never a data-corruption risk, so don't special-case it.
2. **Fetch specific dates only.** Query one date (today or yesterday) per call. Never pull multi-week ranges into the conversation.
3. **Persist immediately.** After each fetch, write the file to `activities/` or `medical/` FIRST — ```arc block on top (see `workspace-data-contract`), prose in the document language below — then analyze from the written file.
4. **Never paste raw JSON** into the conversation or reasoning. Extract the fields you need into the MD file; discard the rest.
5. **One sync per day.** Garmin data for a past date does not change — if a file for that date exists AND is already synced (rule 1a's marker present), trust it. **One exception, garmin source with `[health].morning_check = "full"`:** a PAST day's health file inside `lookback_days` that carries `body_battery_high` but no `body_battery_low` was written while that day was still running (see "Body" below). Complete it with ONE `get_stats(date)` call: add `body_battery_low` and `stress_avg`, refresh `body_battery_high`, drop their stale `missing_reason` entries, touch nothing else (no other tool, no new verdict), validate. Never for today's file, never for a file whose `health_source` is `openwearables`.
6. **Batch writes, not fetches.** When multiple days are missing or not-yet-synced, fetch day-by-day and write/merge each file as you go, rather than accumulating responses in context.

7. **Gear (#133): one `get_activity_gear(activity_id)` call per NEW activity, never more.**
   Only for an activity being synced for the first time in this run (rule 1a marker absent
   before the fetch) — an already-synced activity's gear is in its file, trust it (rule 5).
   `get_gear` (the inventory) is called only for the one-time mapping proposal in
   `agents/coach.md`, with `include_stats=False` (`True` costs one extra Garmin API call per
   piece of gear) unless lifetime totals are needed to seed `départ`. Both are read-only;
   `add_gear_to_activity` is a WRITE on Garmin: never in a headless run, only after the athlete
   confirmed in the conversation. `get_activity_gear` answers with a plain text
   ("No gear data found for activity with ID N") when nothing is attached — that is "no gear",
   not an error. The attribution rule itself (athlete's declaration > Garmin > default) lives in
   `python3 scripts/arc_index.py gear-attribution`, never re-derived by hand.

## Minimal Extraction Pattern

For each day, extract only what the file's ```arc block needs (schema: the
`workspace-data-contract` skill — SI units, an unmeasured value is omitted, never 0):

- **Sleep** → `sleep_total_s`, `sleep_deep_s` / `sleep_light_s` / `sleep_rem_s` / `sleep_awake_s`, `sleep_score`, `sleep_start` / `sleep_end`
- **HRV** → `hrv_overnight_ms`, `hrv_baseline_low_ms` / `hrv_baseline_high_ms`, `hrv_status`
- **Resting HR** → `resting_hr_bpm` — **always** when `[health].morning_check = "full"`, never "if relevant". Safety rules depend on it, and it is what separates autonomic stress from systemic overload.
- **Readiness** → `readiness_score`, `readiness_factors`
- **Activity** → `garmin_activity_id`, `sport`, `duration_s`, `moving_duration_s` (`[data].source = "intervals"` : `elapsed_time_seconds` / `moving_time_seconds` of `icu_get_activity_details` — never `duration_s` from `icu_get_recent_activities`, which only returns the moving time, see `AGENTS.md`), `distance_m`, `elevation_gain_m` / `elevation_loss_m`, `avg_hr_bpm` / `max_hr_bpm`, `recovery_hr_bpm`, `training_effect_aerobic` / `training_effect_anaerobic`, `calories_kcal` (`[data].source = "intervals"` : `nutrition.calories_burned` of `icu_get_activity_details`, #165), `calories_bmr_kcal` (copy `get_activity`'s `bmr_calories` field verbatim, never recomputed; `[data].source = "intervals"` has no known equivalent field, see the correspondence table in `skills/data-source-mapping/SKILL.md` — omit the key rather than guess), `avg_power_w` / `max_power_w` / `normalized_power_w` (cycling / home trainer only: `get_activity`'s `avg_power_watts` / `max_power_watts` / `normalized_power_watts` verbatim — key absent when there is no power sensor, never 0), and the per-km `splits`
- **Gear** (#133, garmin source, new activities only) → `gear_id` + `gear_source`, taken from `arc_index.py gear-attribution`'s output, never from your own reading of `get_activity_gear`
- **Body** (garmin source) → `stress_avg`, `body_battery_high` / `body_battery_low`, read from `get_stats(date)` (`avg_stress_level`, `body_battery_highest`, `body_battery_lowest`) — one call per day synced, **always** when `[health].morning_check = "full"` (the objective's alert thresholds use them); for the current day `get_stats` is a partial-day accumulator, so write `body_battery_high` only and leave `stress_avg` / `body_battery_low` to the next pass, which completes the finished day (rule 5's exception). Never in a file whose `health_source` is `openwearables`
- **Weight** (#222, garmin source) → `weight_kg` + `weight_origin` (and `weight_garmin_kg` when the athlete's same-day value wins), taken from `scripts/arc_weight_sync.py plan`'s `set`/`remove` output for `get_daily_weigh_ins(date)` — never from your own reading of the reply. No weigh-in that day = no `weight_kg` (never carried over). Backfill: ONE `get_weigh_ins(start, end)` call for the whole range, then `arc_weight_sync.py plan --existing-only` (never creates a health file just for a weight). The weight write tools (`add_weigh_in`, `add_weigh_in_with_timestamps`, `delete_weigh_ins`, `add_body_composition`) are never called.

Which health keys are expected follows `[health].morning_check`: `minimal` → readiness
only; `off` → no health file at all.

Everything else in the response is noise — drop it.

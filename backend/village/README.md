# Village Planner: Upgrade & Economy Agent + Chief Reviewer

Timestamped village snapshot + actual war window → builder and Laboratory schedule → independent review →
one automatic revision if needed. Fully deterministic Python (no model call); advisory only — it never
starts upgrades or spends resources in the game.

## API (router: `backend/village/router.py`, register with `app.include_router(village_router)`)

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/village/plan` | `{snapshot, war, horizon_hours?, confirmed_job_ids?, previous?}` | `PlanResult` |
| POST | `/api/village/plan/shared` | same | `backend/contracts.py::VillageReview` shape |
| POST | `/api/village/review` | `{snapshot, war, schedule}` | Chief Reviewer `Review` only |
| POST | `/api/village/import` | `{export, resources, taken_at?, source?, army_focus?, builders?}` | `{snapshot, unmapped, notes}` |
| GET | `/api/village/sample` | — | labelled sample TH12 snapshot, `war`, `war_earlier`, synthetic `export` |

`previous` re-checks an existing schedule (e.g. after the war date moved): the reviewer runs on it first,
and if anything blocks, one revision is planned and reviewed again. Naive timestamps are rejected (422).

## Snapshot (`schemas.py::VillageSnapshot`)
`taken_at` (tz-aware), `source` (`export | screenshot | manual | sample`) + `sample` flag, `town_hall` (1–12),
`hero_hall`, `resources {gold, elixir, dark_elixir}`, `builders[{id, busy_until, busy_with}]`,
`lab {level, busy_until, busy_with}`, `buildings[{id, item, level}]`, `research {unit: level}`,
`heroes[{item, level, upgrading_until, marked_unavailable}]`, `army_focus[]`, `manual_fields[]`.
Item ids are the pinned game-data ids (`air-defense`, `archer-queen`, `balloon`, …).

## Import from the in-game export (`importer.py`)
Settings → More Settings → Data Export JSON. Entries `{data, lvl, cnt?, timer?}` are mapped by the
pinned data's `dataId` (Town Hall = 1000001); `cnt` expands into instances (`air-defense#1..4`); `timer`
means "upgrading now": building/hero timers occupy builders (earliest-free first), unit/spell/siege timers
occupy the Laboratory, hero timers set `upgrading_until`. Snapshot time = export `timestamp` (UTC).
The export has **no resource balances**, so `resources` is always entered by the player and listed in
`manual_fields`. Unknown ids (pets, crafted defenses, new items) are returned in `unmapped`, never guessed;
Town Hall above 12 is refused. Sample: `fixtures/export_th12_synthetic.json` (synthetic, not a real account).

## Upgrade & Economy Agent (`planner.py`)
- Builders and the Laboratory are scheduled independently, each from the moment it is free.
- Candidates are only next levels allowed by Town Hall, Laboratory level and Hero Hall caps; targets already
  upgrading are skipped. Laboratory and Hero Hall upgrades are left to the player.
- Priority (with reason on every job): research the player attacks with 50, heroes 45, army camp 40, key
  defenses 35, Clan Castle 30, offence research 25, other defenses 20; ties → shorter job first.
- **Resources are reserved across the whole schedule from the snapshot balance; no future income.** A job
  the balance cannot cover is `waiting`, with the shortfall in its reason.
- A hero upgrade overlapping the war window is never proposed. Every job is a `preview`.

## Chief Reviewer (`reviewer.py`)
Recomputes from the **original snapshot** and pinned data — never from the proposer's fields:
level sequence, unknown/busy/duplicate targets, TH / Lab / Hero Hall prerequisites, cost and duration,
worker existence / free time / overlap, the resource ledger in start order (`DOUBLE_SPEND` names the
earlier jobs that used the funds), and hero upgrades overlapping war (`HERO_WAR_CONFLICT`). Blocking issues
withhold approval; warnings: heroes already upgrading, ledger mismatch, sample data.

## Hero availability for Battle
Only confirmed facts change it: an in-progress upgrade in the snapshot, a schedule job listed in
`confirmed_job_ids`, or `marked_unavailable`. Suggested upgrades never do.

## First deliverable (tests: `tests/test_village.py`, sample: `fixtures/`)
- Idle Lab (level 10) starts Balloon 8 **now**; both builders (busy 3 h) start jobs at exactly +3 h.
- War moved from 10 Dec to 6 Dec: reviewer flags `HERO_WAR_CONFLICT` on `archer-queen->61`; the revision
  drops it, is re-reviewed and approved (`fixtures/plan_result_war_moved.json`).
- Separate double-spending test: Balloon 8 (5.0M) + Army Camp 10 (4.5M) on 9.0M Elixir → `DOUBLE_SPEND`.
- Plan + review run in about 1–2 ms.

## Data and credits
- [chiefpansancolt/clash-of-clans-data](https://github.com/chiefpansancolt/clash-of-clans-data) (MIT), commit
  `7afaa03`, compacted to `data/upgrades.json` by `tools/build_gamedata.py` (63 items, TH ≤ 13).
- The sample village is synthetic and labelled `source: "sample"`.
- This material is unofficial and is not endorsed by Supercell. For more information see Supercell's Fan
  Content Policy: www.supercell.com/fan-content-policy.

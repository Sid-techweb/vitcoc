# Progression coverage audit (Hero Hall, Blacksmith, magic items, storage)

Checked against the pinned game data (`chiefpansancolt/clash-of-clans-data` v0.19.1) and the code on `main`.
Nothing below is implemented from memory: where the pinned repo has the data, that is stated; where code does not use it, that is a gap.

| Mechanic | Data in the pinned repo | In the code today | Effect on advice |
|---|---|---|---|
| Hero Hall (level gates and hero level caps) | `home/army-buildings/hero-hall.json` | **Covered** by the Village planner and reviewer (`backend/village/gamedata.py`: `requirement_error`, `hero_cap`) | Hero upgrades are only suggested when the Hero Hall allows the level. |
| Army Camp and Spell Factory capacity | `army-camp.json`, `spell-factory.json`, `dark-spell-factory.json` | **Covered (new)** in `backend/battle/village_adapter.py` with `data/capacity.json` | Battle's troop and spell capacity now come from the village's buildings, or the player supplies them. |
| Hero availability from an upgrade | n/a (snapshot fact) | **Covered (new)**: only `marked_unavailable` or an `upgrading_until` still running at snapshot time makes a hero unavailable; suggested jobs never do | A suggestion cannot silently remove a hero from a plan. |
| Storage capacity (Gold, Elixir, Dark Elixir storages) | `home/resource-buildings/{gold,elixir,dark-elixir}-storage.json` | **Not covered.** The planner compares each job's cost with the current balance only | A job costing more than the village can ever store looks affordable once the balance is typed in, but could never be saved up for. Needs storage levels in the snapshot and importer. Village module work. |
| Blacksmith and hero equipment | `home/army-buildings/blacksmith.json`, `home/hero-equipment/*.json` | **Not covered.** Equipment levels, ore costs and Blacksmith prerequisites are not modelled | The planner never schedules equipment upgrades, and Battle does not know which equipment a hero wears or what its abilities add. |
| Magic items (books, hammers, potions) | `data/magic-items/**` | **Not covered** | Boosts such as Book of Building or Hammer of Building would shorten timers, but the planner uses full durations. Schedules are conservative (longer). |
| Clan Castle troops, traps, pets | n/a | Traps and Clan Castle troops are always shown as **uncertain**; pets are not modelled | Attack plans never rely on them. |

## What was deferred and why
Storage caps, Blacksmith, equipment and magic items all belong to the Village planner (`backend/village/`, owned by Sudharsan): they need new snapshot fields, importer mapping by `dataId` and reviewer checks, and they touch files another teammate is editing. They are documented here instead of being changed in this pass. The data for all of them is already in the pinned repo; none of it needs to be invented.

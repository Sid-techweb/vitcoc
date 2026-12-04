# Town Hall 19: what is verified and what is not (checked 2026-12-05)

**Result: not verifiable against a primary source. TH19 stays `provisional` everywhere** (`backend/rules/rules.json` status, the
"provisional data" label in every Town Hall picker, and the gap list shown when a TH19 layout is generated).

* The pinned machine-readable data (chiefpansancolt/clash-of-clans-data v0.19.1) stops at Town Hall 18.
* No Supercell release notes or in-game data export for TH19 were reachable from here, so nothing could be checked against the game.
* Secondary guides found by search (not primary, and they disagree on details):
  [clashma.com](https://clashma.com/en/blog/town-hall-19), [cocbasedrop.com](https://cocbasedrop.com/blog/town-hall-19-what-supercell-confirmed-2026),
  [cocwarbase.com](https://cocwarbase.com/town-hall-19/), [clashofpatates.com](https://www.clashofpatates.com/en/guides/th19-hdv19),
  [th19.site](https://th19.site/), [clashvault.app](https://www.clashvault.app/guides/town-hall-19-update-guide).
  They agree TH19 adds two new defenses, the Spiky Tower and the Firecracker Tower (one lists two of each), and a fifth Air Defense.
  **None gives a footprint (tile size) or a maximum level for either new tower.**
* Consequence in the product: the two new towers are listed as *not placed* with the reason "footprints and levels unverified", so a TH19
  layout is valid for everything that is known and says plainly what is missing.

To close this: take the footprints, counts and levels from Supercell's TH19 release notes or an in-game screen, put them in
`PROVISIONAL_TH19` in `backend/rules/tools/build_rules.py`, regenerate with that script, and flip the status only when every
field has a primary source.

"""Blacksmith equipment and magic items, planned from what the player actually holds.

Equipment: upgrades are instant and paid in ore, so they use no builder and never take a hero out of the war. Only
equipment the player owns is considered, only while the Blacksmith level allows it, and only if the ore balance the
player entered pays for it (ore is reserved across the list; none is assumed to arrive).
Magic items: only items in the player's inventory are ever suggested, never more than they hold.
 * Book of Heroes / Book of Everything: finish a hero upgrade that would otherwise run into the war, before it starts.
 * Hammer of Heroes: raise a hero one level at once, when the Hero Hall and Town Hall allow that level.
Other items (potions, snacks, Wall Rings, ...) are not planned; nothing here claims they are.
"""
from __future__ import annotations

from datetime import timedelta

from . import gamedata
from .schemas import EquipmentUpgrade, MagicItemUse, Ore, VillageSnapshot, WarWindow

MAX_EQUIPMENT_UPGRADES = 6
HERO_BOOKS = ("book-of-heroes", "book-of-everything")


def plan_equipment(snap: VillageSnapshot) -> tuple[list[EquipmentUpgrade], Ore | None, list[str]]:
    notes: list[str] = []
    if not snap.equipment:
        return [], snap.ore, notes
    if gamedata.blacksmith(snap) is None:
        return [], snap.ore, ["No Blacksmith in the village, so no equipment upgrades were planned."]
    if snap.ore is None:
        return [], None, ["Ore balances were not entered, so no equipment upgrades were planned. Enter shiny, glowy and "
                          "starry ore to include them."]
    bal = {"shiny": snap.ore.shiny, "glowy": snap.ore.glowy, "starry": snap.ore.starry}
    owned_heroes = {h.item for h in snap.heroes}
    cands = []
    for eq_id, lvl in snap.equipment.items():
        eq = gamedata.equipment(eq_id)
        if eq is None or gamedata.equipment_error(eq_id, lvl + 1, snap):
            continue
        cost = gamedata.ore_cost(eq_id, lvl + 1)
        if gamedata.ore_over_capacity(snap, cost):
            continue
        focus = 0 if eq.get("hero") in owned_heroes else 1  # equipment for a hero the player has comes first
        cands.append((focus, sum(cost.values()), eq_id, lvl, cost, eq))
    cands.sort(key=lambda c: (c[0], c[1], c[2]))
    out: list[EquipmentUpgrade] = []
    for focus, _, eq_id, lvl, cost, eq in cands:
        if len(out) >= MAX_EQUIPMENT_UPGRADES:
            break
        if any(bal[k] < v for k, v in cost.items()):
            continue
        for k, v in cost.items():
            bal[k] -= v
        out.append(EquipmentUpgrade(id=f"{eq_id}->{lvl + 1}", equipment=eq_id, name=f"{eq['name']} {lvl} -> {lvl + 1}",
                                    hero=eq.get("hero"), from_level=lvl, to_level=lvl + 1, reason=(
                                        "equipment for a hero you have" if focus == 0 else "owned equipment"),
                                    **cost))
    if not out and cands:
        notes.append("The ore you entered does not pay for any equipment upgrade yet.")
    return out, Ore(**bal), notes


def plan_magic(snap: VillageSnapshot, war: WarWindow) -> tuple[list[MagicItemUse], list[str]]:
    held = {k: v for k, v in snap.magic_items.items() if v > 0 and gamedata.magic_item(k)}
    if not held:
        return [], []
    left = dict(held)
    uses: list[MagicItemUse] = []
    notes: list[str] = []
    use_by = max(snap.taken_at, war.start - timedelta(minutes=5))

    def take(item_ids: tuple[str, ...]) -> str | None:
        for i in item_ids:
            if left.get(i, 0) > 0:
                left[i] -= 1
                return i
        return None

    for h in snap.heroes:
        if h.upgrading_until and h.upgrading_until > war.start and not h.marked_unavailable and (item := take(HERO_BOOKS)):
            it = gamedata.magic_item(item)
            uses.append(MagicItemUse(
                id=f"{item}:{h.item}", item=item, name=it["name"], target=h.item, use_by=use_by,
                effect="instant-complete",
                reason=f"{h.item} is upgrading until {h.upgrading_until.isoformat()}, past the war start; finishing it "
                       "before the war lets the hero fight"))
    if left.get("hammer-of-heroes", 0) > 0:
        busy = {h.item for h in snap.heroes if h.upgrading_until and h.upgrading_until > snap.taken_at}
        for h in sorted(snap.heroes, key=lambda h: (h.level, h.item)):
            if h.item in busy or h.marked_unavailable or gamedata.requirement_error(h.item, h.level + 1, snap):
                continue
            left["hammer-of-heroes"] -= 1
            uses.append(MagicItemUse(
                id=f"hammer-of-heroes:{h.item}", item="hammer-of-heroes", name="Hammer of Heroes", target=h.item,
                use_by=use_by, effect="instant-upgrade",
                reason=f"raises {h.item} from {h.level} to {h.level + 1} at once, with no cost or timer; the Hero Hall allows it"))
            break
    over = [k for k, v in held.items() if (m := gamedata.magic_item(k)) and m.get("max_capacity") and v > m["max_capacity"]]
    if over:
        notes.append("You entered more than the game lets you hold of: " + ", ".join(sorted(over)) + ".")
    return uses, notes

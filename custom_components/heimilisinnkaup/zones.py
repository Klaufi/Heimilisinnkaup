"""Zone discovery, import preview and verified linking to HA-managed Zones."""

from __future__ import annotations

from pathlib import Path
import re
from time import monotonic
from unicodedata import normalize
from uuid import uuid4

from .const import VERSION
from .stores import (
    CATALOG_FILENAME,
    STORE_FIELDS,
    coordinate_pair,
    distance_m,
    load_catalog,
    mutate,
    new_store,
    radius_m,
    store_fields,
)

CREATE_PATH = "/config/zone"
CREATE_TTL = 120
MANUAL = "manual"


def _slug(value: str) -> str:
    value = value.casefold().removeprefix("zone.").translate(str.maketrans({"ð": "d", "þ": "th", "æ": "ae"}))
    value = normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", value).strip("_")


def _distance(a: dict, b: dict) -> float | None:
    if a["latitude"] is None or b["latitude"] is None:
        return None
    return distance_m(a["latitude"], a["longitude"], b["latitude"], b["longitude"])


def _name_key(name: str) -> str:
    return _slug(name) or normalize("NFKC", name).casefold().strip()


def _matches(store: dict, zone: dict) -> bool:
    aliases = [store["name"], *store.get("aliases", ())]
    if store.get("catalog_id"):
        aliases.append(store["catalog_id"])
    zone_names = {_name_key(zone["name"]), _slug(zone["entity_id"])} - {""}
    return bool(zone_names & {_name_key(name) for name in aliases})


def _match(store: dict, zones: dict, reserved: set[str]) -> tuple:
    """Require both identity and location for any automatic geographic match."""
    candidates, exact = [], []
    for zone in zones.values():
        if zone["entity_id"] == "zone.home":
            continue
        same_identity = _matches(store, zone)
        distance = _distance(store, zone)
        nearby = distance is not None and distance <= max(store["radius"], zone["radius"])
        if not (same_identity or nearby):
            continue
        candidates.append(zone)
        if (
            same_identity and (distance is None or nearby) and zone["available"]
            and zone["entity_id"] not in reserved
        ):
            exact.append(zone)
    if len(exact) == 1:
        return "existing", exact[0], candidates
    return ("ambiguous" if candidates else "missing"), None, candidates


def _zone_fields(zone: dict) -> dict:
    return {**{key: zone[key] for key in ("latitude", "longitude", "radius")}, "zone": zone["entity_id"]}


class ZoneAdapter:
    """Track store links while leaving ownership and editing of Zones to HA."""

    def __init__(self, hass) -> None:
        self.hass = hass
        self._catalog = {
            "records": {},
            "regions": [],
            "available": False,
            "draft": False,
            "attribution": None,
        }
        self._plans = {}

    async def async_load(self) -> None:
        """Load reviewed packaged data, or a catalog in the development tree."""
        self._catalog = await self.hass.async_add_executor_job(self._load)

    def _load(self) -> dict:
        component = Path(__file__).parent
        production = component / "data" / CATALOG_FILENAME
        development = component.parents[1] / "data_draft" / CATALOG_FILENAME
        if production.is_file():
            return load_catalog(production)
        beta = component / "beta_catalog" / CATALOG_FILENAME
        if "-beta." in VERSION and beta.is_file():
            return load_catalog(beta, draft=True)
        if development.is_file():
            return load_catalog(development, draft=True)
        return self._catalog

    def catalog(self, region: str | None = None) -> dict:
        """List regions or a selected region's stores."""
        if region is not None and not isinstance(region, str):
            raise ValueError("Invalid catalog region")
        rows = [
            store for store in self._catalog["records"].values()
            if region is not None and store["region"] == region
        ]
        return {
            **{key: value for key, value in self._catalog.items() if key != "records"},
            "stores": sorted(rows, key=lambda row: (row["chain"].casefold(), row["name"].casefold())),
        }

    def zones(self) -> list[dict]:
        """Snapshot real entity IDs and their current geographic configuration."""
        result = []
        for state in self.hass.states.async_all("zone"):
            attrs = state.attributes
            try:
                latitude, longitude = coordinate_pair(attrs.get("latitude"), attrs.get("longitude"))
                radius = radius_m(attrs.get("radius"))
            except ValueError:
                continue
            result.append({
                "entity_id": state.entity_id,
                "name": attrs.get("friendly_name") or state.entity_id,
                "latitude": latitude,
                "longitude": longitude,
                "radius": radius,
                "passive": bool(attrs.get("passive")),
                "available": state.state not in {"unavailable", "unknown"} and latitude is not None,
            })
        return sorted(result, key=lambda row: (row["name"].casefold(), row["entity_id"]))

    def save(self, state: dict, data: dict) -> dict:
        """Verify linked Zones and preserve HA's coordinates and radius."""
        store_id = data.get("id")
        if store_id is not None and not isinstance(store_id, str):
            raise ValueError("Invalid store ID")
        existing = state["stores"].get(store_id, {})
        zone_id = data.get("zone", existing.get("zone"))
        if zone_id:
            zone = next((row for row in self.zones() if row["entity_id"] == zone_id and row["available"]), None)
            if zone is not None:
                data = {**data, **_zone_fields(zone)}
            elif zone_id != existing.get("zone"):
                raise ValueError("Zone entity is unavailable")
        return mutate(state, "store_save", data)

    def _selected(self, state: dict, data: dict) -> tuple[dict, dict]:
        if not isinstance(data, dict) or set(data) - {"ids", "draft", "choices", "token", "created"}:
            raise ValueError("Invalid Zone preview")
        ids = data.get("ids", [])
        choices = data.get("choices", {})
        if (
            not isinstance(ids, list) or len(ids) > 500
            or any(not isinstance(store_id, str) for store_id in ids)
            or not isinstance(choices, dict) or len(choices) > 501
        ):
            raise ValueError("Invalid Zone selection")
        selected = {}
        for store_id in ids:
            if store_id not in self._catalog["records"]:
                raise ValueError("Unknown catalog store")
            selected[store_id] = self._catalog["records"][store_id]
        if (draft := data.get("draft")) is not None:
            from .domain import Conflict

            if not isinstance(draft, dict) or set(draft) - (STORE_FIELDS | {"id", "revision"}):
                raise ValueError("Invalid manual store fields")
            if (store_id := draft.get("id")) is not None:
                if not isinstance(store_id, str):
                    raise ValueError("Invalid store ID")
                existing = state["stores"].get(store_id)
                if existing is None or type(draft.get("revision")) is not int or draft["revision"] != existing["revision"]:
                    raise Conflict("Store has changed; refresh before retrying")
                selected[MANUAL] = {**existing, **store_fields({**existing, **draft})}
            else:
                selected[MANUAL] = new_store(draft, store_id=MANUAL)
        if set(choices) - selected.keys():
            raise ValueError("Unknown Zone choice")
        return selected, choices

    def _preview(self, state: dict, data: dict) -> tuple[list, dict]:
        selected, choices = self._selected(state, data)
        zones = {zone["entity_id"]: zone for zone in self.zones()}
        linked_catalog = {
            row["catalog_id"]: row for row in state["stores"].values()
            if row["catalog_id"] is not None
        }
        rows = []
        for store_id, base in selected.items():
            existing = (
                state["stores"].get(base["id"])
                if store_id == MANUAL else linked_catalog.get(store_id)
            )
            if store_id == MANUAL and existing is None:
                matches = []
                for saved in state["stores"].values():
                    if saved["archived"] or saved["catalog_id"] is not None or not saved["zone"]:
                        continue
                    distance = _distance(saved, base)
                    if _name_key(saved["name"]) == _name_key(base["name"]) and (
                        saved["zone"] == base["zone"]
                        or (distance is not None and distance <= max(saved["radius"], base["radius"]))
                    ):
                        matches.append(saved)
                if len(matches) == 1:
                    existing = matches[0]
            store = {**base, **existing} if existing is not None and store_id != MANUAL else dict(base)
            if existing is not None and store_id == MANUAL and base["id"] == MANUAL:
                store["zone"] = existing["zone"]
            previously_linked = existing is not None and existing["zone"] is not None
            store["id"] = store_id
            choice = choices.get(store_id, {})
            if (
                not isinstance(choice, dict)
                or set(choice) - {"zone", "latitude", "longitude", "radius", "create"}
                or type(choice.get("create", False)) is not bool
                or (choice.get("create") and choice.get("zone"))
            ):
                raise ValueError("Invalid Zone choice")
            store["latitude"], store["longitude"] = coordinate_pair(
                choice.get("latitude", store["latitude"]),
                choice.get("longitude", store["longitude"]),
            )
            store["radius"] = radius_m(choice.get("radius", store["radius"]))
            zone_id = choice.get("zone", None if choice.get("create") else store["zone"])
            zone, candidates = None, []
            matching_manual = [
                row for row in state["stores"].values()
                if existing is None and store_id != MANUAL and row["catalog_id"] is None
                and not row["archived"] and row["zone"]
                and _name_key(row["name"]) == _name_key(store["name"])
            ]
            if zone_id is not None and not isinstance(zone_id, str):
                raise ValueError("Invalid Zone choice")
            if zone_id and zone_id in zones and zones[zone_id]["available"]:
                zone = zones[zone_id]
                status = "existing"
            elif zone_id:
                status = "ambiguous"
            else:
                reserved = {
                    row["zone"] for row in state["stores"].values()
                    if row["zone"] is not None and row is not existing and not row["archived"]
                    and not (len(matching_manual) == 1 and row is matching_manual[0])
                }
                status, zone, candidates = _match(store, zones, reserved)
            if (
                zone is not None and len(matching_manual) == 1
                and matching_manual[0]["zone"] == zone["entity_id"]
            ):
                existing = matching_manual[0]
                # Keep the household's existing adjustments and stable store ID.
                for field in ("name", "address", "hours", "enabled"):
                    store[field] = existing[field]
            can_create = (
                status == "ambiguous" and bool(candidates)
                and all(not _matches(store, candidate) for candidate in candidates)
                and store["latitude"] is not None
            )
            if can_create and choice.get("create"):
                status = "missing"
            rows.append({
                "store": {**store, **_zone_fields(zone)} if zone is not None else store,
                "status": status,
                "zone": zone,
                "candidates": candidates,
                "can_create": can_create,
                "explicit": bool(choice.get("zone") or (store_id == MANUAL and data["draft"].get("zone"))),
                "existing_id": existing["id"] if existing is not None else None,
                "previously_linked": previously_linked,
            })

        # An existing Zone auto-matching multiple selected stores is not a safe reuse.
        matches = {}
        for row in rows:
            if row["zone"]:
                matches.setdefault(row["zone"]["entity_id"], []).append(row)
        for row in rows:
            zone = row["zone"]
            if zone and not row["explicit"] and not row["previously_linked"] and len(matches[zone["entity_id"]]) > 1:
                row["status"] = "ambiguous"
                row["zone"] = None

        for row in rows:
            store, zone = row["store"], row["zone"]
            points = [
                {**other["store"], "store_id": other["store"]["id"]} for other in rows
                if other is not row
            ]
            points.extend(other for other in zones.values() if other != zone)
            overlaps = []
            for point in points:
                distance = _distance(store, point)
                if distance is not None and distance < store["radius"] + point["radius"]:
                    overlaps.append({
                        **{key: point[key] for key in ("name", "latitude", "longitude", "radius")},
                        **{key: point[key] for key in ("entity_id", "store_id") if key in point},
                        "distance_m": round(distance, 1),
                    })
            row["overlaps"] = sorted(overlaps, key=lambda overlap: overlap["distance_m"])
        return rows, zones

    def preview(self, state: dict, data: dict) -> dict:
        """Show the current match status, radius and overlaps before confirmation."""
        rows, _ = self._preview(state, data)
        return {"stores": rows, "create_path": CREATE_PATH}

    def prepare(self, state: dict, data: dict) -> dict:
        """Reserve creation for missing Zones after the preview is confirmed."""
        rows, zones = self._preview(state, data)
        now = monotonic()
        self._plans = {
            token: plan for token, plan in self._plans.items() if plan["expires"] > now
        }
        reserved = {
            item["key"] for plan in self._plans.values() if not plan["acknowledged"]
            for item in plan["items"].values()
        }
        token = uuid4().hex
        items = {}
        for row in rows:
            store = row["store"]
            if row["status"] != "missing" or store["latitude"] is None:
                continue
            key = _name_key(store["name"])
            if key in reserved:
                continue
            reserved.add(key)
            items[store["id"]] = {
                "key": key,
                "config": {
                    **{name: store[name] for name in ("name", "latitude", "longitude", "radius")},
                    "passive": False,
                    "icon": "mdi:cart",
                },
            }
        if items:
            self._plans[token] = {
                "expires": now + CREATE_TTL,
                "items": items,
                "before": set(zones),
                "acknowledged": False,
            }
        return {
            "token": token if items else None,
            "create": [{"id": store_id, "config": item["config"]} for store_id, item in items.items()],
            "stores": rows,
            "create_path": CREATE_PATH,
        }

    def _created_zone(self, store_id: str, item_id, plan: dict, zones: dict) -> dict | None:
        if not isinstance(item_id, str) or len(item_id) > 128 or store_id not in plan["items"]:
            return None
        from homeassistant.helpers import entity_registry

        entity_id = entity_registry.async_get(self.hass).async_get_entity_id("zone", "zone", item_id)
        if not entity_id or entity_id in plan["before"]:
            return None
        zone = zones.get(entity_id)
        if zone is None or not zone["available"]:
            return None
        expected = plan["items"][store_id]["config"]
        distance = _distance(expected, zone)
        if (
            _name_key(zone["name"]) == _name_key(expected["name"])
            and distance is not None and distance < 0.1
            and zone["radius"] == expected["radius"]
            and zone["passive"] is False
        ):
            return zone
        return None

    def confirm(self, state: dict, data: dict) -> dict:
        """Link each verified store after confirmation without mutating any Zone."""
        rows, zones = self._preview(state, data)
        token, created = data.get("token"), data.get("created", {})
        if (
            (token is not None and (not isinstance(token, str) or len(token) != 32))
            or not isinstance(created, dict)
            or set(created) - {row["store"]["id"] for row in rows}
            or any(item is not None and (not isinstance(item, str) or len(item) > 128) for item in created.values())
        ):
            raise ValueError("Invalid Zone creation response")
        plan = self._plans.get(token)
        if plan and plan["expires"] <= monotonic():
            self._plans.pop(token, None)
            plan = None

        results = []
        for row in rows:
            store, zone = row["store"], row["zone"]
            store_id = store["id"]
            existing = state["stores"].get(row["existing_id"])
            new_zone = self._created_zone(store_id, created.get(store_id), plan, zones) if plan else None
            if (
                new_zone is not None
                and not row["explicit"]
                and _name_key(store["name"]) == plan["items"][store_id]["key"]
                and (
                    not plan["acknowledged"]
                    or (existing and existing["zone"] == new_zone["entity_id"] and existing["zone_owned"])
                )
            ):
                zone = new_zone
            else:
                new_zone = None

            if zone is None:
                status = "error" if store_id in created else "review"
                results.append({"id": store_id, "status": status})
                continue

            if existing is None and store_id == MANUAL:
                # A repeated confirmation should reuse the store that was just linked.
                existing = next((
                    saved for saved in state["stores"].values()
                    if saved["catalog_id"] is None and saved["zone"] == zone["entity_id"]
                    and _name_key(saved["name"]) == _name_key(store["name"]) and not saved["archived"]
                ), None)

            zone_data = _zone_fields(zone)
            status = "created" if new_zone is not None else "reused"
            if existing is not None:
                fields = zone_data if store_id != MANUAL else {
                    **{key: store[key] for key in STORE_FIELDS},
                    **zone_data,
                }
                if existing["zone"] != zone["entity_id"] and new_zone is None:
                    status = "linked"
                saved = mutate(state, "store_save", {
                    **fields,
                    "id": existing["id"],
                    "revision": existing["revision"],
                })
                if store_id != MANUAL and existing["catalog_id"] is None:
                    for key in ("chain", "municipality", "region", "catalog_id"):
                        saved[key] = store[key]
                    if saved["revision"] == existing["revision"]:
                        saved["revision"] += 1
            else:
                catalog = {key: store[key] for key in ("chain", "municipality", "region", "catalog_id")}
                saved = new_store(
                    {**store, **zone_data},
                    store_id=store_id if store_id != MANUAL and store_id not in state["stores"] else None,
                    owned=new_zone is not None,
                    catalog=catalog,
                )
                state["stores"][saved["id"]] = saved
            if new_zone is not None and not saved["zone_owned"]:
                saved["zone_owned"] = True
                if existing is not None and saved["revision"] == existing["revision"]:
                    saved["revision"] += 1
            results.append({"id": store_id, "status": status, "store": saved, "zone": zone})

        return {"results": results, "create_path": CREATE_PATH}

    def acknowledge(self, data: dict) -> None:
        """Release reservations after a successful durable transaction."""
        if plan := self._plans.get(data.get("token")):
            plan["acknowledged"] = True

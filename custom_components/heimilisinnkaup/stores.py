"""Weekly opening hours, store records and the local Icelandic catalog."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_RADIUS = 40
CATALOG_FILENAME = "heimilisinnkaup_verslunarskra_hnit_40m.json"
CATALOG_STATUSES = {"address_matched", "user_confirmed_location", "public_source"}
TIME = re.compile(r"[0-9]{2}:[0-9]{2}")
IDENTIFIER = re.compile(r"[a-zA-Z0-9_-]{1,128}")
ZONE_ID = re.compile(r"zone\.[a-z0-9_]+")
SHA256 = re.compile(r"[0-9a-f]{64}")

STORE_FIELDS = {
    "name", "address", "enabled", "zone", "latitude", "longitude", "radius", "hours",
}
CATALOG_FIELDS = {"chain", "municipality", "region", "catalog_id"}


def minutes(value: str) -> int:
    """Parse HH:MM, including 24:00 for end times."""
    if not isinstance(value, str) or not TIME.fullmatch(value):
        raise ValueError("Invalid opening time")
    hour, minute = (int(part) for part in value.split(":"))
    if (0 <= hour <= 23 and 0 <= minute <= 59) or (hour, minute) == (24, 0):
        return hour * 60 + minute
    raise ValueError("Invalid opening time")


def normalize_hours(hours: dict) -> dict:
    """Return seven days of validated intervals, preserving overnight ownership."""
    if not isinstance(hours, dict) or set(hours) - set(DAYS):
        raise ValueError("Invalid weekly opening hours")
    result = {}
    for day in DAYS:
        slots = hours.get(day)
        if slots is None:
            slots = []
        elif isinstance(slots, dict) and set(slots) == {"from", "to"}:
            slots = [[slots["from"], slots["to"]]]
        if not isinstance(slots, list):
            raise ValueError("Invalid opening intervals")
        normalized = []
        for slot in slots:
            if not isinstance(slot, (list, tuple)) or len(slot) != 2:
                raise ValueError("Invalid opening interval")
            start, end = slot
            first, last = minutes(start), minutes(end)
            if first == 1440 or first == last:
                raise ValueError("Invalid opening interval")
            normalized.append([start, "24:00" if last == 0 else end])
        result[day] = normalized
    return result


def store_open(store: dict, now: datetime) -> bool:
    """Evaluate weekly hours in HA local time, with exclusive closing."""
    if store.get("enabled") is not True or store.get("archived"):
        return False
    try:
        hours = normalize_hours(store["hours"])
    except (KeyError, ValueError):
        return False

    weekday = now.weekday()
    current = now.hour * 60 + now.minute
    for start, end in hours[DAYS[weekday]]:
        first, last = minutes(start), minutes(end)
        if current >= first and (first > last or current < last):
            return True
    for start, end in hours[DAYS[(weekday - 1) % 7]]:
        first, last = minutes(start), minutes(end)
        if first > last and current < last:
            return True
    return False


def distance_m(latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float) -> float:
    """Return the great-circle distance between WGS84 points in metres."""
    lat_a, lat_b = radians(latitude_a), radians(latitude_b)
    h = sin((lat_b - lat_a) / 2) ** 2
    h += cos(lat_a) * cos(lat_b) * sin(radians(longitude_b - longitude_a) / 2) ** 2
    return 12_742_017.6 * asin(sqrt(min(1, max(0, h))))


def coordinate_pair(latitude: float | None, longitude: float | None) -> tuple:
    """Validate a complete WGS84 coordinate pair or a missing pair."""
    if latitude is None and longitude is None:
        return None, None
    if not (
        type(latitude) in (int, float) and -90 <= latitude <= 90
        and type(longitude) in (int, float) and -180 <= longitude <= 180
    ):
        raise ValueError("Invalid WGS84 coordinates")
    return float(latitude), float(longitude)


def radius_m(value) -> float:
    """Validate a radius expressed in metres."""
    if type(value) not in (int, float) or not 0 < value <= 20_000_000 or not isfinite(value):
        raise ValueError("Invalid Zone radius")
    return float(value)


def _text(value, size, blank=False) -> str:
    if not isinstance(value, str) or len(value) > size or (not blank and not value.strip()):
        raise ValueError("Invalid store text")
    return value.strip()


def _identifier(value) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid store ID")
    return value


def store_fields(data: Mapping) -> dict:
    """Validate editable fields, using defaults for new stores."""
    name = _text(data.get("name"), 160)
    address = _text(data.get("address", ""), 320, blank=True)
    enabled = data.get("enabled", True)
    if type(enabled) is not bool:
        raise ValueError("Invalid store status")
    zone = data.get("zone")
    if zone is not None and (not isinstance(zone, str) or not ZONE_ID.fullmatch(zone)):
        raise ValueError("Invalid Zone entity ID")
    latitude, longitude = coordinate_pair(data.get("latitude"), data.get("longitude"))
    return {
        "name": name,
        "address": address,
        "enabled": enabled,
        "zone": zone,
        "latitude": latitude,
        "longitude": longitude,
        "radius": radius_m(data.get("radius", DEFAULT_RADIUS)),
        "hours": normalize_hours(data.get("hours", {})),
    }


def new_store(data: Mapping, *, store_id: str | None = None, owned=False, catalog: Mapping | None = None) -> dict:
    """Build a validated record for a manual or imported store."""
    metadata = catalog or {}
    return {
        **store_fields(data),
        "id": _identifier(store_id) if store_id is not None else str(uuid4()),
        "revision": 0,
        "archived": False,
        "zone_owned": owned,
        "catalog_id": metadata.get("catalog_id"),
        "chain": metadata.get("chain"),
        "municipality": metadata.get("municipality"),
        "region": metadata.get("region"),
    }


def validate(state: dict) -> None:
    """Validate all persisted stores, including archived references."""
    records = state["stores"]
    if not isinstance(records, dict):
        raise ValueError("Invalid stores")
    seen_catalog = set()
    for store_id, store in records.items():
        if not isinstance(store, dict) or set(store) != STORE_FIELDS | CATALOG_FIELDS | {
            "id", "revision", "archived", "zone_owned",
        }:
            raise ValueError("Invalid store record")
        if store_id != store["id"] or _identifier(store_id) != store_id:
            raise ValueError("Invalid store ID")
        if type(store["revision"]) is not int or store["revision"] < 0:
            raise ValueError("Invalid store revision")
        if type(store["archived"]) is not bool or type(store["zone_owned"]) is not bool:
            raise ValueError("Invalid store flags")
        if (store["zone_owned"] and not store["zone"]) or (store["archived"] and store["enabled"]):
            raise ValueError("Invalid store flags")
        if any(store[key] != value for key, value in store_fields(store).items()):
            raise ValueError("Store fields are not normalized")
        if (catalog_id := store["catalog_id"]) is not None:
            _identifier(catalog_id)
            if catalog_id in seen_catalog:
                raise ValueError("Duplicate catalog link")
            seen_catalog.add(catalog_id)
        for key in ("chain", "municipality", "region"):
            if store[key] is not None:
                _text(store[key], 160)


def mutate(state: dict, action: str, data: dict) -> dict:
    """Create, update or archive a local store without touching a HA Zone."""
    if not isinstance(data, dict) or set(data) - (STORE_FIELDS | {"id", "revision"}):
        raise ValueError("Invalid store fields")
    records = state["stores"]
    store_id = data.get("id")
    if action == "store_save" and store_id is None:
        if "revision" in data:
            raise ValueError("A new store does not have a revision")
        result = new_store(data)
    else:
        from .domain import Conflict

        existing = records.get(_identifier(store_id))
        if existing is None or type(data.get("revision")) is not int or existing["revision"] != data["revision"]:
            raise Conflict("Store has changed; refresh before retrying")
        if action == "store_save":
            changes = store_fields({**existing, **data})
            result = {**existing, **changes}
            result["zone_owned"] = existing["zone_owned"] and result["zone"] == existing["zone"]
            if changes["enabled"]:
                result["archived"] = False
        elif action == "store_archive":
            if set(data) != {"id", "revision"}:
                raise ValueError("Invalid archive fields")
            result = {**existing, "archived": True, "enabled": False}
        else:
            raise ValueError("Invalid store action")
        if result != existing:
            result["revision"] += 1
    records[result["id"]] = result
    return result


def _https(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid catalog source URL")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Invalid catalog source URL")
    return value


def _release_review(document: dict) -> None:
    """Require documented rights to the catalog and each non-HMS location."""
    review = document.get("release_review")
    if document.get("status") != "release_reviewed" or not isinstance(review, dict):
        raise ValueError("Catalog redistribution review is incomplete")
    reviewed_at = review.get("reviewed_at")
    if not isinstance(reviewed_at, str):
        raise ValueError("Catalog review date is missing")
    date.fromisoformat(reviewed_at)
    _https(review.get("redistribution_evidence"))
    for row in document["stores"]:
        if row["status"] == "address_matched" and row.get("hms_match"):
            continue
        location = row.get("location_confirmation") or {}
        if location.get("redistribution_source_verified") is not True:
            raise ValueError("Catalog contains a location with unverified redistribution rights")
        _https(location.get("source_url"))
        _https(location.get("redistribution_evidence"))


def load_catalog(path: Path, *, draft=False) -> dict:
    """Read and validate the packaged catalog or an explicitly local draft."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema_version") != 1 or document.get("country") != "IS":
        raise ValueError("Unsupported catalog schema")
    coordinate_source = document.get("coordinate_source")
    if not isinstance(coordinate_source, dict) or not SHA256.fullmatch(str(coordinate_source.get("sha256", ""))):
        raise ValueError("Catalog coordinate provenance is missing")
    _https(coordinate_source.get("url"))
    attribution = _text(coordinate_source.get("attribution"), 320)
    if not isinstance(document.get("stores"), list) or not document["stores"]:
        raise ValueError("Catalog stores are missing")

    records = {}
    for row in document["stores"]:
        if not isinstance(row, dict) or row.get("status") not in CATALOG_STATUSES:
            raise ValueError("Invalid catalog store status")
        store_id = _identifier(row.get("id"))
        if store_id in records:
            raise ValueError("Duplicate catalog store ID")
        hours = row.get("weekly_hours")
        if not isinstance(hours, dict) or set(hours) != set(DAYS):
            raise ValueError("Catalog store must define all seven weekdays")
        coordinates = coordinate_pair(row.get("latitude"), row.get("longitude"))
        if coordinates[0] is None or row.get("suggested_radius_m") != DEFAULT_RADIUS:
            raise ValueError("Catalog store must define coordinates and a 40 m radius")
        aliases = row.get("aliases", [])
        if not isinstance(aliases, list):
            raise ValueError("Invalid catalog store aliases")
        metadata = {
            name: _text(row.get(name), 160) for name in ("chain", "municipality", "region")
        }
        if metadata["region"] != "Höfuðborgarsvæðið" and metadata["region"] != metadata["municipality"]:
            raise ValueError("Invalid catalog region")
        data = {
            "name": row.get("name"),
            "address": _text(row.get("address"), 320),
            "latitude": coordinates[0],
            "longitude": coordinates[1],
            "radius": DEFAULT_RADIUS,
            "hours": hours,
        }
        records[store_id] = {
            **new_store(data, store_id=store_id, catalog={**metadata, "catalog_id": store_id}),
            "aliases": [_text(alias, 160) for alias in aliases],
            "source_url": _https(row.get("source_url")),
            "icon": "mdi:cart",
        }

    if not draft:
        _release_review(document)
    return {
        "records": records,
        "regions": [
            {"name": name, "count": count}
            for name, count in sorted(Counter(store["region"] for store in records.values()).items(), key=lambda item: item[0].casefold())
        ],
        "available": True,
        "draft": draft,
        "attribution": attribution,
    }


def automation_catalog(records: Mapping, now: datetime) -> list[dict]:
    """Project only enabled, linked stores; never export household activity."""
    return [
        {
            "id": store_id,
            "name": store["name"],
            "zone": store["zone"],
            "enabled": True,
            "hours": normalize_hours(store["hours"]),
            "is_open": store_open(store, now),
        }
        for store_id, store in sorted(records.items())
        if store.get("enabled") is True
        and not store.get("archived")
        and store.get("zone")
    ]

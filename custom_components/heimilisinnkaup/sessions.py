"""Household member, shopping session and visit state independent of Home Assistant."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4
import math
import re

from .stores import distance_m

_UNKNOWN = {None, "unknown", "unavailable"}
_DEPARTURE_GRACE = timedelta(seconds=60)
_ENTITY_ID = re.compile(r"[a-z_]+\.[a-z0-9_]+")
_MODES = ("auto", "manual", "off")
_RECIPIENT_KINDS = ("entity", "action")


def _string(value, limit=160):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def _entity_id(value, domain):
    return (
        isinstance(value, str)
        and value.startswith(f"{domain}.")
        and len(value) <= 255
        and _ENTITY_ID.fullmatch(value) is not None
    )


def _time(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Timestamp must include a time zone")
    return parsed


def _recipient(value):
    if (
        not isinstance(value, dict)
        or value.get("kind") not in _RECIPIENT_KINDS
        or not _entity_id(value.get("id"), "notify")
        or type(value.get("confirmed")) is not bool
    ):
        raise ValueError("Invalid notification recipient")
    binding = value.get("binding")
    if (value["confirmed"] or binding is not None) and not _string(binding, 512):
        raise ValueError("Missing notification recipient binding")
    return {
        "kind": value["kind"],
        "id": value["id"],
        "confirmed": value["confirmed"],
        **({"binding": binding} if binding is not None else {}),
    }


def _member(member_id, name, person, user_id, mode, recipients, revision):
    if (
        not _string(member_id)
        or not _string(name)
        or (person is not None and not _entity_id(person, "person"))
        or (user_id is not None and not _string(user_id))
        or (person is None and user_id is None)
        or mode not in _MODES
        or type(revision) is not int
        or revision < 0
        or not isinstance(recipients, list)
        or len(recipients) > 30
    ):
        raise ValueError("Invalid household member")
    targets = [_recipient(recipient) for recipient in recipients]
    if len({(target["kind"], target["id"]) for target in targets}) != len(targets):
        raise ValueError("Duplicate notification recipients")
    return {
        "id": member_id,
        "name": name.strip(),
        "person": person,
        "user_id": user_id,
        "mode": mode,
        "recipients": targets,
        "revision": revision,
    }


def _validate_members(members):
    for key in ("person", "user_id"):
        values = [member[key] for member in members.values() if member[key] is not None]
        if len(set(values)) != len(values):
            raise ValueError("A household member is already linked to this person or user")


def validate(state):
    """Reject malformed persisted member, session and entry data before use."""
    for member_id, member in state["members"].items():
        if not isinstance(member, dict) or member.get("id") != member_id:
            raise ValueError("Invalid member ID")
        normalized = _member(
            member_id, member.get("name"), member.get("person"), member.get("user_id"),
            member.get("mode"), member.get("recipients"), member.get("revision"),
        )
        if normalized != member:
            raise ValueError("Invalid household member data")
    _validate_members(state["members"])

    for actor, session in state["sessions"].items():
        if (
            not isinstance(session, dict)
            or not _string(actor)
            or session.get("actor") != actor
            or _time(session.get("at")) is None
            or (session.get("store") is not None and not _string(session["store"]))
        ):
            raise ValueError("Invalid shopping session")
        _time(session.get("outside_at"))

    for member_id, visit in state["visits"].items():
        if member_id not in state["members"] or not isinstance(visit, dict):
            raise ValueError("Invalid store visit")
        if any(visit.get(key) is not None and not _string(visit[key]) for key in ("store", "candidate")):
            raise ValueError("Invalid visit store")
        for key in ("entered_at", "outside_at", "sent_at", "last_sent"):
            _time(visit.get(key))
        actions = visit.get("actions")
        if not isinstance(actions, dict) or len(actions) > 30:
            raise ValueError("Invalid visit actions")
        for token, grant in actions.items():
            if (
                not _string(token, 256)
                or not isinstance(grant, dict)
                or not _string(grant.get("user_id"))
                or not _string(grant.get("store"))
                or not _string(grant.get("binding"), 512)
                or not _entity_id(grant.get("recipient_id"), "notify")
                or _time(grant.get("expires_at")) is None
            ):
                raise ValueError("Invalid visit action")


def mutate(state, action, data, actor, now):
    """Apply an already authorized and (for members) device-verified command."""
    if action == "session_start":
        store_id = data.get("store")
        if store_id is not None:
            store = state["stores"].get(store_id) if isinstance(store_id, str) else None
            if not store or not store.get("enabled") or store.get("archived"):
                raise ValueError("Shopping store is unavailable")
        if not _string(actor) or now.utcoffset() is None:
            raise ValueError("Invalid shopping session actor or time")
        session = state["sessions"].get(actor)
        if session is None:
            session = {"actor": actor, "store": store_id, "at": now.isoformat(), "outside_at": None}
            state["sessions"][actor] = session
        elif "store" in data and session["store"] != store_id:
            session.update(store=store_id, outside_at=None)
        return {"actor": actor, "store": session["store"], "at": session["at"]}
    if action == "session_stop":
        state["sessions"].pop(actor, None)
        return {}
    if action == "member_save":
        member_id = data.get("id")
        if member_id is None:
            member_id = uuid4().hex
            previous = None
        else:
            if not _string(member_id) or member_id not in state["members"]:
                raise ValueError("Unknown household member")
            previous = state["members"][member_id]
            if "revision" in data and data["revision"] != previous["revision"]:
                from .domain import Conflict

                raise Conflict("Household member changed")
        revision = 0 if previous is None else previous["revision"] + 1
        member = _member(
            member_id, data.get("name"), data.get("person"), data.get("user_id"),
            data.get("mode", "auto"), data.get("recipients", []), revision,
        )
        state["members"][member_id] = member
        _validate_members(state["members"])
        if previous is not None and any(member[key] != previous[key] for key in ("person", "user_id")):
            # Changing identity invalidates any old action while retaining rate limiting.
            previous_visit = state["visits"].get(member_id)
            if previous_visit:
                visit = new_visit()
                visit["last_sent"] = previous_visit["last_sent"]
                state["visits"][member_id] = visit
            if previous["user_id"] is not None:
                state["sessions"].pop(previous["user_id"], None)
        return {"id": member_id, "revision": revision}
    if action == "member_remove":
        member_id = data.get("id")
        if not _string(member_id):
            raise ValueError("Unknown household member")
        if (member := state["members"].get(member_id)) is not None:
            if "revision" in data and data["revision"] != member["revision"]:
                from .domain import Conflict

                raise Conflict("Household member changed")
            del state["members"][member_id]
            state["visits"].pop(member_id, None)
            state["sessions"].pop(member["user_id"], None)
        return {}
    raise ValueError("Unknown household action")


@dataclass(frozen=True)
class Location:
    """Definite store visits/departures and any plausible overlap."""

    inside: frozenset[str] = frozenset()
    outside: frozenset[str] = frozenset()
    possible: frozenset[str] = frozenset()

    @property
    def unique_store(self):
        if len(self.inside) == 1 and not (self.possible - self.inside):
            return next(iter(self.inside))
        return None


def _coordinate(value, bound):
    return type(value) in (float, int) and math.isfinite(value) and abs(value) <= bound


def _coordinates(attributes):
    latitude, longitude = attributes.get("latitude"), attributes.get("longitude")
    if _coordinate(latitude, 90) and _coordinate(longitude, 180):
        return latitude, longitude
    return None


def locate(stores, person, zones):
    """Resolve confirmed person presence against live Zone geometry."""
    if person is None or person.state in _UNKNOWN:
        return Location()
    point = _coordinates(person.attributes)
    accuracy = person.attributes.get("gps_accuracy")
    if accuracy is None:
        accuracy = 0
    elif not _coordinate(accuracy, 20_000_000) or accuracy < 0:
        return Location()
    raw_zones = person.attributes.get("in_zones")
    reported = {value for value in raw_zones if isinstance(value, str)} if isinstance(raw_zones, (list, tuple)) else set()
    label = person.state.casefold()
    named_zones = {
        zone.entity_id
        for zone in zones.values()
        if zone.state not in _UNKNOWN
        and (
            zone.entity_id.casefold() == label
            or str(zone.attributes.get("friendly_name", zone.entity_id)).casefold() == label
        )
    }
    inside, outside, possible = set(), set(), set()
    for store_id, store in stores.items():
        active = store.get("enabled") and not store.get("archived")
        zone = zones.get(store.get("zone"))
        if zone is None or zone.state in _UNKNOWN:
            continue
        center = _coordinates(zone.attributes)
        radius = zone.attributes.get("radius")
        if point is not None and center is not None and _coordinate(radius, 20_000_000) and radius > 0:
            distance = distance_m(*point, *center)
            if distance - accuracy >= radius:
                outside.add(store_id)
            elif active:
                if distance + accuracy < radius:
                    inside.add(store_id)
                else:
                    possible.add(store_id)
        elif zone.entity_id in reported:
            if active:
                inside.add(store_id)
        elif named_zones:
            if active and zone.entity_id in named_zones:
                if len(named_zones) == 1:
                    inside.add(store_id)
                else:
                    possible.add(store_id)
            elif zone.entity_id not in named_zones and len(named_zones) == 1:
                outside.add(store_id)
    return Location(frozenset(inside), frozenset(outside), frozenset(possible))


def update_sessions(state, locations, now, *, reset=False):
    """End sessions on confirmed departure or their absolute maximum age."""
    settings = state["settings"]
    maximum = timedelta(minutes=settings.get("maximum_session_minutes", 120))
    departure = timedelta(minutes=settings.get("departure_minutes", 5))
    close_on_departure = settings.get("session_auto_close", True)
    for actor, session in list(state["sessions"].items()):
        if now - _time(session["at"]) >= maximum:
            del state["sessions"][actor]
            continue
        location = locations.get(actor, Location())
        if not close_on_departure or session["store"] not in location.outside:
            session["outside_at"] = None
            continue
        if reset or not session.get("outside_at"):
            session["outside_at"] = now.isoformat()
        elif now - _time(session["outside_at"]) >= departure:
            del state["sessions"][actor]


def new_visit():
    """Create the current visit record and rate-limit state for one member."""
    return {
        "store": None,
        "candidate": None,
        "entered_at": None,
        "outside_at": None,
        "sent_at": None,
        "last_sent": None,
        "actions": {},
    }


def update_visit(visit, location, now, *, reset=False):
    """Preserve delivery suppression across GPS dropouts and reloads."""
    current = location.unique_store
    if reset or current != visit["candidate"]:
        visit["candidate"] = current
        visit["entered_at"] = now.isoformat() if current is not None else None
    if visit["store"] is None:
        visit["store"] = current
    elif visit["store"] not in location.outside:
        visit["outside_at"] = None
    elif reset or visit["outside_at"] is None:
        visit["outside_at"] = now.isoformat()
    elif now - _time(visit["outside_at"]) >= _DEPARTURE_GRACE:
        visit.update(store=current, outside_at=None, sent_at=None, actions={})
    for token, grant in list(visit["actions"].items()):
        if now >= _time(grant["expires_at"]):
            del visit["actions"][token]


def due(visit, now, dwell_seconds, cooldown_minutes):
    """Require fresh uninterrupted dwell and persistent per-member cooldown."""
    entered = _time(visit["entered_at"])
    last_sent = _time(visit["last_sent"])
    return (
        visit["store"] is not None
        and visit["store"] == visit["candidate"]
        and entered is not None
        and now - entered >= timedelta(seconds=dwell_seconds)
        and visit["sent_at"] is None
        and (last_sent is None or now - last_sent >= timedelta(minutes=cooldown_minutes))
    )

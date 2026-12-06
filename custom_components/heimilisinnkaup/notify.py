"""Home Assistant recipients and location-based shopping reminders."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, timedelta
import logging
from secrets import token_urlsafe

from homeassistant.components.notify.const import NotifyEntityFeature
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import EventOrigin, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import slugify

from . import sessions
from .settings import local_dashboard_path
from .stores import store_open

_LOGGER = logging.getLogger(__name__)
_ACTION_EVENT = "mobile_app_notification_action"
_ACTION_PREFIX = "HEIMILISINNKAUP_START_"
_CHECK_INTERVAL = timedelta(seconds=5)
_GENERIC_ACTIONS = {
    "clear", "dismiss", "mobile_app", "notify", "persistent_notification",
    "reload", "send_message",
}
_OFFLINE_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}


@dataclass(frozen=True)
class Recipient:
    """An addressable notify target and the identity it is bound to."""

    kind: str
    id: str
    name: str
    available: bool
    binding: str | None
    device_id: str | None = None
    entry_id: str | None = None
    owner: str | None = None
    os: str | None = None
    title: bool = False

    @property
    def actions(self):
        return self.kind == "action" and self.os in ("ios", "android") and bool(self.owner)

    @property
    def key(self):
        return self.kind, self.id

    def public(self):
        return {
            "kind": self.kind, "id": self.id, "name": self.name,
            "available": self.available, "actions": self.actions, "os": self.os,
            "binding": self.binding,
        }


@dataclass(frozen=True)
class MobileDevice:
    """Registration information used to match actions to tracker devices."""

    name: str
    entry_id: str
    device_id: str | None
    owner: str | None
    os: str | None

    @property
    def binding(self):
        return f"mobile_app:{self.entry_id}:{self.device_id or ''}:{self.owner or ''}"


def _people(hass):
    return {
        person.entity_id: {
            "id": person.entity_id,
            "name": person.name,
            "user_id": person.attributes.get("user_id"),
        }
        for person in hass.states.async_all("person")
    }


def _recipients(hass):
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    mobile_by_entry = {}
    mobile_by_action = defaultdict(list)
    for entry in hass.config_entries.async_entries("mobile_app"):
        device_name = entry.data.get("device_name", entry.title)
        if not isinstance(device_name, str):
            continue
        devices = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        mobile_devices = [
            device for device in devices
            if any(domain == "mobile_app" for domain, _ in device.identifiers)
        ]
        device = mobile_devices[0] if len(mobile_devices) == 1 else None
        raw_os = entry.data.get("os_name")
        os_name = raw_os.casefold() if isinstance(raw_os, str) else None
        registration = MobileDevice(
            device_name, entry.entry_id, device.id if device else None,
            entry.data.get("user_id"), "ios" if os_name == "ipados" else os_name,
        )
        mobile_by_entry[entry.entry_id] = registration
        mobile_by_action[slugify(f"mobile_app_{device_name}")].append(registration)

    targets = {}
    entity_service = hass.services.has_service("notify", "send_message")
    notify_states = {state.entity_id: state for state in hass.states.async_all("notify")}
    notify_entities = {
        entry.entity_id: entry
        for entry in entity_registry.entities.values()
        if entry.domain == "notify"
    }
    for entity_id in notify_states.keys() | notify_entities.keys():
        entry = notify_entities.get(entity_id)
        entity = notify_states.get(entity_id)
        mobile = mobile_by_entry.get(entry.config_entry_id) if entry else None
        name = entity.name if entity else (entry.name or entry.original_name or entity_id)
        binding = (
            f"{mobile.binding}:{entry.id}"
            if mobile else f"entity:{entry.id if entry else entity_id}"
        )
        available = bool(
            entity_service and entity and entity.state != STATE_UNAVAILABLE
            and (not entry or not entry.disabled)
        )
        features = entity.attributes.get("supported_features", 0) if entity else 0
        recipient = Recipient(
            "entity", entity_id, name, available, binding,
            entry.device_id if entry else None, entry.config_entry_id if entry else None,
            mobile.owner if mobile else None, mobile.os if mobile else None,
            bool(isinstance(features, int) and features & NotifyEntityFeature.TITLE),
        )
        targets[recipient.key] = recipient
    for action in hass.services.async_services().get("notify", {}):
        if action in _GENERIC_ACTIONS:
            continue
        target_id = f"notify.{action}"
        if action.startswith("mobile_app_"):
            matches = mobile_by_action[action]
            mobile = matches[0] if len(matches) == 1 else None
            recipient = Recipient(
                "action", target_id, mobile.name if mobile else target_id, mobile is not None,
                mobile.binding if mobile else None, mobile.device_id if mobile else None,
                mobile.entry_id if mobile else None, mobile.owner if mobile else None,
                mobile.os if mobile else None, title=True,
            )
        else:
            recipient = Recipient("action", target_id, target_id, True, f"action:{target_id}")
        targets[recipient.key] = recipient
    return targets


def _suggested(hass, person_id, recipients):
    person = hass.states.get(person_id) if person_id else None
    if person is None:
        return []
    registry = er.async_get(hass)
    trackers = [
        registry.async_get(entity_id)
        for entity_id in person.attributes.get("device_trackers", ())
    ]
    device_ids = {row.device_id for row in trackers if row and row.device_id}
    entry_ids = {
        row.config_entry_id
        for row in trackers
        if row and row.platform == "mobile_app" and row.config_entry_id
    }
    matched = {}
    # Prefer the Companion action on a phone with both APIs. It supports buttons.
    for target in sorted(recipients.values(), key=lambda row: (not row.actions, row.id)):
        if (
            not target.available or not target.binding
            or (target.owner and person.attributes.get("user_id") not in (None, target.owner))
        ):
            continue
        if target.device_id in device_ids or target.entry_id in entry_ids:
            matched.setdefault(target.device_id or target.entry_id, target)
    return sorted(target.id for target in matched.values())


def _selected(member, recipients, user_id=None):
    """Choose only recipients still bound to the confirmed live device."""
    selected = {}
    owner = member["user_id"] or user_id
    for choice in member["recipients"]:
        target = recipients.get((choice["kind"], choice["id"]))
        if (
            not choice["confirmed"]
            or target is None
            or not target.available
            or target.binding != choice.get("binding")
            or (owner and target.owner and owner != target.owner)
        ):
            continue
        identity = target.entry_id if target.os and target.entry_id else target.key
        existing = selected.get(identity)
        if existing is None or (target.actions and not existing.actions):
            selected[identity] = target
    return list(selected.values())


def _pending(state, store_id):
    products = []
    for product in state["products"].values():
        request = product.get("request")
        if request is not None and not product.get("archived"):
            stores = request.get("stores", [])
            products.append((bool(stores and store_id not in stores), product["name"], request))
    return sorted(products, key=lambda row: (row[0], row[1].casefold()))


def _copy(language):
    if language == "is":
        return {
            "title": "Innkaup", "matches": "Vörur sem henta þessari verslun",
            "other": "Aðrar vörur á innkaupalistanum", "more": "Fleiri vörur",
            "start": "Hefja innkaup", "list": "Opna innkaupalista",
            "test_title": "Heimilisinnkaup",
            "test": "Prufutilkynning frá Heimilisinnkaupum.",
        }
    return {
        "title": "Shopping", "matches": "Items suited to this store",
        "other": "Other items on the shopping list", "more": "More items",
        "start": "Start shopping", "list": "Open shopping list",
        "test_title": "Heimilisinnkaup",
        "test": "Test notification from Heimilisinnkaup.",
    }


def _message(copy, store, products):
    matching = sum(not other for other, _, _ in products)
    lines = [f"{copy['matches']}: {matching}"]
    shown = 0
    for _, name, request in products:
        quantity = request.get("quantity")
        name = " ".join(name.split())[:100]
        unit = request.get("unit")
        unit_suffix = f" {' '.join(unit.split())[:40]}" if unit else ""
        line = f"• {name}" if quantity is None else f"• {name} × {quantity}{unit_suffix}"
        if shown >= 8 or sum(map(len, lines)) + len(line) > 600:
            break
        lines.append(line)
        shown += 1
    if shown < len(products):
        lines.append(f"{copy['more']}: {len(products) - shown}")
    lines.append(f"{copy['other']}: {len(products) - matching}")
    return f"🛒 {copy['title']} – {store['name']}", "\n".join(lines)


def _payload(target, title, message, path, copy, token=None):
    """Send deep links only through verified Companion action capabilities."""
    body = {"message": message}
    if target.title:
        body["title"] = title
    else:
        body["message"] = f"{title}\n{message}"
    if target.actions:
        data = {"url" if target.os == "ios" else "clickAction": path}
        actions = []
        if token:
            actions.append({
                "action": token, "title": copy["start"], "authenticationRequired": True,
            })
        actions.append({"action": "URI", "title": copy["list"], "uri": path})
        data["actions"] = actions
        body["data"] = data
    return body


async def _send(hass, target, body):
    async with asyncio.timeout(20):
        if target.kind == "entity":
            await hass.services.async_call(
                "notify", "send_message", body, blocking=True,
                target={"entity_id": target.id},
            )
        else:
            await hass.services.async_call(
                "notify", target.id.split(".", 1)[1], body, blocking=True,
            )


class NotificationEngine:
    """Track current visits and send at most one reminder per visit."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.hass = runtime.hass
        self._unsubs = []
        self._tasks = set()
        self._started = False
        self._reset = True
        self._lock = asyncio.Lock()

    @callback
    def start(self):
        if self._started:
            return
        self._started = True
        self._reset = True
        self._unsubs.extend((
            async_track_time_interval(
                self.hass, self._interval, _CHECK_INTERVAL,
                name="Heimilisinnkaup shopping visit check",
            ),
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._state_changed, self._tracked_entity,
            ),
            self.hass.bus.async_listen(_ACTION_EVENT, self._notification_action),
        ))
        self._queue(self.tick(), "Heimilisinnkaup startup visit check")

    async def stop(self):
        self._started = False
        for unsubscribe in self._unsubs:
            unsubscribe()
        self._unsubs.clear()
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    @callback
    def _queue(self, coroutine, name):
        task = self.hass.async_create_background_task(coroutine, name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @callback
    def _interval(self, _now):
        if self._started and not self._lock.locked():
            self._queue(self.tick(), "Heimilisinnkaup scheduled visit check")

    @callback
    def _tracked_entity(self, event_data):
        entity_id = event_data["entity_id"]
        if entity_id.startswith("zone."):
            return any(
                store.get("zone") == entity_id
                for store in self.runtime.state["stores"].values()
            )
        if entity_id.startswith("person."):
            return any(
                member.get("person") == entity_id
                for member in self.runtime.state["members"].values()
            )
        return False

    @callback
    def _state_changed(self, event):
        if self._started:
            observed = event.data["entity_id"], event.data["new_state"]
            self._queue(self.tick(observed), "Heimilisinnkaup location change")

    @callback
    def _notification_action(self, event):
        token = event.data.get("action")
        if (
            self._started
            and event.origin is EventOrigin.remote
            and isinstance(token, str)
            and token.startswith(_ACTION_PREFIX)
            and len(token) <= 256
            and event.context.user_id
        ):
            self._queue(
                self._handle_action(token, event.context.user_id),
                "Heimilisinnkaup notification action",
            )

    def _language(self, choice=None):
        language = choice or self.runtime.state["settings"]["language"]
        if language == "ha":
            language = self.hass.config.language
        return "is" if language.casefold().split("-", 1)[0] == "is" else "en"

    def _zones(self, observed=None):
        zones = {zone.entity_id: zone for zone in self.hass.states.async_all("zone")}
        if observed and observed[0].startswith("zone."):
            if observed[1] is None:
                zones.pop(observed[0], None)
            else:
                zones[observed[0]] = observed[1]
        return zones

    def _location(self, state, member, zones, observed=None):
        person_id = member.get("person")
        if person_id is None:
            return sessions.Location()
        person = observed[1] if observed and observed[0] == person_id else self.hass.states.get(person_id)
        if person is not None:
            linked_user = person.attributes.get("user_id")
            if linked_user and member.get("user_id") and linked_user != member["user_id"]:
                return sessions.Location()
            source = person.attributes.get("source")
            if source:
                source_state = self.hass.states.get(source)
                if (
                    not source.startswith("device_tracker.") or source_state is None
                    or source_state.state in _OFFLINE_STATES
                ):
                    return sessions.Location()
        return sessions.locate(state["stores"], person, zones)

    def suggest_store(self, actor):
        state = self.runtime.state
        member = next((row for row in state["members"].values() if row["user_id"] == actor), None)
        return self._location(state, member, self._zones()).unique_store if member else None

    def _member_targets(self, member, recipients):
        person = self.hass.states.get(member["person"]) if member["person"] else None
        owner = person.attributes.get("user_id") if person else None
        return _selected(member, recipients, owner)

    def has_ready_member(self, state):
        """Return whether a configured member can receive at least one notification."""
        recipients = _recipients(self.hass)
        return any(
            member["person"] and self.hass.states.get(member["person"]) and member["mode"] != "off"
            and self._member_targets(member, recipients)
            for member in state["members"].values()
        )

    async def discover(self, person=None):
        persons = _people(self.hass)
        if person is not None and (
            not isinstance(person, str) or not sessions._entity_id(person, "person")
        ):
            raise ValueError("Invalid person")
        users = await self.hass.auth.async_get_users()
        recipients = _recipients(self.hass)
        return {
            "persons": sorted(persons.values(), key=lambda row: row["name"].casefold()),
            "users": [
                {"id": user.id, "name": user.name or user.id}
                for user in sorted(users, key=lambda row: (row.name or row.id).casefold())
                if user.is_active and not user.system_generated
            ],
            "recipients": [
                target.public()
                for target in sorted(recipients.values(), key=lambda row: (row.name.casefold(), row.id))
            ],
            "suggested": _suggested(self.hass, person, recipients),
        }

    async def prepare_member(self, data):
        """Bind explicit confirmation to a current recipient identity."""
        person = data.get("person")
        user_id = data.get("user_id")
        person = None if person == "" else person
        user_id = None if user_id == "" else user_id
        members = self.runtime.state["members"]
        member_id = data.get("id")
        previous = members.get(member_id, {}) if isinstance(member_id, str) else {}
        person_info = None
        if person is not None:
            if not sessions._entity_id(person, "person"):
                raise ValueError("Invalid person")
            person_info = _people(self.hass).get(person)
            if person_info is None and person != previous.get("person"):
                raise ValueError("Person is unavailable")
            if person_info and user_id and person_info["user_id"] not in (None, user_id):
                raise ValueError("Person is already linked to another Home Assistant user")
        if user_id is not None:
            if not isinstance(user_id, str):
                raise ValueError("Invalid Home Assistant user")
            user = await self.hass.auth.async_get_user(user_id)
            if not user or not user.is_active or user.system_generated:
                raise ValueError("Invalid Home Assistant user")
        mode = data.get("mode", "auto")
        selections = data.get("recipients", [])
        if not isinstance(selections, list) or len(selections) > 30:
            raise ValueError("Invalid notification recipients")
        recipients = _recipients(self.hass)
        suggested = set(_suggested(self.hass, person, recipients)) if mode == "auto" else set()
        valid = []
        unchanged_user = person == previous.get("person") and user_id == previous.get("user_id")
        for choice in selections:
            identity = self._recipient_key(choice)
            confirmed = choice.get("confirmed", False)
            if type(confirmed) is not bool:
                raise ValueError("Invalid notification confirmation")
            target = recipients.get(identity)
            current = next(
                (row for row in previous.get("recipients", [])
                 if (row["kind"], row["id"]) == identity and row["confirmed"]),
                None,
            )
            binding = None
            if confirmed:
                if target is None or not target.available or not target.binding:
                    raise ValueError("Notification recipient is unavailable")
                owner = user_id or (person_info or {}).get("user_id")
                if target.owner and owner and owner != target.owner:
                    raise ValueError("Notification device belongs to another Home Assistant user")
                selected_binding = choice.get("binding")
                replacement = current is not None and current["binding"] != target.binding
                if (replacement or selected_binding is not None) and selected_binding != target.binding:
                    raise ValueError("Notification device has changed")
                existing_choice = current is not None and unchanged_user and not replacement
                if suggested and target.id not in suggested and not existing_choice:
                    raise ValueError("Choose a suggested device or switch to manual selection")
                binding = target.binding
            valid.append({
                "kind": identity[0], "id": identity[1], "confirmed": confirmed,
                **({"binding": binding} if confirmed else {}),
            })
        return {**data, "person": person, "user_id": user_id, "mode": mode, "recipients": valid}

    @staticmethod
    def _recipient_key(choice):
        if (
            not isinstance(choice, dict)
            or choice.get("kind") not in ("action", "entity")
            or not sessions._entity_id(choice.get("id"), "notify")
        ):
            raise ValueError("Invalid notification recipient")
        return choice["kind"], choice["id"]

    async def test(self, data):
        selections = data.get("recipients")
        if not isinstance(selections, list) or not 1 <= len(selections) <= 30:
            raise ValueError("Select at least one notification recipient")
        path = local_dashboard_path(
            data.get("dashboard_path", self.runtime.state["settings"]["dashboard_path"])
        )
        choice = data.get("language")
        if choice is not None and choice not in ("is", "en", "ha"):
            raise ValueError("Invalid language")
        copy = _copy(self._language(choice))
        keys = list(dict.fromkeys(self._recipient_key(row) for row in selections))
        results = []
        for kind, target_id in keys:
            target = _recipients(self.hass).get((kind, target_id))
            result = {"kind": kind, "id": target_id, "ok": False}
            if target is None or not target.available:
                result["error"] = "unavailable"
            else:
                try:
                    await _send(
                        self.hass, target,
                        _payload(target, copy["test_title"], copy["test"], path, copy),
                    )
                except (HomeAssistantError, TimeoutError, OSError, ValueError):
                    result["error"] = "delivery_failed"
                else:
                    result["ok"] = True
            results.append(result)
        return {"results": results}

    async def tick(self, observed=None):
        """Advance timers durably and dispatch reminders from the current list."""
        async with self._lock:
            if not self._started:
                return
            if not self.runtime.state["members"] and not self.runtime.state["sessions"]:
                return
            if (
                not self.runtime.state["sessions"] and not self.runtime.state["visits"]
                and not self.runtime.state["settings"]["notifications_enabled"]
            ):
                self.runtime.refresh_presence()
                return
            try:
                reminders = await self.runtime.transact(
                    lambda state: self._advance(state, observed, self._reset)
                )
                self._reset = False
                self.runtime.refresh_presence()
                for member_id, started_at, previous_cooldown, targets in reminders:
                    if self._started:
                        self._queue(
                            self._deliver(member_id, started_at, previous_cooldown, targets),
                            "Heimilisinnkaup shopping reminder",
                        )
            except HomeAssistantError:
                if self._started:
                    _LOGGER.warning("Could not update shopping visit state")

    def _advance(self, state, observed, reset):
        local_now = self.runtime.now()
        now = local_now.astimezone(UTC)
        settings = state["settings"]
        zones = self._zones(observed)
        locations = {
            member_id: self._location(state, member, zones, observed)
            for member_id, member in state["members"].items()
        }
        sessions.update_sessions(
            state, {
                member["user_id"]: locations[member_id]
                for member_id, member in state["members"].items() if member["user_id"]
            }, now, reset=reset,
        )
        current_targets = None
        reminders = []
        for member_id, member in state["members"].items():
            visit = state["visits"].get(member_id)
            eligible = (
                settings["notifications_enabled"] and member["mode"] != "off"
                and any(row["confirmed"] for row in member["recipients"])
            )
            if visit is None:
                if not eligible or locations[member_id].unique_store is None:
                    continue
                visit = state["visits"][member_id] = sessions.new_visit()
            previous_store = state["stores"].get(visit["store"])
            visit_zone = zones.get(previous_store.get("zone")) if previous_store else None
            current_store = locations[member_id].unique_store
            if visit["store"] and (
                previous_store is None
                or (visit_zone is None and current_store and current_store != visit["store"])
            ):
                last_sent = visit["last_sent"]
                visit.clear()
                visit.update(sessions.new_visit(), last_sent=last_sent)
            sessions.update_visit(visit, locations[member_id], now, reset=reset)
            if not eligible or not sessions.due(
                visit, now, settings["dwell_seconds"], settings["cooldown_minutes"],
            ):
                continue
            store_id = visit["store"]
            store = state["stores"].get(store_id)
            if not store or not store_open(store, local_now) or not _pending(state, store_id):
                continue
            if self._location(state, member, self._zones()).unique_store != store_id:
                continue
            if current_targets is None:
                current_targets = _recipients(self.hass)
            targets = self._member_targets(member, current_targets)
            if not targets:
                continue

            # Persist suppression before crossing the I/O boundary. This also
            # prevents repeated alerts if HA crashes with an uncertain delivery.
            started_at = now.isoformat()
            previous_cooldown = visit["last_sent"]
            visit.update(sent_at=started_at, last_sent=started_at)
            deliveries = []
            for target in targets:
                token = None
                if target.actions and member["user_id"] and target.owner == member["user_id"]:
                    token = _ACTION_PREFIX + token_urlsafe(24)
                    visit["actions"][token] = {
                        "user_id": target.owner, "store": store_id, "binding": target.binding,
                        "recipient_id": target.id,
                        "expires_at": (
                            now + timedelta(minutes=settings["maximum_session_minutes"])
                        ).isoformat(),
                    }
                deliveries.append((target.key, target.binding, token))
            reminders.append((member_id, started_at, previous_cooldown, deliveries))
        return reminders

    async def _deliver(self, member_id, started_at, previous_cooldown, deliveries):
        attempted = False
        try:
            for key, binding, token in deliveries:
                delivery = await self._prepare_delivery(member_id, started_at, key, binding, token)
                if delivery is None:
                    continue
                attempted = True
                try:
                    await _send(self.hass, *delivery)
                except (HomeAssistantError, TimeoutError, OSError, ValueError):
                    _LOGGER.warning("A shopping reminder could not be delivered")
        finally:
            if not attempted and self._started:
                try:
                    await self.runtime.transact(
                        lambda state: self._release_reservation(
                            state, member_id, started_at, previous_cooldown, deliveries,
                        )
                    )
                except HomeAssistantError:
                    if self._started:
                        _LOGGER.warning("Could not update shopping visit state")

    @staticmethod
    def _release_reservation(state, member_id, started_at, previous_cooldown, deliveries):
        visit = state["visits"].get(member_id)
        if not visit or visit["last_sent"] != started_at:
            return
        visit["last_sent"] = previous_cooldown
        if visit["sent_at"] == started_at:
            visit["sent_at"] = None
        for _, _, token in deliveries:
            if token:
                visit["actions"].pop(token, None)

    async def _prepare_delivery(self, member_id, started_at, key, binding, token):
        if not self._started:
            return None
        member = self.runtime.state["members"].get(member_id)
        if member is None:
            return None
        if member["user_id"]:
            user = await self.hass.auth.async_get_user(member["user_id"])
            if not user or not self.runtime.allowed(user):
                return None
        # Reload after authorization and immediately before the external call.
        state = self.runtime.state
        if not self._started or state["members"].get(member_id) != member:
            return None
        visit = state["visits"].get(member_id)
        settings = state["settings"]
        if (
            not visit or visit["sent_at"] != started_at
            or not settings["notifications_enabled"] or member["mode"] == "off"
        ):
            return None
        store_id = visit["store"]
        store = state["stores"].get(store_id)
        if (
            not store or not store_open(store, self.runtime.now())
            or self._location(state, member, self._zones()).unique_store != store_id
        ):
            return None
        products = _pending(state, store_id)
        if not products:
            return None
        target = next(
            (
                row for row in self._member_targets(member, _recipients(self.hass))
                if row.key == tuple(key) and row.binding == binding
            ),
            None,
        )
        if target is None:
            return None
        copy = _copy(self._language())
        title, message = _message(copy, store, products)
        body = _payload(
            target, title, message, settings["dashboard_path"], copy,
            token if token in visit["actions"] else None,
        )
        return target, body

    async def _handle_action(self, token, actor):
        user = await self.hass.auth.async_get_user(actor)
        if not self._started or not self.runtime.allowed(user):
            return

        def apply(state):
            now = self.runtime.now().astimezone(UTC)
            if not self.runtime.allowed(user, state=state) or not state["settings"]["notifications_enabled"]:
                return
            for member_id, visit in state["visits"].items():
                grant = visit["actions"].get(token)
                if not grant or grant["user_id"] != actor or now >= sessions._time(grant["expires_at"]):
                    continue
                member = state["members"][member_id]
                if member["user_id"] != actor or member["mode"] == "off":
                    return
                target = _recipients(self.hass).get(("action", grant["recipient_id"]))
                if (
                    not target or target.owner != actor or not target.actions
                    or target.binding != grant["binding"]
                    or target not in _selected(member, {target.key: target})
                ):
                    return
                store = state["stores"].get(grant["store"])
                if not store or not store.get("enabled") or store.get("archived"):
                    return
                visit["actions"].clear()
                if actor not in state["sessions"]:
                    sessions.mutate(state, "session_start", {"store": grant["store"]}, actor, now)
                return

        try:
            await self.runtime.transact(apply)
        except HomeAssistantError:
            if self._started:
                _LOGGER.warning("Could not update the shopping session")

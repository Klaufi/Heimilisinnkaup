"""Shared transaction boundary and authenticated household operations."""

import asyncio
from collections.abc import Callable
from copy import deepcopy
import logging

from homeassistant.auth import EVENT_USER_ADDED, EVENT_USER_REMOVED, EVENT_USER_UPDATED
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import domain, sessions, stores
from .const import (
    DAILY_ACTIONS,
    MEMBER_ACTIONS,
    PRODUCT_ADMIN_ACTIONS,
    STORE_ACTIONS,
    TRANSFER_ACTIONS,
)
from .notify import NotificationEngine
from .settings import merge_settings
from .storage import HouseholdStore, empty_state, validate_state
from .transfer import Transfer
from .zones import ZoneAdapter

_LOGGER = logging.getLogger(__name__)
_PRIVATE_PRODUCT_KEYS = {"undo"}


class Runtime:
    """Own the transaction lock and entry-lifetime integrations."""

    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.store = HouseholdStore(hass)
        self.state = empty_state()
        self.zones = ZoneAdapter(hass)
        self.notifications = NotificationEngine(self)
        self.transfer = Transfer(self)
        self._lock = asyncio.Lock()
        self._listeners: set[Callable] = set()
        self._unsubs = []
        self._names = {}
        self._users = set()
        self._presence = {}
        self._active = False

    def now(self):
        return dt_util.now(dt_util.get_time_zone(self.hass.config.time_zone))

    async def async_load(self):
        await self.zones.async_load()
        loaded = await self.store.async_load()
        if loaded is None:
            loaded = empty_state()
            choice = self.entry.data.get("language", "ha")
            loaded["settings"]["language"] = choice
            if self.entry.data.get("starter_catalog", False):
                locale = choice if choice != "ha" else self.hass.config.language
                domain.mutate(
                    loaded, "seed", {"language": "is" if locale.split("-")[0] == "is" else "en"},
                    None, self.now(),
                )
            validate_state(loaded)
            await self.store.async_save(loaded)
        else:
            validate_state(loaded)
        self.state = loaded
        await self._refresh_users()
        self._active = True
        self._presence = self._suggested_stores()

    @callback
    def start(self):
        self._unsubs.extend(
            self.hass.bus.async_listen(event, self._refresh_users)
            for event in (EVENT_USER_ADDED, EVENT_USER_REMOVED, EVENT_USER_UPDATED)
        )
        self._unsubs.append(
            async_track_time_change(self.hass, self._day_changed, hour=0, minute=0, second=0)
        )
        self.notifications.start()

    async def stop(self):
        self._active = False
        for unsubscribe in self._unsubs:
            unsubscribe()
        self._unsubs.clear()
        await self.notifications.stop()
        async with self._lock:
            self._publish()
            self._listeners.clear()

    async def _refresh_users(self, _event=None):
        users = [
            user for user in await self.hass.auth.async_get_users()
            if user.is_active and not user.system_generated
        ]
        self._users = {user.id for user in users}
        self._names = {user.id: user.name for user in users if user.name}
        self._publish()

    @callback
    def _day_changed(self, _now):
        self._publish()

    def _suggested_stores(self):
        return {
            actor: store
            for member in self.state["members"].values()
            if (actor := member.get("user_id"))
            if (store := self.notifications.suggest_store(actor))
        }

    @callback
    def refresh_presence(self):
        """Share the current store with its own user without persisting location."""
        presence = self._suggested_stores()
        if presence != self._presence:
            self._presence = presence
            self._publish()

    @callback
    def listen(self, handler):
        self._listeners.add(handler)

        @callback
        def unsubscribe():
            self._listeners.discard(handler)

        return unsubscribe

    @callback
    def _publish(self):
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:
                _LOGGER.exception("Household update subscriber failed")

    async def transact(self, callback, *, expected_revision=None):
        """Protect an in-flight commit from request cancellation."""
        return await asyncio.shield(
            self._transact(callback, expected_revision=expected_revision)
        )

    async def _transact(self, callback, *, expected_revision):
        async with self._lock:
            if not self._active:
                raise HomeAssistantError("Household integration is unavailable")
            if expected_revision is not None and self.state["revision"] != expected_revision:
                raise domain.Conflict("The household data has changed")
            candidate = deepcopy(self.state)
            result = callback(candidate)
            if candidate != self.state:
                candidate["revision"] = self.state["revision"] + 1
                validate_state(candidate)
                await self.store.async_save(candidate)
                self.state = candidate
                self._presence = self._suggested_stores()
                self._publish()
            return deepcopy(result)

    def allowed(self, user, *, admin=False, state=None):
        """Check the authenticated HA user against the current household."""
        if (
            not self._active or not user or user.id not in self._users
            or not user.is_active or user.system_generated
        ):
            return False
        if user.is_admin:
            return True
        return not admin and any(
            member.get("user_id") == user.id
            for member in (state if state is not None else self.state)["members"].values()
        )

    def snapshot(self, user):
        if not self.allowed(user):
            raise Unauthorized
        state = self.state
        products = {}
        actor_ids = {user.id}
        now = self.now()
        for key, product in state["products"].items():
            visible = {
                field: value
                for field, value in product.items()
                if field not in _PRIVATE_PRODUCT_KEYS
            }
            undo = product["undo"]
            visible["undo"] = (
                {field: undo[field] for field in ("purchase_id", "at", "revision")}
                if undo else None
            )
            products[key] = visible
            if product["request"]:
                actor_ids.add(product["request"]["actor"])
            for purchase in product["history"]:
                actor_ids.add(purchase["actor"])
                if purchase.get("request"):
                    actor_ids.add(purchase["request"]["actor"])
        actor_ids.update(state["sessions"])
        actor_ids.update(member.get("user_id") for member in state["members"].values())
        store_fields = ("id", "name", "enabled", "archived")
        return deepcopy({
            "revision": state["revision"],
            "products": products,
            "categories": state["categories"],
            "stores": state["stores"] if user.is_admin else {
                key: {field: row.get(field) for field in store_fields}
                for key, row in state["stores"].items()
            },
            "batches": state["batches"],
            "sessions": {
                key: {field: row.get(field) for field in ("actor", "at", "store")}
                for key, row in state["sessions"].items()
            },
            "settings": state["settings"] if user.is_admin else {
                key: state["settings"][key] for key in (
                    "language", "theme", "colors", "show_history", "show_categories",
                    "show_shopping_status", "allow_custom_items", "undo_hours", "hints_enabled",
                )
            },
            "members": state["members"] if user.is_admin else {},
            "hints": domain.hints(state, now),
            "users": {key: name for key, name in self._names.items() if key in actor_ids},
            "user_id": user.id,
            "is_admin": user.is_admin,
            "time_zone": self.hass.config.time_zone,
            "suggested_store": self._presence.get(user.id),
        })

    def _save_settings(self, state, changes):
        current = state["settings"]
        state["settings"] = merge_settings(current, changes)
        if state["settings"]["history_limit"] < current["history_limit"]:
            domain.prune_history(state)
        if changes.get("notifications_enabled") and not current["notifications_enabled"]:
            available_zones = {
                row["entity_id"] for row in self.zones.zones() if row["available"]
            }
            if not any(
                row["enabled"] and row["zone"] in available_zones and not row["archived"]
                for row in state["stores"].values()
            ) or not self.notifications.has_ready_member(state):
                raise ValueError("Configure a store and confirmed recipient first")
        return state["settings"]

    async def async_mutate(self, user, action, data, revision=None):
        admin = action not in DAILY_ACTIONS
        if not self.allowed(user, admin=admin):
            raise Unauthorized
        if action in TRANSFER_ACTIONS:
            return await self.transfer.apply(
                action, data, authorize=lambda state: self.allowed(user, admin=True, state=state),
            )
        if action == "member_save":
            data = await self.notifications.prepare_member(data)
        if action == "session_start" and "store" not in data:
            data = {**data, "store": self.notifications.suggest_store(user.id)}

        def apply(state):
            if not self.allowed(user, admin=admin, state=state):
                raise Unauthorized
            if action == "settings_save":
                return self._save_settings(state, data)
            if action == "zone_confirm":
                return self.zones.confirm(state, data)
            if action == "store_save":
                return self.zones.save(state, data)
            if action in STORE_ACTIONS:
                return stores.mutate(state, action, data)
            if action in MEMBER_ACTIONS or action in ("session_start", "session_stop"):
                return sessions.mutate(state, action, data, user.id, self.now())
            if action in DAILY_ACTIONS or action in PRODUCT_ADMIN_ACTIONS:
                if action == "temporary" and not state["settings"]["allow_custom_items"]:
                    raise ValueError("Temporary items are disabled")
                return domain.mutate(state, action, data, user.id, self.now())
            raise ValueError("Unknown action")

        result = await self.transact(apply, expected_revision=revision)
        if action == "zone_confirm":
            self.zones.acknowledge(data)
        return result

    async def async_query(self, user, action, data):
        if not self.allowed(user, admin=True):
            raise Unauthorized
        if action == "catalog":
            return self.zones.catalog(data.get("region"))
        if action == "zones":
            return self.zones.zones()
        if action == "zone_preview":
            return self.zones.preview(self.state, data)
        if action == "zone_prepare":
            return self.zones.prepare(self.state, data)
        if action == "notify_discover":
            return await self.notifications.discover(data.get("person"))
        if action == "notify_test":
            return await self.notifications.test(data)
        if action in ("transfer_export", "transfer_preview", "legacy_preview"):
            return await self.transfer.query(action, data)
        raise ValueError("Unknown query")

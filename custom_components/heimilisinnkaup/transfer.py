"""Local, previewed import/export and optional migration from an existing to-do list."""

from copy import deepcopy
from datetime import UTC, date, datetime, time
from hashlib import sha256
import json
import re
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import yaml

from .domain import Conflict, new_product, prune_history
from .sessions import new_visit

FORMAT = "heimilisinnkaup"
FORMAT_VERSION = 1
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
DEFAULT_LEGACY_ENTITY = "todo.heimilisvorur"
ENTITY_PATTERN = re.compile(r"todo\.[a-z0-9_]+")
SCOPES = {
    "catalog": ("categories", "products"),
    "settings": ("settings", "stores", "members"),
    "history": ("history", "temporary_products"),
    "backup": (
        "categories", "products", "settings", "stores", "members", "batches",
        "legacy_migrations",
    ),
}
PRODUCT_DEFINITION = (
    "id", "name", "category", "icon", "default_quantity", "unit",
    "preferred_stores", "archived",
)
CATEGORY_DEFINITION = ("id", "name", "icon", "archived")
LEGACY_DATE = re.compile(
    r"(?:síðast\s+keypt|síðasti\s+kaupdagur|last[ _]+purchased|last[ _]+purchase(?:[ _]+date)?)"
    r"\s*[:=]\s*(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})(?!\d|T)",
    re.IGNORECASE,
)
BARE_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}")


class BackupLoader(yaml.SafeLoader):
    """Read plain YAML data without duplicate keys, aliases or implicit datetime objects."""

    yaml_implicit_resolvers = {
        key: [resolver for resolver in values if resolver[0] != "tag:yaml.org,2002:timestamp"]
        for key, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def __init__(self, stream):
        super().__init__(stream)
        self.depth = 0

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or self.depth >= 32:
            raise ValueError("YAML aliases and excessive nesting are unsupported")
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise ValueError("YAML mapping keys must be unique text")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


class BackupDumper(yaml.SafeDumper):
    """Write self-contained YAML that can always be imported."""

    def ignore_aliases(self, data):
        return True


def _digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _fields(row, names):
    return {name: deepcopy(row.get(name) if name == "unit" else row[name]) for name in names}


def dump(state, scope):
    """Export one explicitly named scope as a portable YAML document."""
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("Invalid export scope")
    if scope == "catalog":
        fields = {
            "categories": {
                key: _fields(row, CATEGORY_DEFINITION)
                for key, row in state["categories"].items()
            },
            "products": {
                key: _fields(row, PRODUCT_DEFINITION)
                for key, row in state["products"].items() if not row["temporary"]
            },
        }
    elif scope == "history":
        fields = {
            "history": {
                key: deepcopy(row["history"]) for key, row in state["products"].items()
            },
            "temporary_products": {
                key: _fields(row, PRODUCT_DEFINITION)
                for key, row in state["products"].items() if row["temporary"] and row["history"]
            },
        }
    else:
        fields = _fields(state, SCOPES[scope])
    return yaml.dump(
        {"format": FORMAT, "version": FORMAT_VERSION, "scope": scope, "data": fields},
        Dumper=BackupDumper,
        allow_unicode=True,
        sort_keys=False,
    )


def load(text):
    """Decode the versioned format before applying section validators."""
    if not isinstance(text, str) or len(text) > MAX_DOCUMENT_BYTES:
        raise ValueError("Invalid or oversized YAML document")
    try:
        if len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise ValueError("Invalid or oversized YAML document")
        document = yaml.load(text, Loader=BackupLoader)
        json.dumps(document, allow_nan=False)
    except (yaml.YAMLError, UnicodeError, TypeError, RecursionError) as err:
        raise ValueError("Invalid YAML document") from err
    if not isinstance(document, dict) or set(document) != {"format", "version", "scope", "data"}:
        raise ValueError("Invalid backup envelope")
    scope = document["scope"]
    data = document["data"]
    if document["format"] != FORMAT or type(document["version"]) is not int:
        raise ValueError("Invalid backup format")
    if document["version"] != FORMAT_VERSION:
        raise ValueError("Unsupported backup version")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("Invalid import scope")
    if not isinstance(data, dict) or set(data) != set(SCOPES[scope]):
        raise ValueError("Invalid backup sections")
    if any(not isinstance(section, dict) for section in data.values()):
        raise ValueError("Invalid backup section contents")
    # Older version-1 exports predate the opt-in catalog.
    if "settings" in data:
        data["settings"].setdefault("store_catalog_enabled", False)
    return scope, data


def _update_row(state, section, key, row):
    if not isinstance(row, dict) or row.get("id") != key:
        raise ValueError("Backup item ID must match its mapping key")
    current = state[section].get(key)
    revision = row.get("revision", 0)
    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid backup item revision")
    if current and (row | {"revision": current["revision"]}) == current:
        return
    row["revision"] = max(revision, current["revision"] if current else -1) + 1
    if section == "products" and isinstance(row.get("undo"), dict):
        row["undo"]["revision"] = row["revision"]
    state[section][key] = row


def _product_definition(row):
    if not isinstance(row, dict) or set(row) != set(PRODUCT_DEFINITION):
        raise ValueError("Incomplete product definition")
    return row


def _import_catalog(state, data):
    for key, category in data["categories"].items():
        if not isinstance(category, dict) or set(category) != set(CATEGORY_DEFINITION):
            raise ValueError("Incomplete category definition")
        _update_row(state, "categories", key, category)
    for key, product in data["products"].items():
        _product_definition(product)
        current = state["products"].get(key)
        if current and current["temporary"]:
            raise ValueError("Catalog product would replace a temporary product")
        if current is None:
            current = {"revision": 0, "request": None, "history": [], "undo": None, "temporary": False}
        if current["request"] and product["archived"]:
            raise ValueError("An active product cannot be archived by import")
        _update_row(state, "products", key, current | product)


def _require_store_bindings(previous, row):
    if not previous or not row.get("zone") or previous["zone"] != row["zone"]:
        row["zone_owned"] = False
    else:
        row["zone_owned"] = previous["zone_owned"]


def _require_confirmed_bindings(previous, row):
    recipients = row.get("recipients")
    if not isinstance(recipients, list) or any(not isinstance(target, dict) for target in recipients):
        raise ValueError("Invalid backup notification recipients")
    existing_targets = {}
    if previous and all(previous.get(field) == row.get(field) for field in ("person", "user_id", "mode")):
        existing_targets = {
            (target["kind"], target["id"], target.get("binding")): target["confirmed"]
            for target in previous["recipients"]
        }
    for target in recipients:
        kind, target_id, binding = (target.get(field) for field in ("kind", "id", "binding"))
        if not isinstance(kind, str) or not isinstance(target_id, str):
            raise ValueError("Invalid backup notification target")
        if binding is not None and not isinstance(binding, str):
            raise ValueError("Invalid backup notification binding")
        if not (
            binding and target.get("confirmed") is True
            and existing_targets.get((kind, target_id, binding))
        ):
            target["confirmed"] = False
            target.pop("binding", None)


def _reconcile_presence(state, previous_stores, previous_members):
    stores = state["stores"]
    members = state["members"]
    retained_actors = {
        actor for row in members.values() if isinstance(actor := row.get("user_id"), str)
    }
    removed_actors = {row.get("user_id") for row in previous_members.values()} - retained_actors
    state["sessions"] = {
        key: row for key, row in state["sessions"].items()
        if key not in removed_actors and (not row.get("store") or row["store"] in stores)
    }
    for key, visit in list(state["visits"].items()):
        current_member = members.get(key)
        previous_member = previous_members[key]
        if current_member is None:
            del state["visits"][key]
            continue
        store_stable = all(
            store_id in stores and all(
                previous_stores.get(store_id, {}).get(field) == stores[store_id].get(field)
                for field in ("zone", "enabled", "archived")
            )
            for store_id in (visit.get("store"), visit.get("candidate")) if store_id
        )
        if not store_stable or any(
            previous_member.get(field) != current_member.get(field)
            for field in ("person", "user_id")
        ):
            state["visits"][key] = new_visit() | {"last_sent": visit.get("last_sent")}
        elif any(
            previous_member.get(field) != current_member.get(field)
            for field in ("mode", "recipients")
        ):
            visit["actions"] = {}


def _import_settings(state, data, *, replace):
    previous_stores = state["stores"].copy()
    previous_members = state["members"].copy()
    if replace:
        state["settings"] = data["settings"]
    else:
        state["settings"].update(data["settings"])
    for section, previous, check in (
        ("stores", previous_stores, _require_store_bindings),
        ("members", previous_members, _require_confirmed_bindings),
    ):
        if replace:
            state[section] = {key: previous[key] for key in data[section] if key in previous}
        for key, row in data[section].items():
            if not isinstance(row, dict):
                raise ValueError("Invalid backup settings row")
            check(previous.get(key), row)
            _update_row(state, section, key, row)
    _reconcile_presence(state, previous_stores, previous_members)
    if state["settings"].get("notifications_enabled") is True and not (
        any(store.get("enabled") is True and store.get("zone") and not store.get("archived")
            for store in state["stores"].values())
        and any(member.get("mode") != "off" and member.get("person")
                and any(target.get("confirmed") is True for target in member["recipients"])
                for member in state["members"].values())
    ):
        state["settings"]["notifications_enabled"] = False


def _import_history(state, data):
    for key, definition in data["temporary_products"].items():
        _product_definition(definition)
        current = state["products"].get(key)
        if current is not None and not current["temporary"]:
            raise ValueError("History import would replace a catalog product")
        if current is None:
            _update_row(state, "products", key, definition | {
                "request": None, "history": [], "undo": None, "temporary": True, "archived": True,
            })
    changed = set()
    purchase_count = 0
    for key, records in data["history"].items():
        if not isinstance(records, list):
            raise ValueError("Invalid backup purchase history")
        if key not in state["products"]:
            if records:
                raise ValueError("Import the matching product catalog before restoring its history")
            continue
        purchase_count += len(records)
        current = state["products"][key]
        if records != current["history"]:
            _update_row(state, "products", key, current | {"history": records, "undo": None})
            changed.add(key)
    state["batches"] = {
        key: row for key, row in state["batches"].items()
        if all(item["id"] not in changed for item in row["items"])
    }
    return purchase_count


def apply_document(state, scope, data):
    """Change an isolated candidate and summarize what was read."""
    data = deepcopy(data)
    counts = {key: len(value) for key, value in data.items()}
    if scope == "catalog":
        _import_catalog(state, data)
    elif scope == "settings":
        _import_settings(state, data, replace=False)
    elif scope == "history":
        del counts["history"]
        counts["purchases"] = _import_history(state, data)
    elif scope == "backup":
        for section in ("categories", "products"):
            state[section] = {
                key: row for key, row in state[section].items() if key in data[section]
            }
            for key, row in data[section].items():
                _update_row(state, section, key, row)
        _import_settings(state, data, replace=True)
        state["batches"] = data["batches"]
        state["legacy_migrations"] = data["legacy_migrations"]
    else:
        raise ValueError("Invalid import scope")
    return counts


def _plain_date(value):
    try:
        if "." in value:
            return datetime.strptime(value, "%d.%m.%Y").date().isoformat()
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _legacy_description(value):
    if not value:
        return None, ""
    if BARE_DATE.fullmatch(value.strip()):
        parsed = _plain_date(value.strip())
        return parsed, "" if parsed else value
    matches = list(LEGACY_DATE.finditer(value))
    dates = {_plain_date(match[1]) for match in matches}
    if len(dates) == 1 and None not in dates:
        return dates.pop(), LEGACY_DATE.sub("", value).strip(" \t\r\n|;")
    return None, value


def _stable_id(entity_id, *parts):
    value = json.dumps([entity_id, *parts], ensure_ascii=False)
    return str(uuid5(NAMESPACE_URL, f"{FORMAT}/legacy/{value}"))


def _normalize_legacy_items(entity_id, items):
    if not isinstance(items, list):
        raise ValueError("Invalid legacy to-do list response")
    normalized = {}
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("Invalid legacy to-do item")
        name, status, uid, description = (row.get(key) for key in ("summary", "status", "uid", "description"))
        if (
            not isinstance(name, str) or not 1 <= len(name.strip()) <= 160
            or status not in ("needs_action", "completed")
            or (description is not None and not isinstance(description, str))
        ):
            raise ValueError("Invalid legacy item name, status or description")
        name = name.strip()
        if uid is None:
            uid = _stable_id(entity_id, "item", name.casefold())
        if not isinstance(uid, str) or not 1 <= len(uid) <= 300 or uid in normalized:
            raise ValueError("Duplicate or invalid legacy item ID")
        normalized[uid] = {"name": name, "status": status, "description": description or ""}
    return normalized


def _purchase_sort_date(record, time_zone):
    value = record["at"]
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.min, time_zone).astimezone(UTC)
    return datetime.fromisoformat(value).astimezone(UTC)


def _legacy_category(state, language):
    category_id = "legacy_import"
    if category_id not in state["categories"]:
        state["categories"][category_id] = {
            "id": category_id,
            "name": "Fluttar vörur" if language == "is" else "Imported products",
            "icon": "mdi:cart-outline",
            "revision": 0,
            "archived": False,
        }
    category = state["categories"][category_id]
    if category["archived"]:
        category["archived"] = False
        category["revision"] += 1
    return category_id


def import_legacy(state, entity_id, items, language, time_zone):
    """Preserve listed requests and explicitly stated historical purchase dates."""
    provenance = state["legacy_migrations"].setdefault(entity_id, {})
    summary = {"products": 0, "requests": 0, "purchases": 0, "already_imported": 0, "skipped": 0}
    previews = []
    warnings = set()
    for uid, row in items.items():
        name = row["name"]
        previous_id = provenance.get(uid)
        purchased_on, note = _legacy_description(row["description"])
        preview = {"name": name, "status": row["status"], "last_purchase": purchased_on}
        previews.append(preview)
        if len(note) > 1000 and row["status"] == "needs_action" and not previous_id:
            summary["skipped"] += 1
            preview["result"] = "note_too_long"
            warnings.add("note_too_long")
            continue
        matches = [
            product for product in state["products"].values()
            if not product["temporary"] and not product["archived"]
            and product["name"].casefold() == name.casefold()
        ]
        if previous_id:
            product = state["products"][previous_id]
            preview["result"] = "already_imported"
            summary["already_imported"] += 1
        elif len(matches) > 1:
            summary["skipped"] += 1
            preview["result"] = "ambiguous_product"
            warnings.add("ambiguous_product")
            continue
        else:
            if matches:
                product = matches[0]
            else:
                product = new_product(name, _legacy_category(state, language))
                product["id"] = _stable_id(entity_id, "product", uid)
                if product["id"] in state["products"]:
                    raise ValueError("Legacy product ID collides with an existing product")
                state["products"][product["id"]] = product
                summary["products"] += 1
            provenance[uid] = product["id"]
            preview["result"] = "imported"
            if row["status"] == "needs_action":
                if product["request"]:
                    preview["result"] = "existing_request_preserved"
                    warnings.add("existing_request_preserved")
                else:
                    product["request"] = {
                        "id": _stable_id(entity_id, "request", uid),
                        "actor": None, "at": None, "quantity": None, "note": note, "stores": [],
                    }
                    product["undo"] = None
                    product["revision"] += 1
                    summary["requests"] += 1
        if purchased_on and not any(
            _purchase_sort_date(record, time_zone).astimezone(time_zone).date().isoformat() == purchased_on
            for record in product["history"]
        ):
            record = {
                "id": _stable_id(entity_id, "purchase", uid, purchased_on),
                "product_id": product["id"], "at": purchased_on, "actor": None, "store": None,
                "quantity": None, "request": None,
            }
            # Preserve real history and do not consume a currently eligible undo.
            history = sorted([*product["history"], record], key=lambda row: _purchase_sort_date(row, time_zone))
            limit = state["settings"]["history_limit"]
            if record in history[-limit:]:
                product["history"] = history
                if product["undo"]:
                    product["undo"]["history"] = sorted(
                        [*product["undo"]["history"], record],
                        key=lambda row: _purchase_sort_date(row, time_zone),
                    )
                    product["undo"]["revision"] = product["revision"] + 1
                product["revision"] += 1
                summary["purchases"] += 1
        elif purchased_on is None and row["status"] == "completed":
            warnings.add("unknown_purchase_date")
    if not provenance:
        state["legacy_migrations"].pop(entity_id, None)
    state["batches"] = {
        key: batch for key, batch in state["batches"].items()
        if all(
            (undo := state["products"][item["id"]].get("undo"))
            and undo["purchase_id"] == item["purchase_id"]
            for item in batch["items"]
        )
    }
    prune_history(state)
    return summary, sorted(warnings), previews


def validate(state):
    """Validate migration provenance before publishing a new state."""
    sources = state["legacy_migrations"]
    if not isinstance(sources, dict):
        raise ValueError("Invalid legacy migration provenance")
    for entity_id, items in sources.items():
        if not isinstance(entity_id, str) or not ENTITY_PATTERN.fullmatch(entity_id) or not isinstance(items, dict):
            raise ValueError("Invalid legacy migration source")
        if any(
            not isinstance(uid, str) or not 1 <= len(uid) <= 300
            or not isinstance(product_id, str) or product_id not in state["products"]
            for uid, product_id in items.items()
        ):
            raise ValueError("Invalid legacy migration item ID")


def _validated(state):
    # Storage delegates validation of provenance to this module.
    from .storage import validate_state

    validate_state(state)


class Transfer:
    """Expose admin-only transfer operations through the integration API."""

    def __init__(self, runtime):
        self.runtime = runtime

    async def _legacy_input(self, data):
        entity_id = data.get("entity_id") or DEFAULT_LEGACY_ENTITY
        if not isinstance(entity_id, str) or not ENTITY_PATTERN.fullmatch(entity_id):
            raise ValueError("Select a valid to-do list")
        hass = self.runtime.hass
        if not hass.services.has_service("todo", "get_items"):
            raise ValueError("The Home Assistant to-do list action is unavailable")
        response = await hass.services.async_call(
            "todo", "get_items", {"entity_id": entity_id, "status": ["needs_action", "completed"]},
            blocking=True, return_response=True,
        )
        if not isinstance(response, dict) or not isinstance(response.get(entity_id), dict):
            raise ValueError("The selected to-do list is unavailable")
        items = _normalize_legacy_items(entity_id, response[entity_id].get("items"))
        token = _digest(json.dumps([entity_id, items], ensure_ascii=False, sort_keys=True))
        return entity_id, items, token

    def _legacy_work(self, entity_id, items):
        hass = self.runtime.hass
        time_zone = ZoneInfo(hass.config.time_zone)

        def operation(candidate):
            language = candidate["settings"].get("language", "ha")
            if language == "ha":
                language = hass.config.language
            summary, warnings, previews = import_legacy(candidate, entity_id, items, language, time_zone)
            return {"summary": summary, "warnings": warnings, "items": previews, "entity_id": entity_id}

        return operation

    def _document_work(self, scope, data):
        def operation(candidate):
            summary = apply_document(candidate, scope, data)
            _validated(candidate)
            if scope in ("settings", "history", "backup"):
                prune_history(candidate)
            warnings = {
                "catalog": [],
                "settings": ["confirm_imported_recipients"],
                "history": ["replaces_selected_history"],
                "backup": ["replaces_backup_data", "confirm_imported_recipients"],
            }
            return {"scope": scope, "summary": summary, "warnings": warnings[scope]}

        return operation

    async def _export(self, state, scope):
        return await self.runtime.hass.async_add_executor_job(dump, state, scope)

    async def _plan(self, action, data):
        if action.startswith("legacy_"):
            entity_id, items, digest = await self._legacy_input(data)
            return self._legacy_work(entity_id, items), digest
        source = data.get("text")
        scope, document = await self.runtime.hass.async_add_executor_job(load, source)
        return self._document_work(scope, document), _digest(source)

    async def query(self, action, data):
        if action == "transfer_export":
            state = self.runtime.state
            scope = data.get("scope", "backup")
            return {"text": await self._export(state, scope), "scope": scope, "revision": state["revision"]}
        if action not in ("transfer_preview", "legacy_preview"):
            raise ValueError("Invalid transfer query")
        operation, digest = await self._plan(action, data)
        state = self.runtime.state
        candidate = deepcopy(state)
        result = operation(candidate)
        _validated(candidate)
        if action == "legacy_preview":
            result["backup"] = await self._export(state, "backup")
        return result | {"revision": state["revision"], "digest": digest}

    async def apply(self, action, data, *, authorize=None):
        if action not in ("transfer_apply", "legacy_apply"):
            raise ValueError("Invalid transfer action")
        revision = data.get("revision")
        if data.get("confirmed") is not True or type(revision) is not int or revision < 0:
            raise ValueError("Preview and confirm the transfer before applying it")
        if revision != self.runtime.state["revision"]:
            raise Conflict("Transfer preview is out of date")
        operation, digest = await self._plan(action, data)
        if data.get("digest") != digest:
            raise Conflict("Transfer data changed after preview")
        state = self.runtime.state
        if revision != state["revision"]:
            raise Conflict("Transfer preview is out of date")
        backup = await self._export(state, "backup")

        def apply_authorized(candidate):
            if authorize is not None and not authorize(candidate):
                from homeassistant.exceptions import Unauthorized

                raise Unauthorized
            return operation(candidate)

        result = await self.runtime.transact(apply_authorized, expected_revision=revision)
        return result | {"backup": backup}

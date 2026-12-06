"""Shopping-list rules independent of Home Assistant and persistence."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import re
from math import ceil
from statistics import mean
from uuid import uuid4


class Conflict(ValueError):
    """The requested change no longer matches the current list."""


ACTIONS = frozenset({
    "category_save", "category_archive", "product_save", "product_archive",
    "request", "edit_request", "cancel", "purchase", "purchase_all", "undo",
    "undo_batch", "temporary", "seed",
})

_ICON = re.compile(r"mdi:[a-z0-9-]+")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NAME_LIMIT = 160
_NOTE_LIMIT = 1000

# The optional starter list contains generic products only.
_STARTER = (
    ("Baðherbergi", "Bathroom", "mdi:shower", (
        ("Klósettpappír", "Toilet paper", "mdi:paper-roll"),
        ("Handsápa", "Hand soap", "mdi:soap"),
        ("Klósetthreinsir", "Toilet cleaner", "mdi:toilet"),
        ("Tannkrem", "Toothpaste", "mdi:toothbrush-paste"),
        ("Sjampó", "Shampoo", "mdi:bottle-tonic-outline"),
        ("Sturtusápa", "Body wash", "mdi:bottle-tonic-outline"),
    )),
    ("Eldhús", "Kitchen", "mdi:countertop-outline", (
        ("Eldhúspappír", "Paper towels", "mdi:paper-roll-outline"),
        ("Uppþvottavélatöflur", "Dishwasher tablets", "mdi:dishwasher"),
        ("Uppþvottalögur", "Dishwashing liquid", "mdi:bottle-tonic-outline"),
        ("Ruslapokar", "Trash bags", "mdi:delete-outline"),
        ("Álpappír", "Aluminum foil", "mdi:rollupjs"),
        ("Bökunarpappír", "Baking paper", "mdi:paper-roll-outline"),
    )),
    ("Þvottahús", "Laundry", "mdi:washing-machine", (
        ("Þvottaefni", "Laundry detergent", "mdi:water-outline"),
        ("Blettaeyðir", "Stain remover", "mdi:spray-bottle"),
    )),
    ("Hreinlætisvörur", "Cleaning supplies", "mdi:spray-bottle", (
        ("Alhliða hreinsir", "All-purpose cleaner", "mdi:spray-bottle"),
        ("Glerhreinsir", "Glass cleaner", "mdi:spray-bottle"),
    )),
)


def _text(value, label, maximum, *, blank=False):
    if (
        not isinstance(value, str)
        or len(value) > maximum
        or (not blank and not value.strip())
        or any(ord(char) < 32 and (not blank or char not in "\n\t\r") for char in value)
    ):
        raise ValueError(f"Invalid {label}")
    return value


def _identity(value, *, nullable=False):
    if value is None and nullable:
        return None
    value = _text(value, "identifier", _NAME_LIMIT)
    if value.strip() != value:
        raise ValueError("Invalid identifier")
    return value


def _quantity(value, *, nullable=False):
    if value is None and nullable:
        return None
    if type(value) is not int or not 1 <= value <= 999:
        raise ValueError("Invalid quantity")
    return value


def _revision(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid revision")
    return value


def _icon(value):
    if not isinstance(value, str) or len(value) > 100 or not _ICON.fullmatch(value):
        raise ValueError("Invalid icon")
    return value


def _unit(value):
    return None if value in (None, "") else _text(value, "unit", 40).strip()


def _ids(values):
    if not isinstance(values, (list, tuple)):
        raise ValueError("Invalid store selection")
    return list(dict.fromkeys(_identity(value) for value in values))


def _fields(data, required, optional=()):
    if not isinstance(data, dict) or not set(required) <= data.keys() or data.keys() - set(required) - set(optional):
        raise ValueError("Invalid fields")


def timestamp(now):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required")
    return now.isoformat()


def _parse_time(value, *, allow_day=False):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")
    if allow_day and _DATE.fullmatch(value):
        return date.fromisoformat(value)
    parsed = datetime.fromisoformat(value)
    timestamp(parsed)
    return parsed


def _local_day(value, now):
    parsed = _parse_time(value, allow_day=True)
    if isinstance(parsed, datetime):
        return parsed.astimezone(now.tzinfo).date()
    return parsed


def _history_time(value, now):
    parsed = _parse_time(value, allow_day=True)
    if isinstance(parsed, datetime):
        return parsed.astimezone(timezone.utc)
    return datetime.combine(parsed, datetime.min.time(), now.tzinfo).astimezone(timezone.utc)


def new_product(
    name, category, icon="mdi:cart-outline", quantity=1, preferred_stores=(),
    temporary=False, unit=None,
):
    if type(temporary) is not bool:
        raise ValueError("Invalid product type")
    if category is None and not temporary:
        raise ValueError("Invalid category")
    return {
        "id": str(uuid4()),
        "name": _text(name, "product name", _NAME_LIMIT).strip(),
        "category": _identity(category, nullable=temporary),
        "icon": _icon(icon),
        "default_quantity": _quantity(quantity),
        "unit": _unit(unit),
        "preferred_stores": _ids(preferred_stores),
        "temporary": temporary,
        "revision": 0,
        "request": None,
        "history": [],
        "undo": None,
        "archived": False,
    }


def _check(record, revision):
    if record["revision"] != _revision(revision):
        raise Conflict("Item has changed. Refresh before retrying.")


def _commit(product, **changes):
    result = deepcopy(product)
    result.update(deepcopy(changes))
    result["revision"] += 1
    return result


def request(product, revision, actor, now, quantity=None, note="", stores=None):
    _check(product, revision)
    if product["archived"] or product["request"] is not None:
        raise Conflict("Product is already requested or archived")
    entry = {
        "id": str(uuid4()),
        "actor": _identity(actor),
        "at": timestamp(now),
        "quantity": _quantity(product["default_quantity"] if quantity is None else quantity),
        "unit": product.get("unit"),
        "note": _text(note, "note", _NOTE_LIMIT, blank=True),
        "stores": _ids(product["preferred_stores"] if stores is None else stores),
    }
    return _commit(product, request=entry, undo=None)


def edit_request(product, revision, quantity, note, stores):
    _check(product, revision)
    if product["request"] is None:
        raise Conflict("No active request")
    entry = {
        **product["request"],
        "quantity": _quantity(quantity, nullable=product["request"]["quantity"] is None),
        "note": _text(note, "note", _NOTE_LIMIT, blank=True),
        "stores": _ids(stores),
    }
    return _commit(product, request=entry)


def cancel(product, revision):
    _check(product, revision)
    if product["request"] is None:
        raise Conflict("No active request")
    return _commit(product, request=None, undo=None, archived=product["temporary"])


def purchase(product, revision, actor, now, store=None, limit=30):
    _check(product, revision)
    entry = product["request"]
    if entry is None:
        raise Conflict("No active request")
    if type(limit) is not int or limit < 1:
        raise ValueError("History limit must be positive")
    record = {
        "id": str(uuid4()),
        "product_id": product["id"],
        "at": timestamp(now),
        "actor": _identity(actor),
        "store": _identity(store, nullable=True),
        "quantity": entry["quantity"],
        "unit": entry.get("unit"),
        "request": entry,
    }
    # Keep the explicitly recorded purchase within the retained history even
    # when a device clock was corrected or a legacy date was in the future.
    history = sorted(product["history"], key=lambda item: _history_time(item["at"], now))
    retained = history[-(limit - 1):] if limit > 1 else []
    return _commit(
        product,
        request=None,
        history=sorted([*retained, record], key=lambda item: _history_time(item["at"], now)),
        archived=product["temporary"],
        undo={
            "purchase_id": record["id"],
            "at": record["at"],
            "request": entry,
            "history": product["history"],
            "revision": revision + 1,
        },
    )


def undo_purchase(product, revision, purchase_id, now, hours=24):
    _check(product, revision)
    undo = product["undo"]
    if (
        not undo
        or undo["purchase_id"] != purchase_id
        or undo["revision"] != revision
        or product["request"] is not None
        or (product["archived"] and not product["temporary"])
    ):
        raise Conflict("Purchase can no longer be undone")
    timestamp(now)
    elapsed = now.astimezone(timezone.utc) - _parse_time(undo["at"]).astimezone(timezone.utc)
    if elapsed < timedelta(0) or elapsed > timedelta(hours=hours):
        raise Conflict("Undo period expired")
    return _commit(product, request=undo["request"], history=undo["history"], undo=None, archived=False)


def _purchase_stats(product, now, minimum, fraction, enabled):
    if product["temporary"] or product["archived"] or not product["history"]:
        return None
    timestamp(now)
    recent = max(product["history"], key=lambda item: _history_time(item["at"], now))
    dates = sorted({_local_day(item["at"], now) for item in product["history"]})
    interval = mean((end - start).days for start, end in zip(dates, dates[1:])) if len(dates) >= minimum else None
    elapsed = (now.date() - dates[-1]).days
    return {
        "last_purchase": recent["at"],
        "average_days": interval,
        "next_purchase": (dates[-1] + timedelta(days=ceil(interval))).isoformat() if interval is not None else None,
        "days_since": elapsed,
        "check_stock": enabled and interval is not None and product["request"] is None and elapsed >= fraction * interval,
    }


def stock_hint(product, now, min_purchases=4, fraction=.85):
    stats = _purchase_stats(product, now, min_purchases, fraction, True)
    if stats and stats["average_days"] is not None and product["request"] is None:
        return stats
    return None


def hints(state, now):
    """Summarize fixed-product history in Home Assistant's calendar days."""
    config = state["settings"]
    return {
        product_id: stats
        for product_id, product in state["products"].items()
        if (stats := _purchase_stats(product, now, 4, config.get("hint_fraction", .85), config.get("hints_enabled", True)))
    }


def preferred_for(product, store):
    entry = product["request"]
    return entry is not None and (not entry["stores"] or store in entry["stores"])


def _result(record):
    return {"id": record["id"], "revision": record["revision"]}


def _record(bucket, data):
    record = bucket.get(_identity(data["id"]))
    if record is None:
        raise Conflict("Item no longer exists")
    _check(record, data.get("revision"))
    return record


def _require_category(state, category):
    record = state["categories"].get(_identity(category))
    if record is None or record["archived"]:
        raise ValueError("Unknown or archived category")
    return category


def _require_store(state, store):
    if store is not None and _identity(store) not in state["stores"]:
        raise ValueError("Unknown store")
    return store


def _selected_stores(state, selected, *, existing=()):
    stores = _ids(selected)
    available = state["stores"]
    if any(
        store not in existing and (store not in available or available[store].get("archived"))
        for store in stores
    ):
        raise ValueError("Unknown or archived store preference")
    return stores


def _category_save(state, data):
    categories = state["categories"]
    _fields(data, (), ("id", "revision", "name", "icon", "archived"))
    if "id" in data:
        record = _record(categories, data)
    else:
        if "revision" in data or data.get("archived"):
            raise ValueError("Invalid new category")
        record = {"id": str(uuid4()), "revision": -1, "icon": "mdi:shape-outline", "archived": False}
    archived = data.get("archived", record["archived"])
    if type(archived) is not bool or (archived and not record["archived"]):
        raise ValueError("Use the archive action to archive a category")
    updated = {
        **record,
        "name": _text(data.get("name", record.get("name")), "category name", _NAME_LIMIT).strip(),
        "icon": _icon(data.get("icon", record["icon"])),
        "archived": archived,
        "revision": record["revision"] + 1,
    }
    categories[record["id"]] = updated
    return _result(updated)


def _category_archive(state, data):
    _fields(data, ("id", "revision"), ("category",))
    record = _record(state["categories"], data)
    source = record["id"]
    destination = data.get("category")
    if destination is not None and (_require_category(state, destination) == source):
        raise ValueError("Choose a different category")
    affected = [item for item in state["products"].values() if item["category"] == source and not item["archived"]]
    if affected and destination is None:
        raise Conflict("Move active products before archiving the category")
    for item in affected:
        state["products"][item["id"]] = _update_product(item, category=destination)
    updated = {**record, "archived": True, "revision": record["revision"] + 1}
    state["categories"][source] = updated
    return _result(updated)


def _update_product(product, **changes):
    updated = _commit(product, **changes)
    if updated["undo"] is not None:
        updated["undo"]["revision"] = updated["revision"]
    return updated


def _product_save(state, data):
    _fields(
        data, (),
        ("id", "revision", "name", "icon", "category", "default_quantity", "unit", "preferred_stores", "archived"),
    )
    products = state["products"]
    if "id" not in data:
        if "revision" in data or data.get("archived"):
            raise ValueError("Invalid new product")
        updated = new_product(
            data.get("name"),
            _require_category(state, data.get("category")),
            data.get("icon", "mdi:cart-outline"),
            data.get("default_quantity", 1),
            _selected_stores(state, data.get("preferred_stores", ())),
            unit=data.get("unit"),
        )
    else:
        product = _record(products, data)
        if product["temporary"]:
            raise ValueError("Temporary products are managed on the shopping list")
        archived = data.get("archived", product["archived"])
        if type(archived) is not bool or (archived and not product["archived"]):
            raise ValueError("Use the archive action to archive a product")
        category = data.get("category", product["category"])
        if not archived or category != product["category"]:
            _require_category(state, category)
        updated = _update_product(
            product,
            name=_text(data.get("name", product["name"]), "product name", _NAME_LIMIT).strip(),
            icon=_icon(data.get("icon", product["icon"])),
            category=category,
            default_quantity=_quantity(data.get("default_quantity", product["default_quantity"])),
            unit=_unit(data.get("unit", product.get("unit"))),
            preferred_stores=_selected_stores(
                state, data.get("preferred_stores", product["preferred_stores"]), existing=product["preferred_stores"],
            ),
            archived=archived,
        )
    products[updated["id"]] = updated
    return _result(updated)


def _product_archive(state, data):
    _fields(data, ("id", "revision"))
    product = _record(state["products"], data)
    if product["request"] is not None:
        raise Conflict("Cancel the active request before archiving the product")
    updated = _update_product(product, archived=True, undo=None)
    state["products"][updated["id"]] = updated
    return _result(updated)


def _seed(state, data):
    _fields(data, (), ("language",))
    language = data.get("language", "is")
    if language not in ("is", "en"):
        raise ValueError("Unsupported starter catalog language")
    shift = int(language == "en")
    categories, products = state["categories"], state["products"]
    created = 0
    for category_spec in _STARTER:
        category_name = category_spec[shift]
        category = next(
            (item for item in categories.values() if not item["archived"] and item["name"].casefold() == category_name.casefold()),
            None,
        )
        if category is None:
            category = _category_save(state, {"name": category_name, "icon": category_spec[2]})
        category_id = category["id"]
        current = {item["name"].casefold() for item in products.values() if item["category"] == category_id}
        for product_spec in category_spec[3]:
            product_name = product_spec[shift]
            if product_name.casefold() not in current:
                _product_save(state, {"name": product_name, "category": category_id, "icon": product_spec[2]})
                created += 1
    return {"created": created}


def _temporary(state, data, actor, now):
    _fields(data, ("name",), ("quantity", "note", "stores", "unit"))
    product = new_product(
        data["name"], None, quantity=data.get("quantity", 1), temporary=True, unit=data.get("unit"),
    )
    updated = request(
        product, 0, actor, now,
        note=data.get("note", ""), stores=_selected_stores(state, data.get("stores", ())),
    )
    state["products"][updated["id"]] = updated
    return _result(updated)


def _single(state, action, data, actor, now):
    optional = {
        "request": ("quantity", "note", "stores"),
        "edit_request": ("quantity", "note", "stores"),
        "cancel": (),
        "purchase": ("store",),
        "undo": (),
    }
    required = ("id", "revision", "purchase_id") if action == "undo" else ("id", "revision")
    _fields(data, required, optional[action])
    products, config = state["products"], state["settings"]
    product = _record(products, data)
    revision = product["revision"]
    if action == "request":
        selected = data.get("stores")
        if "stores" in data:
            selected = _selected_stores(state, selected)
        if "quantity" in data:
            _quantity(data["quantity"])
        updated = request(product, revision, actor, now, data.get("quantity"), data.get("note", ""), selected)
    elif action == "edit_request":
        entry = product["request"]
        if entry is None:
            raise Conflict("No active request")
        updated = edit_request(
            product, revision, data.get("quantity", entry["quantity"]), data.get("note", entry["note"]),
            _selected_stores(state, data.get("stores", entry["stores"]), existing=entry["stores"]),
        )
    elif action == "cancel":
        updated = cancel(product, revision)
    elif action == "purchase":
        updated = purchase(
            product, revision, actor, now, _require_store(state, data.get("store")), config.get("history_limit", 30),
        )
    else:
        updated = undo_purchase(product, revision, _identity(data["purchase_id"]), now, config.get("undo_hours", 24))
    if action == "cancel" and updated["temporary"] and not updated["history"]:
        del products[updated["id"]]
    else:
        products[updated["id"]] = updated
    result = _result(updated)
    if action == "purchase":
        result["purchase_id"] = updated["undo"]["purchase_id"]
    return result


def _purchase_all(state, data, actor, now):
    _fields(data, ("items",), ("store",))
    if not isinstance(data["items"], list) or not data["items"]:
        raise ValueError("A confirmed purchase snapshot is required")
    store = _require_store(state, data.get("store"))
    products, config = state["products"], state["settings"]
    updated = {}
    for item in data["items"]:
        _fields(item, ("id", "revision"))
        product = _record(products, item)
        identity = product["id"]
        if identity in updated:
            raise ValueError("Duplicate product in purchase snapshot")
        updated[identity] = purchase(product, item["revision"], actor, now, store, config.get("history_limit", 30))
    batch_id = str(uuid4())
    items = [{"id": identity, "purchase_id": product["undo"]["purchase_id"]} for identity, product in updated.items()]
    products.update(updated)
    state["batches"][batch_id] = {"id": batch_id, "at": timestamp(now), "items": items}
    return {
        "batch_id": batch_id,
        "items": [{**item, "revision": updated[item["id"]]["revision"]} for item in items],
    }


def _undo_batch(state, data, now):
    _fields(data, ("batch_id",))
    batch_id = _identity(data["batch_id"])
    batch = state["batches"].get(batch_id)
    if batch is None:
        raise Conflict("Purchase batch can no longer be undone")
    products, config = state["products"], state["settings"]
    updated = {}
    for item in batch["items"]:
        identity = item["id"]
        product = products.get(identity)
        if product is None:
            raise Conflict("Purchase batch can no longer be undone")
        updated[identity] = undo_purchase(
            product, product["revision"], item["purchase_id"], now, config.get("undo_hours", 24),
        )
    products.update(updated)
    del state["batches"][batch_id]
    return {
        "batch_id": batch_id,
        "items": [{**item, "revision": updated[item["id"]]["revision"]} for item in batch["items"]],
    }


def _prune_undo(state, now):
    cutoff = now.astimezone(timezone.utc) - timedelta(hours=state["settings"].get("undo_hours", 24))
    available = {}
    for product_id, product in state["products"].items():
        undo = product["undo"]
        if undo is None:
            continue
        if _parse_time(undo["at"]) < cutoff:
            product["undo"] = None
        else:
            available[product_id] = undo["purchase_id"]
    for batch_id, batch in list(state["batches"].items()):
        if any(available.get(item["id"]) != item["purchase_id"] for item in batch["items"]):
            del state["batches"][batch_id]


def prune_history(state):
    """Honor an explicit retention change in current and undo histories."""
    limit = state["settings"].get("history_limit", 30)
    for product in state["products"].values():
        previous = product["history"]
        undo = product["undo"]
        baseline = undo["history"] if undo else []
        if len(previous) > limit or len(baseline) > limit:
            retained = previous[-limit:]
            if undo and not any(item["id"] == undo["purchase_id"] for item in retained):
                # The purchase is the most recent action even if its clock time
                # predates another entry.
                latest_action = next(item for item in previous if item["id"] == undo["purchase_id"])
                retained = [latest_action, *retained[1:]]
            updated = _update_product(product, history=retained)
            if undo is not None:
                updated["undo"]["history"] = baseline[-limit:]
            state["products"][product["id"]] = updated


def mutate(state, action, data, actor, now):
    """Apply a shopping mutation to the caller's private transaction state."""
    timestamp(now)
    administrative = {
        "category_save": _category_save,
        "category_archive": _category_archive,
        "product_save": _product_save,
        "product_archive": _product_archive,
        "seed": _seed,
    }
    if action not in administrative:
        _identity(actor)
    if action in administrative:
        result = administrative[action](state, data)
    elif action == "temporary":
        result = _temporary(state, data, actor, now)
    elif action == "purchase_all":
        result = _purchase_all(state, data, actor, now)
    elif action == "undo_batch":
        result = _undo_batch(state, data, now)
    elif action in ACTIONS:
        result = _single(state, action, data, actor, now)
    else:
        raise ValueError("Unknown shopping action")
    _prune_undo(state, now)
    return result


def _validate_request(entry):
    _fields(entry, ("id", "actor", "at", "quantity", "note", "stores"), ("unit",))
    _identity(entry["id"])
    _identity(entry["actor"], nullable=True)
    if entry["at"] is not None:
        _parse_time(entry["at"], allow_day=True)
    _quantity(entry["quantity"], nullable=True)
    _unit(entry.get("unit"))
    _text(entry["note"], "note", _NOTE_LIMIT, blank=True)
    _ids(entry["stores"])


def _validate_history(entries, product_id, purchase_ids=None):
    if not isinstance(entries, list):
        raise ValueError("Invalid purchase history")
    if purchase_ids is None:
        purchase_ids = set()
    for entry in entries:
        _fields(entry, ("id", "product_id", "at", "actor", "store", "quantity", "request"), ("unit",))
        if entry["product_id"] != product_id:
            raise ValueError("Purchase belongs to a different product")
        identity = _identity(entry["id"])
        if identity in purchase_ids:
            raise ValueError("Duplicate purchase identifier")
        purchase_ids.add(identity)
        _parse_time(entry["at"], allow_day=True)
        _identity(entry["actor"], nullable=True)
        _identity(entry["store"], nullable=True)
        _quantity(entry["quantity"], nullable=True)
        _unit(entry.get("unit"))
        if entry["request"] is not None:
            _validate_request(entry["request"])


def _validate_product(product, identity, categories, purchase_ids):
    _fields(
        product,
        (
            "id", "name", "category", "icon", "default_quantity", "preferred_stores",
            "temporary", "revision", "request", "history", "undo", "archived",
        ),
        ("unit",),
    )
    if _identity(identity) != product["id"]:
        raise ValueError("Invalid saved product")
    if type(product["temporary"]) is not bool or type(product["archived"]) is not bool:
        raise ValueError("Invalid product status")
    _text(product["name"], "product name", _NAME_LIMIT)
    category = _identity(product["category"], nullable=product["temporary"])
    if category is not None and category not in categories:
        raise ValueError("Missing product category")
    if category is not None and categories[category]["archived"] and not product["archived"]:
        raise ValueError("Active product has an archived category")
    _icon(product["icon"])
    _quantity(product["default_quantity"])
    _unit(product.get("unit"))
    _ids(product["preferred_stores"])
    revision = _revision(product["revision"])
    active = product["request"]
    if active is not None:
        if product["archived"]:
            raise ValueError("Archived product has an active request")
        _validate_request(active)
    _validate_history(product["history"], identity, purchase_ids)
    undo = product["undo"]
    if undo is not None:
        _fields(undo, ("purchase_id", "at", "request", "history", "revision"))
        if active is not None or _revision(undo["revision"]) != revision:
            raise ValueError("Invalid saved undo")
        record = next((item for item in product["history"] if item["id"] == undo["purchase_id"]), None)
        if record is None or record["at"] != undo["at"] or record["request"] != undo["request"]:
            raise ValueError("Undo does not match a purchase")
        _parse_time(undo["at"])
        _validate_request(undo["request"])
        _validate_history(undo["history"], identity)
        if any(item["id"] == undo["purchase_id"] for item in undo["history"]):
            raise ValueError("Undo history contains the purchase it restores")


def validate(state):
    """Validate the persisted shopping state before normal operations use it."""
    try:
        categories, products, batches = (state[key] for key in ("categories", "products", "batches"))
        if not all(isinstance(bucket, dict) for bucket in (categories, products, batches)):
            raise ValueError("Invalid shopping records")
        for identity, category in categories.items():
            _fields(category, ("id", "name", "icon", "revision", "archived"))
            if _identity(identity) != category["id"] or type(category["archived"]) is not bool:
                raise ValueError("Invalid saved category")
            _text(category["name"], "category name", _NAME_LIMIT)
            _icon(category["icon"])
            _revision(category["revision"])
        purchase_ids = set()
        requests = set()
        for identity, product in products.items():
            _validate_product(product, identity, categories, purchase_ids)
            active = product["request"]
            if active is not None:
                if active["id"] in requests:
                    raise ValueError("Duplicate active request identifier")
                requests.add(active["id"])
        for batch_id, batch in batches.items():
            _fields(batch, ("id", "at", "items"))
            if batch["id"] != _identity(batch_id):
                raise ValueError("Invalid purchase batch")
            _parse_time(batch["at"])
            if not isinstance(batch["items"], list) or not batch["items"]:
                raise ValueError("Empty purchase batch")
            seen = set()
            for item in batch["items"]:
                _fields(item, ("id", "purchase_id"))
                identity = _identity(item["id"])
                purchase_id = _identity(item["purchase_id"])
                if identity in seen or identity not in products or purchase_id not in purchase_ids:
                    raise ValueError("Invalid purchase batch member")
                undo = products[identity]["undo"]
                if undo is None or undo["purchase_id"] != purchase_id or undo["at"] != batch["at"]:
                    raise ValueError("Purchase batch has stale undo data")
                seen.add(identity)
    except (KeyError, TypeError, OverflowError) as err:
        raise ValueError("Invalid persisted shopping state") from err

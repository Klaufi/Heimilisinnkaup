"""Compatibility imports for the original standalone shopping-core tests."""

from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def _load(name):
    location = Path(__file__).resolve().parents[1] / "custom_components" / "heimilisinnkaup" / f"{name}.py"
    spec = spec_from_file_location(f"_heimilisinnkaup_{name}", location)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_domain = _load("domain")
_stores = _load("stores")

Conflict = _domain.Conflict
timestamp = _domain.timestamp
new_product = _domain.new_product
request = _domain.request
edit_request = _domain.edit_request
cancel = _domain.cancel
purchase = _domain.purchase
undo_purchase = _domain.undo_purchase
stock_hint = _domain.stock_hint
preferred_for = _domain.preferred_for
minutes = _stores.minutes
store_open = _stores.store_open


def reminder_allowed(store, now, entered_at, last_sent, pending_count, dwell=60, cooldown=30):
    """Evaluate the original prototype's time and pending count checks."""
    timestamp(now)
    if not entered_at or pending_count <= 0 or not store_open(store, now):
        return False
    if now - entered_at < timedelta(seconds=dwell):
        return False
    return last_sent is None or now - last_sent >= timedelta(minutes=cooldown)

"""Integration constants and defaults."""

DOMAIN = "heimilisinnkaup"
VERSION = "0.1.0-beta.5"
STORE_KEY = f"{DOMAIN}.household"
RESOURCE_PATH = f"/{DOMAIN}/frontend"
RESOURCE_URL = f"{RESOURCE_PATH}/heimilisinnkaup-card.js?v={VERSION}"
ADMIN_PANEL = f"{DOMAIN}-admin"

DEFAULT_SETTINGS = {
    "language": "ha",
    "onboarded": False,
    "notifications_enabled": False,
    "store_catalog_enabled": False,
    "dwell_seconds": 60,
    "cooldown_minutes": 30,
    "dashboard_path": "/lovelace",
    "session_auto_close": True,
    "departure_minutes": 5,
    "maximum_session_minutes": 120,
    "history_limit": 30,
    "hints_enabled": True,
    "hint_fraction": 0.85,
    "undo_hours": 24,
    "show_history": True,
    "show_categories": True,
    "show_shopping_status": True,
    "allow_custom_items": True,
    "theme": "bubble",
    "colors": {},
}

DAILY_ACTIONS = frozenset({
    "request", "edit_request", "cancel", "purchase", "purchase_all", "undo",
    "undo_batch", "temporary", "session_start", "session_stop",
})
PRODUCT_ADMIN_ACTIONS = frozenset({
    "category_save", "category_archive", "product_save", "product_archive", "seed",
})
MEMBER_ACTIONS = frozenset({"member_save", "member_remove"})
STORE_ACTIONS = frozenset({"store_save", "store_archive"})
TRANSFER_ACTIONS = frozenset({"transfer_apply", "legacy_apply"})

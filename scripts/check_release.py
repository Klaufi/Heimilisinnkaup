"""Check release prerequisites locally without building or publishing a package."""

import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.heimilisinnkaup.stores import load_catalog

COMPONENT = ROOT / "custom_components" / "heimilisinnkaup"
CATALOG = COMPONENT / "data" / "heimilisinnkaup_verslunarskra_hnit_40m.json"


def release_issues():
    """Return unresolved prerequisites for a HACS release."""
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    documentation = urlsplit(manifest.get("documentation", ""))
    tracker = urlsplit(manifest.get("issue_tracker", ""))
    if (
        not documentation.path.rstrip("/").endswith("/heimilisinnkaup")
        or not tracker.path.rstrip("/").endswith("/heimilisinnkaup/issues")
        or documentation.scheme != "https"
        or tracker.scheme != "https"
        or documentation.netloc != tracker.netloc
        or not manifest.get("codeowners")
    ):
        yield "Confirm the repository, documentation, issue tracker and code owners."
    if not (ROOT / "LICENSE").is_file():
        yield "Confirm the project's distribution license."
    icon = COMPONENT / "brand" / "icon.png"
    if not icon.is_file() or not icon.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        yield "Include the integration's brand icon."
    try:
        load_catalog(CATALOG)
    except (ValueError, OSError):
        yield "Approve and validate the distributable Icelandic store catalog."
    for path in COMPONENT.rglob("*"):
        if path.name in ("private_import", "data_draft", ".env"):
            yield f"Remove private or draft data from the component tree ({path.name})."


if __name__ == "__main__":
    problems = list(release_issues())
    for problem in problems:
        print(problem)
    raise SystemExit(bool(problems))

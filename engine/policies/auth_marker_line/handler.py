from __future__ import annotations

from engine.authority import resolve_bundle
from engine.dial_store import topic


def apply(bundle: dict) -> dict:
    labels = (topic().get("labels") or {})
    return resolve_bundle(bundle, "auth_marker_line", labels.get("auth_marker_line"))

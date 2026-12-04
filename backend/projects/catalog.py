"""Army catalog per Town Hall (1-19). A thin view of the versioned rules in backend/rules (single source of truth).

Kept so existing imports keep working. Town Hall 19 is provisional (see rules.json `gaps`).
"""
from __future__ import annotations

from ..rules import MAX_TH, MIN_TH, catalog

__all__ = ["MAX_TH", "MIN_TH", "catalog"]

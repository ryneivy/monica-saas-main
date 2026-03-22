"""Narrative system — scripted story beats triggered by relationship + keywords."""

from __future__ import annotations

from monica.narrative.engine import NarrativeEngine
from monica.narrative.models import Beat, NarrativeState

__all__ = ["NarrativeEngine", "Beat", "NarrativeState"]

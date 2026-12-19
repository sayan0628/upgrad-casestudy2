"""Structured investigation brief returned by the model. Validated strictly; invalid output means no brief."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, ValidationError


class Brief(BaseModel):
    recommendation: Literal["approve", "decline", "escalate"]
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(min_length=1, max_length=1200)
    cited_clause_ids: list[str] = Field(default_factory=list)
    signals: list[str] = Field(default_factory=list)


def parse_brief(text: str) -> Brief | None:
    """Extract the first JSON object from model text and validate it. Returns None if it does not parse."""
    import json

    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        return Brief.model_validate(json.loads(text[start:end + 1]))
    except (json.JSONDecodeError, ValidationError):
        return None

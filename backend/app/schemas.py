"""Request bodies for the API. Responses are plain dicts (the analysis result is the
same dict that is stored in analyses.result)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(default="", max_length=5000)
    symptoms: str | None = Field(default=None, max_length=2000)
    service: str | None = None
    environment: str | None = None


class FeedbackRequest(BaseModel):
    analysis_id: str
    target_type: Literal["similar_ticket", "recommendation", "classification"]
    target_id: str = Field(min_length=1, max_length=100)    # ticket id, step number, or field name
    verdict: Literal["useful", "incorrect", "unresolved"]
    comment: str | None = Field(default=None, max_length=2000)
    analyst: str | None = Field(default=None, max_length=100)


class ResolveRequest(BaseModel):
    status: Literal["resolved", "closed"] = "resolved"
    resolution_notes: str = Field(min_length=1, max_length=5000)
    # Final labels, if the analyst corrects the predicted ones
    category: str | None = None
    subcategory: str | None = None
    intent: Literal["Incident", "Service Request", "Question", "Change Request"] | None = None
    priority: Literal["P1", "P2", "P3", "P4"] | None = None
    assignment_group: str | None = None

# app/agents/models.py
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AgentType(str, Enum):
    RESEARCH = "research"
    CODE = "code"
    DATA = "data"


class SubTask(BaseModel):
    agent: AgentType
    instruction: str
    depends_on: list[int] = Field(default_factory=list)


class RoutingDecision(BaseModel):
    tasks: list[SubTask]
    reasoning: str = Field(description="Why the router split the work this way")


class AgentResult(BaseModel):
    agent: AgentType
    success: bool
    output: Any
    error: str | None = None

class FinalResponse(BaseModel):
    answer: str
    agent_results: list[AgentResult]


# ── Per-agent outputs ─────────────────────────────────────────────────────────

class ResearchOutput(BaseModel):
    summary: str
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class CodeOutput(BaseModel):
    code: str
    language: str
    explanation: str


class DataOutput(BaseModel):
    result: Any
    format: str = Field(description="e.g. 'json', 'table', 'scalar'")
    row_count: int | None = None
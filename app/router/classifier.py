# app/router/classifier.py
import logging
from enum import Enum

from pydantic import BaseModel, Field

from app.llm import call_structured

logger = logging.getLogger(__name__)


# ── Models ────────────────────────────────────────────────────────────────────

class TaskCategory(str, Enum):
    RESEARCH = "research"
    CODE = "code"
    DATA = "data"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class ClassificationResult(BaseModel):
    category: TaskCategory
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str = Field(description="Why this category was chosen")
    requires_file: bool = Field(
        default=False,
        description="True if the task requires a file to be processed"
    )


# ── Classifier ────────────────────────────────────────────────────────────────

async def classify_task(task: str) -> ClassificationResult:
    logger.info(f"classifier: classifying — {task!r}")

    result = await call_structured(
        system=(
            "You are a task classifier for a multi-agent AI system. "
            "Given a user task, classify it into one of these categories:\n\n"
            "- research: questions, summaries, explanations, web lookups\n"
            "- code: writing, fixing, or explaining code\n"
            "- data: data analysis, CSV processing, statistics, pandas operations\n"
            "- mixed: requires more than one agent type to complete\n"
            "- unknown: cannot be determined\n\n"
            "Also set requires_file=true if the task references a file, dataset, "
            "or attachment the user must provide. "
            "Reply only in JSON matching the schema."
        ),
        user=task,
        schema=ClassificationResult,
    )

    logger.info(
        f"classifier: category={result.category} "
        f"confidence={result.confidence} "
        f"requires_file={result.requires_file}"
    )

    return result
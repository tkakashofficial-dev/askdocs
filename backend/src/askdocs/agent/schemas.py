"""Typed outputs the model must return (structured output). C#: DTOs the JSON is bound to."""

from typing import Literal

from pydantic import BaseModel, Field


class RouteDecision(BaseModel):
    route: Literal["documents", "data", "both"] = Field(
        description='"data" if the question needs numbers computed from a table '
        '(count, sum, average, top, filter, compare); "both" if it needs a rule or limit from '
        'the documents applied to the table rows; "documents" for anything else.'
    )
    reason: str = Field(description="One short sentence.")


class StandaloneQuestion(BaseModel):
    question: str = Field(
        description="The user's latest question rewritten so it makes sense without the chat."
    )


class GroundingVerdict(BaseModel):
    supported: bool = Field(description="True if every claim in the answer is in the sources.")
    unsupported_claims: list[str] = Field(
        default_factory=list, description="Claims in the answer that the sources do not support."
    )


class SqlQuery(BaseModel):
    sql: str = Field(description="One DuckDB SELECT query that answers the question.")

"""Schedule requests and responses shared by the versioned routes."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .config import COST_ORDERS, COST_SELECTIONS, COUNT_ORDERS, MAX_CANDIDATES

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
ExecutionId = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
PositiveCycle = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]
Cost = Annotated[int, Field(strict=True, gt=0, le=1_000_000)]
Ordering = Literal["probability", "heap", "random", "shortest", "ratio"]
Selection = Literal["probability", "heap", "random", "shortest", "ratio", "knapsack", "greedy"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CandidateInput(StrictModel):
    execution_id: ExecutionId
    test_case_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    probability: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
    estimated_cost: Cost | None = None


class Budget(StrictModel):
    kind: Literal["count", "cost"]
    limit: Annotated[int, Field(strict=True, ge=0, le=2_000_000_000)]


class ScheduleInput(StrictModel):
    budget: Budget
    mandatory_ids: Annotated[list[ExecutionId], Field(max_length=MAX_CANDIDATES)] = Field(default_factory=list)
    ordering_method: Ordering = "probability"
    selection_method: Selection | None = None
    seed: Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)] = 0
    save: Annotated[bool, Field(strict=True)] = False

    @model_validator(mode="after")
    def validate_request(self):
        if len(set(self.mandatory_ids)) != len(self.mandatory_ids):
            raise ValueError("mandatory execution IDs must be unique")
        allowed = COUNT_ORDERS + COST_ORDERS if self.budget.kind == "count" else COST_SELECTIONS
        if self.selection_method is not None and self.selection_method not in allowed:
            raise ValueError("selection method does not support the selected budget kind")
        return self


class ReplayInput(ScheduleInput):
    mode: Literal["historical"]
    dataset: Identifier
    cycle: PositiveCycle
    strategy: Identifier

    @model_validator(mode="after")
    def count_only(self):
        if (self.budget.kind != "count" or self.ordering_method not in COUNT_ORDERS
                or self.selection_method in COST_ORDERS):
            raise ValueError("historical replay supports count budgets and cost-free methods")
        return self


class CustomInput(ScheduleInput):
    mode: Literal["custom"]
    candidates: Annotated[list[CandidateInput], Field(min_length=1, max_length=MAX_CANDIDATES)]

    @model_validator(mode="after")
    def validate_candidates(self):
        ids = {candidate.execution_id for candidate in self.candidates}
        if len(ids) != len(self.candidates):
            raise ValueError("candidate execution IDs must be unique")
        needs_cost = (self.budget.kind == "cost" or self.ordering_method in COST_ORDERS
                      or self.selection_method in COST_ORDERS)
        if needs_cost and any(candidate.estimated_cost is None for candidate in self.candidates):
            raise ValueError("the requested budget or method requires a cost for every candidate")
        return self


ScheduleRequest = Annotated[ReplayInput | CustomInput, Field(discriminator="mode")]


class Evaluation(BaseModel):
    scope: Literal["retrospective observed executions"]
    observed_failures: int
    detected_failures: int
    recall: float | None
    precision: float | None
    first_failure_rank: int | None
    observed_verdicts: dict[int, int]


class ScheduleResult(BaseModel):
    mode: Literal["historical", "custom"]
    id: str | None = None
    created_at: str
    budget_kind: Literal["count", "cost"]
    budget_limit: int
    budget_used: int
    budget_utilization: float | None
    selection_method: Selection
    requested_selection_method: Selection | None
    ordering_method: Ordering
    seed: int
    fallback_reason: str | None
    mandatory_ids: list[int]
    expected_failing_executions: float
    selected: list[CandidateInput]
    unselected: list[CandidateInput]
    dataset: str | None = None
    cycle: int | None = None
    strategy: str | None = None
    fingerprints: dict[str, str]
    evaluation: Evaluation | None = None

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Agency(str, Enum):
    AMBULANCE = "ambulance"
    POLICE = "police"
    FIRE_AND_RESCUE = "fire_and_rescue"


class PolicyCoverage(str, Enum):
    UNIVERSAL_ONLY = "universal_only"
    DETAILED = "detailed"


class PolicyStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_id: str
    template_id: str


class PolicyBranch(BaseModel):
    model_config = ConfigDict(frozen=True)

    branch_id: str
    steps: tuple[PolicyStep, ...]


class IncidentPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    sop_id: str
    agencies: tuple[Agency, ...]
    coverage: PolicyCoverage
    steps: tuple[PolicyStep, ...] = ()
    branches: tuple[PolicyBranch, ...] = ()
    allows_secondary_policy_transition: Literal[False] = False

    @model_validator(mode="after")
    def validate_coverage(self) -> "IncidentPolicy":
        if not self.agencies:
            raise ValueError("Every incident policy requires an agency assignment.")
        if self.coverage == PolicyCoverage.DETAILED and not self.steps:
            raise ValueError("Detailed policies require ordered steps.")
        return self


class PolicyCursor(BaseModel):
    model_config = ConfigDict(frozen=True)

    sop_id: str
    position: int = Field(default=0, ge=0)
    selected_branch: str | None = None
    terminal: bool = False


class PolicyTurn(BaseModel):
    model_config = ConfigDict(frozen=True)

    template_id: str | None
    terminal: bool
    cursor: PolicyCursor

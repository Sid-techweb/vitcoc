from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

Unit = Annotated[float, Field(ge=0, le=1)]


class Marker(BaseModel):
    id: str
    building_type: str
    box: tuple[Unit, Unit, Unit, Unit]
    confidence: Unit

    @model_validator(mode="after")
    def positive_area(self):
        left, top, right, bottom = self.box
        if left >= right or top >= bottom:
            raise ValueError("Expected left < right and top < bottom")
        return self


class ScoutResult(BaseModel):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    markers: list[Marker]


class Issue(BaseModel):
    target_id: str
    reason: str
    severity: Literal["blocking", "warning"]


class Review(BaseModel):
    source: Literal["fixture", "live"]
    status: Literal["approved", "rejected"]
    issues: list[Issue]

    @model_validator(mode="after")
    def check_status(self):
        blocked = any(issue.severity == "blocking" for issue in self.issues)
        if blocked != (self.status == "rejected"):
            raise ValueError("Review status must match blocking issues")
        return self


class Step(BaseModel):
    id: str
    trigger: str
    callout: str
    marker_ids: list[str]
    consumes: dict[str, Annotated[int, Field(gt=0)]]


class BattleReview(Review):
    plan_version: str
    steps: list[Step]


class Job(BaseModel):
    id: str
    name: str
    worker: str
    currency: str
    cost: int = Field(ge=0)
    start: AwareDatetime
    finish: AwareDatetime
    reason: str

    @model_validator(mode="after")
    def check_duration(self):
        if self.finish <= self.start:
            raise ValueError("Finish must follow start")
        return self


class VillageReview(Review):
    jobs: list[Job]

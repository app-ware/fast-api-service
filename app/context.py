"""Only closed sets of form values may be used as generation context."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator
from pydantic_core import PydanticCustomError

Mood = Literal["happy", "neutral", "sad"]
Intake = Literal["all", "half", "nothing"]


class ObservationContext(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    actor: Literal["student"] = "student"
    moodMorning: Mood | None = None
    moodNoon: Mood | None = None
    moodAfternoon: Mood | None = None
    breakfast: Intake | None = None
    lunch: Intake | None = None
    snack: Intake | None = None
    water: Intake | None = None
    milk: Intake | None = None
    slept: StrictBool | None = None

    @model_validator(mode="after")
    def _only_recorded_values(self) -> Self:
        # Zero minutes is also the default for unanswered sleep, so never infer "did not sleep".
        if self.slept is False or any(getattr(self, key) is None for key in self.model_fields_set):
            raise PydanticCustomError("invalid_context", "Omit unrecorded values.")
        return self

    @property
    def has_details(self) -> bool:
        return bool(self.model_fields_set - {"actor"})


# Extend this union and the corresponding field profile together when enrolling a new form.
type GenerationContext = ObservationContext

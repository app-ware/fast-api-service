"""Strict wire contract for ``POST /internal/v1/text/assist``.

Unknown properties are rejected, strings are never coerced from other types, and the
pilot accepts only an explicit, empty ``facts`` array.
"""

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.context import GenerationContext
from app.fields import FIELD_PROFILES, MAX_INPUT_CHARS, POLICIES, Action, FieldId, Language, is_action_allowed

# C0 control characters other than tab, line feed and carriage return.
_FORBIDDEN_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class Fact(BaseModel):
    """Shape reserved for future approved facts. The pilot rejects every fact."""

    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["checkedItem"]
    label: StrictStr = Field(min_length=1, max_length=200)


class AssistRequest(BaseModel):
    # Strictness is per field: model-wide strict mode would refuse the JSON string form of the enums.
    model_config = ConfigDict(extra="forbid")

    fieldId: FieldId
    action: Action
    language: Language
    text: StrictStr = Field(default="", max_length=MAX_INPUT_CHARS)
    context: GenerationContext | None = None
    facts: list[Fact]

    @field_validator("fieldId", "action", "language", mode="before")
    @classmethod
    def _enum_from_string(cls, value: object) -> object:
        # Only the exact string form is accepted - never a number or another type coerced into a value.
        if not isinstance(value, str):
            raise PydanticCustomError("string_type", "Input should be a valid string")
        return value

    @field_validator("facts")
    @classmethod
    def _no_facts_in_pilot(cls, value: list[Fact]) -> list[Fact]:
        if value:
            raise PydanticCustomError(
                "facts_not_allowed", "Supplemental facts are not allowed in this release."
            )
        return value

    @field_validator("text")
    @classmethod
    def _no_control_characters(cls, value: str) -> str:
        if _FORBIDDEN_CONTROL.search(value):
            raise PydanticCustomError(
                "invalid_characters", "The text contains unsupported control characters."
            )
        return value

    @model_validator(mode="after")
    def _field_action_and_text(self) -> Self:
        if not is_action_allowed(self.fieldId, self.action):
            raise PydanticCustomError("action_not_allowed", "This action is not available for this field.")
        if "context" in self.model_fields_set:
            schema = FIELD_PROFILES[self.fieldId].draft_context
            if self.context and self.context.root.keys() - POLICIES[self.fieldId]["context"].keys():
                raise PydanticCustomError("extra_forbidden", "Unknown context property.")
            if self.action != Action.draft or not schema or self.context is None:
                raise PydanticCustomError("context_not_allowed", "Invalid context for this action.")
            self.context.validate_policy(self.fieldId)
        elif self.action == Action.draft and POLICIES[self.fieldId]["required"]:
            raise PydanticCustomError("context_required", "Generation context is required.")
        if len(self.text) > POLICIES[self.fieldId]["maxChars"]:
            raise PydanticCustomError("text_too_long", "Text is too long.")
        if self.action == Action.draft:
            if self.text.strip():
                raise PydanticCustomError("text_not_allowed", "Draft does not accept source text.")
        elif not self.text.strip():
            raise PydanticCustomError("text_required", "This action needs some text to work on.")
        return self


class AssistResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requestId: str
    text: str
    lang: Language

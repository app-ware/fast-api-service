"""The pilot field registry: exactly two fields and their approved action matrix.

Adding a field here is a product, privacy and security decision (see the integration plan);
the registry is deliberately code, not configuration, so every change is reviewed.
"""

from dataclasses import dataclass
from enum import Enum, StrEnum

from app.context import GenerationContext, ObservationContext


class FieldId(StrEnum):
    remarks = "dailyReport.remarks"
    notes = "dailyReport.notes"


class Action(Enum):
    # A plain Enum, not StrEnum: a member named ``translate`` would shadow ``str.translate``.
    enhance = "enhance"
    shorten = "shorten"
    warmer = "warmer"
    more_detail = "more_detail"
    formal = "formal"
    translate = "translate"
    draft = "draft"


class Language(StrEnum):
    en = "en"
    ar = "ar"
    fr = "fr"


LANGUAGE_NAMES: dict[Language, str] = {Language.en: "English", Language.ar: "Arabic", Language.fr: "French"}

# Established limits (integration plan section 2).
MAX_INPUT_CHARS = 4000
MAX_OUTPUT_CHARS = 4000


@dataclass(frozen=True)
class FieldProfile:
    field_id: FieldId
    actions: frozenset[Action]
    max_output_tokens: int
    purpose: str
    rules: tuple[str, ...]
    draft_context: type[GenerationContext] | None = None
    draft_rules: tuple[str, ...] = ()


FIELD_PROFILES: dict[FieldId, FieldProfile] = {
    FieldId.remarks: FieldProfile(
        field_id=FieldId.remarks,
        draft_context=ObservationContext,
        draft_rules=(
            "Preserve the reported moods, periods and amounts exactly. Intake means how much was consumed.",
            "Sleep indicates only that the student slept. Never infer duration, quality or time.",
        ),
        actions=frozenset(
            {
                Action.enhance,
                Action.shorten,
                Action.warmer,
                Action.more_detail,
                Action.translate,
                Action.draft,
            }
        ),
        max_output_tokens=350,
        purpose="The teacher's observation of the child's day in the daily report. Parents read it in the iCare app.",
        rules=(
            "Kind and specific. If something was difficult (ate little, cried, slept badly), say it gently but "
            "do not hide or soften the fact, and do not add reassurance that is not in the staff text.",
            "At most 4 sentences. Fewer facts, fewer sentences.",
        ),
    ),
    FieldId.notes: FieldProfile(
        field_id=FieldId.notes,
        actions=frozenset(
            {Action.enhance, Action.shorten, Action.warmer, Action.formal, Action.translate, Action.draft}
        ),
        max_output_tokens=250,
        purpose=(
            "Practical notes for parents in the daily report, such as items to bring, reminders or care "
            "instructions."
        ),
        rules=(
            "Clear, polite and short. One idea per sentence.",
            "Keep every request, item, time and date exactly as the staff member wrote it.",
        ),
    ),
}


def is_action_allowed(field_id: FieldId, action: Action) -> bool:
    return action in FIELD_PROFILES[field_id].actions

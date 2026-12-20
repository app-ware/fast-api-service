"""Fixed, localized wording returned by Draft when there are no facts to draft from.

No provider call is made for these. Each sentence describes only the state of the report
field itself. It says nothing about the child, the day, attendance, activities, meals, sleep,
behaviour, achievements or anything staff observed. It also does not claim that no staff
record exists elsewhere.

The terms follow the portal's own labels: Observation = "الملاحظة" / "Observation",
Notes (report notes) = "ملاحظات التقرير" / "Notes du rapport".

REVIEW STATUS: proposed by engineering on 2026-11-30. Native-speaker and product review of all
six entries is a release gate (see README). To withdraw an entry, set it to ``None``.
Draft then returns a clear ``draft_unavailable`` result instead of any wording.
"""

from app.errors import AIError
from app.fields import FieldId, Language

NEUTRAL_DRAFTS: dict[tuple[FieldId, Language], str | None] = {
    # Observation: an observation is a staff statement about the child. The neutral sentence names
    # the observation section only and states that this report carries no observation details.
    (FieldId.remarks, Language.en): "No observation details are included in this report for [CHILD].",
    (FieldId.remarks, Language.fr): "Ce rapport ne contient pas d’observation concernant [CHILD].",
    (FieldId.remarks, Language.ar): "لا يتضمن هذا التقرير تفاصيل ملاحظة تخص [CHILD].",
    # Notes: practical notes are requests and reminders for parents. The neutral sentence says that
    # this report has none. It does not tell parents that nothing is needed.
    (FieldId.notes, Language.en): "No practical notes are included in this report for [CHILD].",
    (FieldId.notes, Language.fr): "Ce rapport ne contient pas de note pratique concernant [CHILD].",
    (FieldId.notes, Language.ar): "لا يتضمن هذا التقرير ملاحظات عملية تخص [CHILD].",
}


def neutral_draft(field_id: FieldId, language: Language) -> str:
    wording = NEUTRAL_DRAFTS.get((field_id, language))
    if wording is None:
        raise AIError(
            422,
            "draft_unavailable",
            "Draft is not available for this field and language without details to work from.",
        )
    return wording

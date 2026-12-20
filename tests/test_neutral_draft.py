"""No-facts Draft: six reviewed sentences, field-specific, no provider call, nothing invented."""

import re

import pytest
from fastapi.testclient import TestClient

from app import neutral_drafts
from app.fields import FieldId, Language
from tests.conftest import AUTH, FakeProvider, body

URL = "/internal/v1/text/assist"

EXPECTED = {
    ("dailyReport.remarks", "en"): "No observation details are included in this report for [CHILD].",
    ("dailyReport.remarks", "fr"): "Ce rapport ne contient pas d’observation concernant [CHILD].",
    ("dailyReport.remarks", "ar"): "لا يتضمن هذا التقرير تفاصيل ملاحظة تخص [CHILD].",
    ("dailyReport.notes", "en"): "No practical notes are included in this report for [CHILD].",
    ("dailyReport.notes", "fr"): "Ce rapport ne contient pas de note pratique concernant [CHILD].",
    ("dailyReport.notes", "ar"): "لا يتضمن هذا التقرير ملاحظات عملية تخص [CHILD].",
}

# Words that would assert something about the child or the day: activity, food, sleep, mood,
# attendance, achievement, behaviour, time of day, or a judgement. None may appear.
FORBIDDEN = {
    "en": r"\b(today|day|played?|ate|eat|meal|slept|sleep|nap|happy|sad|enjoy\w*|fun|great|good|well|"
    r"absent|present|attend\w*|participat\w*|behav\w*|achiev\w*|learn\w*|progress|wonderful|lovely|"
    r"nothing to report|all is well|no concerns?)\b",
    "fr": r"\b(aujourd'hui|journée|jour|jou[ée]|mang[ée]|repas|dormi|sieste|content|heureu\w*|amus\w*|"
    r"bien|absent\w*|présent\w*|particip\w*|comportement|progr[eè]s|appris|rien à signaler)\b",
    "ar": r"(اليوم|يوم|لعب|أكل|اكل|طعام|نام|نوم|سعيد|استمتع|جميل|غائب|غياب|حاضر|حضور|شارك|سلوك|إنجاز|تقدم|تعلم)",
}


@pytest.mark.parametrize(("key", "wording"), list(EXPECTED.items()))
def test_each_field_language_pair_returns_its_reviewed_wording_without_the_provider(
    client: TestClient, provider: FakeProvider, key: tuple[str, str], wording: str
) -> None:
    field_id, language = key
    response = client.post(
        URL, json=body(fieldId=field_id, action="draft", language=language, text=""), headers=AUTH
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["text"] == wording
    assert data["lang"] == language
    assert provider.calls == []


def test_observation_and_notes_wordings_differ_in_every_language() -> None:
    for language in Language:
        remarks = neutral_drafts.NEUTRAL_DRAFTS[(FieldId.remarks, language)]
        notes = neutral_drafts.NEUTRAL_DRAFTS[(FieldId.notes, language)]
        assert remarks and notes and remarks != notes


def test_table_covers_exactly_the_six_pilot_combinations() -> None:
    assert {(f.value, lang.value) for f, lang in neutral_drafts.NEUTRAL_DRAFTS} == set(EXPECTED)


@pytest.mark.parametrize(("key", "wording"), list(EXPECTED.items()))
def test_wording_asserts_nothing_about_the_child_or_the_day(key: tuple[str, str], wording: str) -> None:
    _, language = key
    assert re.search(FORBIDDEN[language], wording, flags=re.IGNORECASE) is None
    assert not re.search(r"\d", wording)
    assert wording.count("[CHILD]") == 1 and "[" not in wording.replace("[CHILD]", "")


def test_whitespace_only_text_is_accepted_for_draft(client: TestClient, provider: FakeProvider) -> None:
    response = client.post(URL, json=body(action="draft", text="  "), headers=AUTH)
    assert response.status_code == 200
    assert provider.calls == []


def test_withdrawn_wording_returns_a_clear_unavailable_result(
    client: TestClient, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = dict(neutral_drafts.NEUTRAL_DRAFTS)
    table[(FieldId.notes, Language.fr)] = None
    monkeypatch.setattr(neutral_drafts, "NEUTRAL_DRAFTS", table)
    response = client.post(
        URL, json=body(fieldId="dailyReport.notes", action="draft", language="fr", text=""), headers=AUTH
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "draft_unavailable"
    assert provider.calls == []

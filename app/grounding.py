"""Build a closed set of factual sentences from already validated, non-identifying details.

The generator can select and order sentences. Only whole supported propositions pass, even
when an external reviewer would accept an invented addition or a changed amount.
"""

from app.context import GenerationContext
from app.fields import POLICIES, FieldId, Language

# English, French, Arabic. These are language resources, never used to admit context keys.
_PERIODS = {
    "moodMorning": ("this morning", "ce matin", "هذا الصباح"),
    "moodNoon": ("at noon", "à midi", "وقت الظهيرة"),
    "moodAfternoon": ("this afternoon", "cet après-midi", "بعد الظهر"),
}
_MOODS = {
    "happy": ("happy", "de bonne humeur", "مبتهجًا"),
    "neutral": ("in a neutral mood", "d’humeur neutre", "محايدًا"),
    "sad": ("sad", "triste", "حزينًا"),
}
_INTAKE = {
    "breakfast": ("breakfast", "son petit-déjeuner", "وجبة الإفطار"),
    "lunch": ("lunch", "son déjeuner", "وجبة الغداء"),
    "snack": ("the snack", "son goûter", "الوجبة الخفيفة"),
    "water": ("the water", "son eau", "الماء"),
    "milk": ("the milk", "son lait", "الحليب"),
}


def _observation(key: str, value: str | bool, index: int) -> str:
    if key == "slept":
        return ("[CHILD] slept.", "[CHILD] a dormi.", "سُجّل نوم [CHILD].")[index]
    if key in _PERIODS:
        period = _PERIODS[key][index]
        mood = _MOODS[str(value)][index]
        return (
            f"[CHILD] was {mood} {period}.",
            f"[CHILD] était {mood} {period}.",
            f"كان مزاج [CHILD] {mood} {period}.",
        )[index]
    item = _INTAKE[key][index]
    drink = key in ("water", "milk")
    en, fr = ("drank", "bu") if drink else ("ate", "mangé")
    return {
        "all": (
            f"[CHILD] {en} all of {item}.",
            f"[CHILD] a {fr} {'toute' if key == 'water' else 'tout'} {item}.",
            f"استهلاك [CHILD] من {item}: الكمية كاملة.",
        ),
        "half": (
            f"[CHILD] {en} half of {item}.",
            f"[CHILD] a {fr} la moitié de {item}.",
            f"استهلاك [CHILD] من {item}: نصف الكمية.",
        ),
        "nothing": (
            f"[CHILD] {en} none of {item}.",
            f"[CHILD] n’a pas {fr} {item}.",
            f"لم يُسجّل أي استهلاك من {item} لدى [CHILD].",
        ),
    }[str(value)][index]


def grounded_choices(field: FieldId, context: GenerationContext, lang: Language) -> tuple[str, ...]:
    i = (Language.en, Language.fr, Language.ar).index(lang)
    data = context.root
    if field == FieldId.album_notification:
        return (
            ("See [ALBUM_NAME].", "Discover our album [ALBUM_NAME]."),
            ("Découvrez [ALBUM_NAME].", "Consultez notre album [ALBUM_NAME]."),
            ("شاهدوا [ALBUM_NAME].", "ندعوكم للاطلاع على ألبوم [ALBUM_NAME]."),
        )[i]
    if field == FieldId.event_description:
        openings = (
            ("Join [EVENT_TITLE]", "Please join us for [EVENT_TITLE]"),
            ("Rejoignez-nous pour [EVENT_TITLE]", "Nous vous invitons à [EVENT_TITLE]"),
            ("ندعوكم لحضور [EVENT_TITLE]", "شاركونا في [EVENT_TITLE]"),
        )[i]
        tail = (" on ", " le ", " يوم ")[i] + "[EVENT_DATE]"
        if data.get("hasLocation"):
            tail += (" at ", " à ", " في ")[i] + "[EVENT_LOCATION]"
        if data.get("hasDeadline"):
            tail += (". Reply by ", ". Merci de répondre avant le ", ". يرجى الرد بحلول ")[
                i
            ] + "[EVENT_DEADLINE]"
        return tuple(start + tail + "." for start in openings)
    if field != FieldId.remarks:
        raise ValueError("Missing grounding policy")
    sentences = [_observation(k, v, i) for k, v in data.items() if k != "actor"]
    if lang == Language.ar and len(sentences) > 1:
        clauses = [s.replace(" لدى [CHILD]", "").replace(" [CHILD]", "").removesuffix(".") for s in sentences]
        sentences.insert(0, "في تقرير [CHILD]، " + "، و".join(clauses) + ".")
    if lang != Language.ar and len(sentences) > 1:
        # Lead with a compact alternative. State the name once, even with multiple facts.
        clauses = [s.removeprefix("[CHILD] ").removesuffix(".") for s in sentences]
        conjunction = " and " if lang == Language.en else " et "
        sentences.insert(0, "[CHILD] " + ", ".join(clauses[:-1]) + conjunction + clauses[-1] + ".")
    return tuple(sentences)


def grounded(text: str, field: FieldId, choices: tuple[str, ...]) -> bool:
    if text in choices:
        return True
    subject = POLICIES[field].get("draftSubject")
    if not subject or not text.startswith(subject + " ") or not text.endswith("."):
        return False
    # Allow a subset or reordering of complete recorded predicates, never free-form additions.
    for joiner in (" and ", " et "):
        parts = text[len(subject) + 1 : -1].split(joiner)
        if len(parts) != 2:
            continue
        facts = [*parts[0].split(", "), parts[1]]
        if len(set(facts)) == len(facts) and all(f"{subject} {part}." in choices for part in facts):
            return True
    return False

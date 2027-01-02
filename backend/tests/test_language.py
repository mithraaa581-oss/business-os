"""Answers in Tamil and Hindi, for problems, questions and emails."""

import pytest

from app.orchestrator import coordinator, language
from tests.test_assistant import URL, ai, claude, gemini, sign_in  # noqa: F401  (fixtures)
from tests.test_solver import PLAN

TAMIL = "என் சப்ளையர் தாமதமாக வருகிறார், ஸ்டாக் தீர்ந்துவிட்டது"
HINDI = "मेरा सप्लायर देर कर रहा है और माल खत्म हो गया है"


@pytest.mark.parametrize(("text", "chosen", "expected"), [
    (TAMIL, "en", "ta"), (HINDI, "ta", "hi"), ("My supplier is late", "en", "en"),
    ("My supplier is late", "ta", "ta"), ("Order from அன்", "en", "en"),
])
def test_the_script_decides_and_then_the_chosen_language(text, chosen, expected):
    assert language.of(text, chosen) == expected


@pytest.mark.parametrize("solve", [True, False])
@pytest.mark.parametrize(("body", "name"), [
    ({"question": TAMIL}, "Tamil"), ({"question": "My supplier is late", "language": "hi"}, "Hindi")])
def test_the_model_is_told_which_language(ai, sign_in, solve, body, name):  # noqa: F811
    owner = sign_in("owner")
    if solve:
        ai.tools(PLAN)
    ai.text("Finding: சரி.")
    ai.text("Finding: சரி.")
    assert owner.post(URL, json={**body, "solve": solve}).status_code == 202
    assert f"Language: {name}." in str(ai.system())


def test_english_stays_english(ai, sign_in):  # noqa: F811
    ai.text("Fine.")
    sign_in("owner").post(URL, json={"question": "How are we doing?"})
    assert "Language: " not in str(ai.system())


def test_an_unknown_language_is_refused(ai, sign_in):  # noqa: F811
    assert sign_in("owner").post(URL, json={"question": "Hello there", "language": "xx"}).status_code == 422


def test_rules_understand_tamil_when_the_model_is_away(ai, sign_in):  # noqa: F811
    owner = sign_in("owner")
    for _ in range(4):
        ai.error(503, "busy")
    made = owner.post(URL, json={"question": TAMIL, "solve": True}).json()
    found = owner.get(f"{URL}/{made['id']}").json()
    assert found["status"] == "completed" and "inventory" in [step["agent"] for step in found["plan"]]
    assert language.of(found["answer"]) == "ta" and "Evidence:" in found["answer"]


def test_waiting_approvals_are_not_called_none_in_tamil():
    class Task:
        result = {"figures": [{"label": coordinator.WAITING, "value": 2}]}

    fixed = coordinator.correct_approval("Finding: சரி.\nApproval: எதுவும் இல்லை.", [Task()], "ta")
    assert "Approval: 2 " in fixed
    right = "Approval: 2 கோரிக்கைகள் உள்ளன."
    assert coordinator.correct_approval(right, [Task()], "ta") == right


def test_email_headings_are_translated():
    assert language.heading("Evidence", "ta") == "ஆதாரம்" and language.heading("Evidence", "en") == "Evidence"
    assert language.HEADINGS["ta"].keys() == language.HEADINGS["hi"].keys()

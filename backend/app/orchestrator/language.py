"""Answers in Tamil or Hindi, for people who write, speak or read those.

The labels of an answer (Finding, Evidence…) stay in English, because the page and the email look for them
and show them translated. Messages for customers and suppliers stay in English too.
"""

import re
from typing import Literal

Language = Literal["en", "ta", "hi"]
NAMES = {"ta": "Tamil", "hi": "Hindi"}
SCRIPTS = {"ta": re.compile("[\u0b80-\u0bff]"), "hi": re.compile("[\u0900-\u097f]")}
ENOUGH = 4  # letters, so one name in another script doesn't change the language

NOTE = """

Language: {name}. This comes before anything above about the language.
- Write everything the person reads in simple, everyday {name}, in its own script: the answer, each "why" in a \
plan, and each reason for sending something for approval. Use the words a shopkeeper uses, not formal or \
literary ones.
- Keep the labels exactly as they are, in English: Finding:, Evidence:, Problem:, Action:, Impact:, Approval:. \
Translate a sentence you were told to copy.
- Keep names of people, businesses, products and pages as the results write them. Keep amounts and numbers in \
the digits 0 to 9."""

MIXED = """

- If the person writes Tamil or Hindi in English letters, such as "stock illa" or "paisa nahi aaya", answer in \
that language in its own script, but keep the labels above in English."""


def of(text: str, chosen: Language = "en") -> Language:
    """The script someone writes in decides. Otherwise it is the language they chose for the page."""
    for language, script in SCRIPTS.items():
        if len(script.findall(text)) >= ENOUGH:
            return language
    return chosen


def reminder(language: Language) -> dict[str, str]:
    """Goes with the problem itself, because a model forgets the instructions for the smaller texts first."""
    if language not in NAMES:
        return {}
    return {"write_in": f"{NAMES[language]}, for every sentence a person reads: each why in the plan, each reason "
                        "for approval, every evidence line and the answer. Only the labels and names stay in English."}


def note(language: Language) -> str:
    """Goes at the end of the model's instructions."""
    return NOTE.format(name=NAMES[language]) if language in NAMES else MIXED


WAITING = {
    "ta": "{n} வேலைகள் உங்கள் முடிவுக்காக Approvals பக்கத்தில் காத்திருக்கின்றன.",
    "hi": "{n} काम Approvals पेज पर आपके फ़ैसले का इंतज़ार कर रहे हैं।",
}

# What simple rules write when the AI model can't be reached.
RULES = {
    "en": ("The AI model stopped answering, so this is what the agents found, without its explanation.",
           "Open the results below. You can send anything the agents prepared for approval from there."),
    "ta": ("AI பதில் தரவில்லை. அதனால் ஏஜென்ட்கள் கண்டுபிடித்ததை அப்படியே, விளக்கம் இல்லாமல் காட்டுகிறோம்.",
           "கீழே உள்ள முடிவுகளைத் திறந்து பாருங்கள். ஏஜென்ட்கள் தயாரித்ததை அங்கிருந்தே ஒப்புதலுக்கு அனுப்பலாம்."),
    "hi": ("AI ने जवाब नहीं दिया, इसलिए एजेंटों को जो मिला वह बिना समझाए यहाँ दिया गया है।",
           "नीचे दिए नतीजे खोलें। एजेंटों ने जो तैयार किया है, उसे वहीं से मंज़ूरी के लिए भेज सकते हैं।"),
}

# The headings of an emailed answer.
HEADINGS = {
    "ta": {
        "You wrote": "நீங்கள் எழுதியது", "Not finished": "முடியவில்லை", "Answer": "பதில்",
        "Finding": "நாங்கள் கண்டது", "Evidence": "ஆதாரம்", "Problem": "பிரச்சினை",
        "Action": "முதலில் செய்ய வேண்டியது", "Impact": "என்ன எதிர்பார்க்கலாம்",
        "What the agents checked in your records": "உங்கள் பதிவுகளில் ஏஜென்ட்கள் பார்த்தது",
        "What you decided": "நீங்கள் எடுத்த முடிவு", "Waiting for your approval": "உங்கள் ஒப்புதலுக்காகக் காத்திருப்பது",
        "Your attachment": "நீங்கள் இணைத்த கோப்பு",
    },
    "hi": {
        "You wrote": "आपने लिखा", "Not finished": "पूरा नहीं हुआ", "Answer": "जवाब",
        "Finding": "हमें क्या मिला", "Evidence": "सबूत", "Problem": "समस्या",
        "Action": "पहले क्या करें", "Impact": "क्या उम्मीद रखें",
        "What the agents checked in your records": "एजेंटों ने आपके रिकॉर्ड में क्या देखा",
        "What you decided": "आपका फ़ैसला", "Waiting for your approval": "आपकी मंज़ूरी का इंतज़ार",
        "Your attachment": "आपकी जोड़ी हुई फ़ाइल",
    },
}


def heading(title: str, language: Language) -> str:
    return HEADINGS.get(language, {}).get(title, title)

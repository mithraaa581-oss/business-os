"""Makes the Tamil and Hindi dictionaries the site uses: frontend/src/i18n/ta.json and hi.json.

Run it after adding or changing text, from backend/, with GEMINI_API_KEY in .env:
    .venv/Scripts/python scripts/translate_site.py          only what is new
    .venv/Scripts/python scripts/translate_site.py --list   only show what is new
Only the site's own wording is sent to Google, never anyone's records. Ask someone who speaks the language
to check the result. A correction made by hand in the .json file is kept.
"""

import ast
import itertools
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
sys.path.insert(0, str(BACKEND))

LANGUAGES = {"ta": "Tamil", "hi": "Hindi"}
FOLDERS = ("agents", "services", "orchestrator", "api", "core")
NOT_SHOWN = {"ai_gemini.py", "ai_claude.py", "language.py", "speech_service.py", "config.py"}
MODEL = "gemini-3.1-flash-lite"  # not one the site answers with, so it leaves those their free limit
BATCH = 60
EVERY = 5  # seconds between requests, to stay under the free limit for each minute
SLOT = re.compile(r"\{\w\}")

RULES = """Translate the texts of a business website into {name} for people who run small shops in India.
- Use simple, everyday {name} in its own script, polite, as a shopkeeper would say it. Written neatly, without slang spellings, but not formal, literary or word for word. \
Common English words people really use, such as stock, order, bill, report, email, agent, PIN, may be written in {name} script.
- The reader is addressed politely ("நீங்கள்" in Tamil, "आप" in Hindi). Buttons are short, polite commands.
- Keep every placeholder such as {{a}}, {{b}}, {{1}} exactly once. Move it where the sentence needs it. {{a}} may hold a name, an \
amount or a phrase, so don't attach endings directly to it if that would read badly.
- Keep as they are: Business OS, BUSINESS OS, BIZIQ, Gemini, Claude, Google, Anthropic, CSV, PDF, MB, AI, and anything in <code> style \
such as GEMINI_API_KEY. Digits stay 0 to 9.
- Use one word for each of these, always: {glossary}
- Keep a comma, colon or space-like joining word at the start or end if the text has one. Some texts are pieces of a sentence.
- If a text isn't meant for people, such as code, return it unchanged.
Return a JSON object that maps each number to its translation."""

GLOSSARY = {
    "ta": "agent = ஏஜென்ட், approval = ஒப்புதல், approve = ஒப்புதல் அளி, reject = நிராகரி, workflow = பணித்தொடர், invoice = இன்வாய்ஸ், "
          "bill = பில், supplier = சப்ளையர், customer = வாடிக்கையாளர், stock = ஸ்டாக், records = பதிவுகள், demo shop = டெமோ கடை, "
          "overview = முகப்பு, autopilot = ஆட்டோபைலட், sign in = உள்நுழை, sign out = வெளியேறு, fingerprint = கைரேகை, problem = பிரச்சினை, item (something to deal with) = விஷயம், critical = அவசரம், setting something up = அமைத்தல்",
    "hi": "agent = एजेंट, approval = मंज़ूरी, approve = मंज़ूर करें, reject = नामंज़ूर करें, workflow = वर्कफ़्लो, invoice = इनवॉइस, bill = बिल, "
          "supplier = सप्लायर, customer = ग्राहक, stock = स्टॉक, records = रिकॉर्ड, demo shop = डेमो दुकान, overview = होम, "
          "autopilot = ऑटोपायलट, sign in = साइन इन, sign out = साइन आउट, fingerprint = फ़िंगरप्रिंट, problem = समस्या, item (something to deal with) = काम, critical = ज़रूरी",
}


def shown(text: str) -> bool:
    bare = SLOT.sub("", text)
    return bool(re.search(r"[A-Za-z]{2}", bare)) and len(text) < 420 and (
        bool(re.match(r"[“\"'(]?[A-Z]", text)) or " " in text.strip()) and not re.search(
        r"^(Hello,|SELECT|CREATE|UPDATE|INSERT|ALTER|https?:|/)|__|\\|<|;\s*\w+=|^[A-Z0-9_]+$|^\w+[._/]\w+$|^%", text)


def versions(node: ast.AST) -> list[str | None]:
    """The fixed texts an expression can give, or None for a value."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else [None]
    if isinstance(node, ast.IfExp):
        return versions(node.body) + versions(node.orelse)
    if isinstance(node, ast.JoinedStr):
        parts = [versions(v.value) if isinstance(v, ast.FormattedValue) else versions(v) for v in node.values]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts = [versions(node.left), versions(node.right)]
    else:
        return [None]
    return ["".join("\0" if part is None else part for part in parts)
            for parts in itertools.islice(itertools.product(*parts), 24)]


def slots(text: str) -> str:
    letters = iter("abcdefghijklmnop")
    return re.sub("\0", lambda _: "{" + next(letters, "p") + "}", text)


class Texts(ast.NodeVisitor):
    def __init__(self):
        self.found: set[str] = set()

    def visit(self, node):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return  # a docstring
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            if called.startswith(("log.", "re.", "text", "sql")):
                return
            if called.split(".")[-1] == "count" and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                one = node.args[1].value
                many = node.args[2].value if len(node.args) > 2 and isinstance(node.args[2], ast.Constant) else f"{one}s"
                self.found |= {f"{{1}} {one}", f"{{1}} {many}"}
        if isinstance(node, (ast.JoinedStr, ast.BinOp, ast.IfExp)) or (
                isinstance(node, ast.Constant) and isinstance(node.value, str)):
            whole = [slots(text) for text in versions(node) if text and text != "\0"]
            self.found |= {re.sub(r"\s+", " ", text).strip() for text in whole if shown(text)}
            if isinstance(node, ast.Constant):
                return
        if isinstance(node, ast.JoinedStr):  # its pieces mean nothing alone
            for value in node.values:
                if isinstance(value, ast.FormattedValue):
                    self.visit(value.value)
            return
        self.generic_visit(node)


def server_texts() -> set[str]:
    texts = Texts()
    for folder in FOLDERS:
        for file in sorted((BACKEND / "app" / folder).glob("*.py")):
            if file.name not in NOT_SHOWN:
                texts.visit(ast.parse(file.read_text(encoding="utf-8")))
    return texts.found


def page_texts() -> set[str]:
    done = subprocess.run(["node", "scripts/site-words.mjs"], cwd=FRONTEND, capture_output=True, check=True)
    return set(json.loads(done.stdout.decode("utf-8")))


def usable(text: str) -> str:
    """"{a} by {b}" would match almost anything, so it is only kept for numbers."""
    bare = SLOT.sub("", text)
    if re.search(r"\{[a-z]\}", text) and (len(re.findall(r"[A-Za-z]", bare)) < 8 or len(re.findall(r"[A-Za-z]+", bare)) < 2):
        numbers = itertools.count(1)
        return re.sub(r"\{[a-z]\}", lambda _: f"{{{next(numbers)}}}", text)
    return text


def translate(language: str, batch: list[str]) -> dict[str, str]:
    from app.services.ai_gemini import _client

    client = _client(60)
    asked = json.dumps({str(i): text for i, text in enumerate(batch)}, ensure_ascii=False)
    for wait in (30, 60, 0):
        try:
            answer = client.models.generate_content(model=MODEL, contents=asked, config={
                "system_instruction": RULES.format(name=LANGUAGES[language], glossary=GLOSSARY[language]),
                "response_mime_type": "application/json", "temperature": 0.2,
                "thinking_config": {"thinking_level": "low"}})
            found = json.loads(answer.text)
            good = {}
            for i, text in enumerate(batch):
                new = str(found.get(str(i), "")).strip()
                if new and sorted(SLOT.findall(new)) == sorted(SLOT.findall(text)):
                    good[text] = new
            return good
        except Exception as exc:
            print(f"  {type(exc).__name__} {str(exc)[:90]}", flush=True)
            time.sleep(wait)
    return {}


def main() -> None:
    extra = BACKEND / "scripts" / "site_texts_extra.json"  # seen on a page, but built from pieces
    texts = {usable(t) for t in page_texts() | server_texts()} | set(json.loads(extra.read_text(encoding="utf-8")))
    texts -= {"Dana Whitfield", "Alex Carter", "Nexora Retail"}  # names in the demo shop
    jobs = []
    kept = {}
    for language in LANGUAGES:
        file = FRONTEND / "src" / "i18n" / f"{language}.json"
        before = json.loads(file.read_text(encoding="utf-8"))
        kept[language] = {text: new for text, new in before.items() if text in texts}
        todo = sorted(texts - kept[language].keys())
        print(language, len(texts), "texts,", len(todo), "new", flush=True)
        if "--list" in sys.argv:
            print("\n".join(todo))
            continue
        jobs += [(language, todo[i:i + BATCH]) for i in range(0, len(todo), BATCH)]
    if "--list" in sys.argv:
        return
    with ThreadPoolExecutor(len(jobs) or 1) as pool:
        waiting = {pool.submit(lambda job=job, turn=i: (time.sleep(turn * EVERY), translate(*job))[1]): job
                   for i, job in enumerate(jobs)}
        for done in as_completed(waiting):  # saved as it goes, so stopping loses little
            language, batch = waiting[done]
            kept[language] |= done.result()
            (FRONTEND / "src" / "i18n" / f"{language}.json").write_text(
                json.dumps(dict(sorted(kept[language].items())), ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8", newline="\n")
            print(language, f"{len(done.result())}/{len(batch)}", flush=True)


if __name__ == "__main__":
    main()

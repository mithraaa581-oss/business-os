"""Check the AI connection with one tiny real request (costs a fraction of a cent).

    python scripts/check_ai.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import ai_service  # noqa: E402
from app.services.ai_types import AiError, Tool  # noqa: E402


def main() -> None:
    found = ai_service.status()
    print(f"{found.state}: {found.message} ({found.provider}, {found.model})")
    if found.state != "connected":
        sys.exit(1)
    unused = Tool("unused", "Not needed here.", {"type": "object", "properties": {}})
    try:
        reply = ai_service.Conversation("Reply in five words or fewer.", [unused]).ask("Say hello.")
    except AiError as exc:
        sys.exit(f"{found.provider} was reached but didn't answer: {exc}")
    print(f"{found.provider} replied:", reply.text)


if __name__ == "__main__":
    main()

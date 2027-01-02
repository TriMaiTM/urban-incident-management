"""Register Get Started button, greeting text, and Persistent Menu on the Facebook Page."""

import asyncio
from pathlib import Path
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.messenger import configure_messenger_profile  # noqa: E402


async def main() -> int:
    ok, detail = await configure_messenger_profile()
    if ok:
        print(f"Messenger profile configured successfully: {detail}")
        return 0
    print(f"Failed to configure Messenger profile: {detail}")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

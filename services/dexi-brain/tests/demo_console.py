"""Preview the real console without the board or an API key.

    uv run python -m tests.demo_console             # then open http://localhost:8766
    uv run python -m tests.demo_console --offline   # Dexi unplugged: pets/replay fail

Serves dexi_brain/console.html through the real server with a FakeDexi (calls are
printed here) and memory seeded with synthetic data in a temp file. Port 8766 so it
never clashes with a running brain on 8765.
"""

import sys
import tempfile
import time
from pathlib import Path

from dexi_brain.server import serve
from dexi_brain.state import Shared

from .fake import FakeDexi, seed_memory


def main() -> None:
    args = sys.argv[1:]
    offline = "--offline" in args
    port = next((int(a) for a in args if a.isdigit()), 8766)
    with tempfile.TemporaryDirectory() as tmp:
        memory = seed_memory(Path(tmp) / "memory.json")
        shared = Shared(status="online", dexi_state={"mood": "happy"},
                        last_context={"time": "Sunday 21:40", "weather_outside": "clear, 22°C",
                                      "owner_away_for": "at the laptop now", "owner_is_using": "Code"},
                        next_think=time.time() + 240)
        serve("127.0.0.1", port, FakeDexi(echo=True, offline=offline), memory, shared, "demo-model")
        print(f"demo console: http://localhost:{port}{'  [dexi offline]' if offline else ''}"
              "  (Ctrl-C to stop)", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

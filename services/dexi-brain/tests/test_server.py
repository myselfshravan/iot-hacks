"""Console server tests: real serve() on a free port, FakeDexi, Memory on a temp file.

Run from services/dexi-brain:  uv run python -m unittest discover -s tests -v
"""

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from dexi_brain.server import serve
from dexi_brain.state import Shared

from .fake import FakeDexi, seed_memory


class ConsoleServerTest(unittest.TestCase):
    dexi_kwargs: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = seed_memory(Path(self.tmp.name) / "memory.json")
        self.dexi = FakeDexi(**self.dexi_kwargs)
        self.shared = Shared(status="online")
        self.server = serve("127.0.0.1", 0, self.dexi, self.memory, self.shared, "fake-model")
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path: str, body: dict | None = None) -> tuple[int, object]:
        data = None if body is None else json.dumps(body).encode()
        try:
            with urllib.request.urlopen(self.base + path, data=data, timeout=10) as r:
                raw, code, ctype = r.read(), r.status, r.headers["Content-Type"]
        except urllib.error.HTTPError as e:
            raw, code, ctype = e.read(), e.code, e.headers["Content-Type"]
        return code, (json.loads(raw) if ctype.startswith("application/json") else raw.decode())


class TestConsole(ConsoleServerTest):
    def test_page(self):
        code, page = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn("dexi console", page)
        for panel in ('id="pets"', 'id="log"', 'id="notes"', 'id="recent"', 'id="week"', 'id="tabs"'):
            self.assertTrue(panel in page, f"console is missing {panel}")
        self.assertNotIn("<script src", page)  # no CDN / external scripts

    def test_memory_has_llm_view(self):
        code, m = self.request("/api/memory")
        self.assertEqual(code, 200)
        for key in ("notes", "days", "lines", "recent", "llm_view"):
            self.assertIn(key, m)
        self.assertEqual(m["recent"], self.memory.recent_lines())
        self.assertEqual(m["llm_view"], json.loads(json.dumps(self.memory.summary())))
        self.assertIn("prefers dark mode", m["llm_view"]["things_you_know_about_owner"])

    def test_log_newest_first(self):
        code, log = self.request("/api/log")
        self.assertEqual(code, 200)
        self.assertGreater(log[0]["id"], log[-1]["id"])

    def test_replay_spoken_line(self):
        e = next(e for e in self.memory.data["log"] if e["say"])
        code, r = self.request("/api/replay", {"id": e["id"]})
        self.assertEqual((code, r), (200, {"ok": True}))
        self.assertEqual(self.dexi.calls, [("mood", e["mood"], 10), ("say", e["say"], 10)])

    def test_replay_quiet_thought_only_sets_mood(self):
        e = next(e for e in self.memory.data["log"] if not e["say"])
        self.request("/api/replay", {"id": e["id"]})
        self.assertEqual(self.dexi.calls, [("mood", e["mood"], 10)])

    def test_replay_unknown_id(self):
        code, r = self.request("/api/replay", {"id": 99999})
        self.assertEqual(code, 404)
        self.assertEqual(self.dexi.calls, [])

    def test_note_and_forget(self):
        self.request("/api/memory/note", {"text": "drinks filter coffee"})
        notes = self.request("/api/memory")[1]["notes"]
        self.assertEqual(notes[-1]["text"], "drinks filter coffee")
        self.request("/api/memory/forget", {"index": len(notes) - 1})
        texts = [n["text"] for n in self.request("/api/memory")[1]["notes"]]
        self.assertNotIn("drinks filter coffee", texts)
        saved = json.loads(self.memory.path.read_text())
        self.assertNotIn("drinks filter coffee", [n["text"] for n in saved["notes"]])

    def test_pets_and_switch(self):
        code, p = self.request("/api/pets")
        self.assertEqual((code, p["active"], p["free_kb"]), (200, "clawd", 612))
        code, p = self.request("/api/pets/use", {"name": "builtin"})
        self.assertEqual((code, p["active"]), (200, "builtin"))


class TestSlowDexi(ConsoleServerTest):
    """Regression: Dexi HTTP calls must not hold shared.lock (status poll + think loop)."""
    dexi_kwargs = {"delay": 1.5}

    def _status_while(self, path: str, body: dict | None = None) -> float:
        t = threading.Thread(target=self.request, args=(path, body))
        t.start()
        time.sleep(0.2)  # let the slow call get going
        start = time.monotonic()
        code, _ = self.request("/api/status")
        took = time.monotonic() - start
        t.join()
        self.assertEqual(code, 200)
        return took

    def test_status_not_blocked_by_pets(self):
        self.assertLess(self._status_while("/api/pets"), 0.5)

    def test_status_not_blocked_by_replay(self):
        e = next(e for e in self.memory.data["log"] if e["say"])
        self.assertLess(self._status_while("/api/replay", {"id": e["id"]}), 0.5)

    def test_lock_free_during_replay(self):
        e = next(e for e in self.memory.data["log"] if e["say"])
        t = threading.Thread(target=self.request, args=("/api/replay", {"id": e["id"]}))
        t.start()
        time.sleep(0.2)
        got = self.shared.lock.acquire(timeout=0.3)  # what the think loop does
        if got:
            self.shared.lock.release()
        t.join()
        self.assertTrue(got)


class TestOfflineDexi(ConsoleServerTest):
    dexi_kwargs = {"offline": True}

    def test_pets_offline_is_an_error_not_a_hang(self):
        code, p = self.request("/api/pets")
        self.assertEqual(code, 502)
        self.assertIn("unreachable", p["error"])

    def test_replay_offline_reports_error(self):
        e = next(e for e in self.memory.data["log"] if e["say"])
        code, r = self.request("/api/replay", {"id": e["id"]})
        self.assertEqual(code, 500)
        self.assertIn("error", r)


if __name__ == "__main__":
    unittest.main()

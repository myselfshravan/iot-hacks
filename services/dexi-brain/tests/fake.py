"""Test doubles shared by the server tests and the console demo: a fake Dexi
board and a Memory seeded with synthetic data (no hardware, no API key)."""

import datetime as dt
import threading
import time
from pathlib import Path

from dexi_brain.memory import Memory


class FakeDexi:
    """Stands in for dexi_brain.dexi.Dexi. Records every call; can be made slow or offline."""

    base = "http://fake-dexi.local"

    def __init__(self, delay: float = 0.0, offline: bool = False, echo: bool = False):
        self.delay, self.offline, self.echo = delay, offline, echo
        self.calls: list[tuple] = []
        self.active = "clawd"
        self.packs = [{"name": "builtin", "kb": 0}, {"name": "clawd", "kb": 598}]
        self._lock = threading.Lock()

    def _call(self, *call) -> None:
        with self._lock:
            self.calls.append(call)
        if self.echo:
            print("fake dexi:", *call, flush=True)
        if self.delay:
            time.sleep(self.delay)
        if self.offline:
            raise ConnectionError("dexi unreachable (fake)")

    def mood(self, mood: str, secs: int = 0) -> dict:
        self._call("mood", mood, secs)
        return {"ok": True}

    def say(self, text: str, secs: int = 8) -> dict:
        self._call("say", text, secs)
        return {"ok": True}

    def pets(self) -> dict:
        self._call("pets")
        return {"active": self.active, "pets": self.packs, "free_kb": 612}

    def use_pet(self, name: str) -> dict:
        self._call("use_pet", name)
        if name not in (p["name"] for p in self.packs):
            raise ValueError(f"no pet {name!r}")
        self.active = name
        return self.pets()


LINES = [  # synthetic thoughts: (trigger, app, mood, say, remember)
    ("idle", "Code", "curious", "what are we building today?", ""),
    ("touch: a quick boop", "Code", "happy", "boop received!", ""),
    ("idle", "Slack", "neutral", "", ""),
    ("your human switched from Code to Slack", "Slack", "surprised", "slack again? brave.", ""),
    ("touch: a long hold", "Slack", "love", "purrrr", ""),
    ("idle", "Safari", "sleepy", "it's getting late, human", ""),
    ("console", "Safari", "excited", "let's ship it!", "likes shipping late at night"),
    ("idle", None, "sad", "", ""),
    ("your human just came back to the laptop", "Code", "happy", "you're back! <b>missed</b> you", ""),
    ("touch: drumming", "Code", "angry", "hey, gentle!", ""),
]


def seed_memory(path: Path) -> Memory:
    """A Memory on `path` filled with synthetic thoughts, notes and a week of days."""
    m = Memory(path)
    now = dt.datetime.now().replace(microsecond=0)
    for i, (trigger, app, mood, say, remember) in enumerate(LINES):
        e = m.log(trigger, {"owner_is_using": app}, {"mood": mood, "say": say, "remember": remember})
        e["time"] = (now - dt.timedelta(minutes=37 * (len(LINES) - i))).isoformat()
        m.said(say)
    for text in ("works on ESP32 hardware hacks", "prefers dark mode", "likes shipping late at night"):
        m.note(text)
    today = dt.date.today()
    for i, pets in enumerate((3, 0, 12, 25, 1, 7, 4)):
        m.data["days"][(today - dt.timedelta(days=i)).isoformat()] = {
            "pets": pets, "first_seen": f"0{8 + i % 2}:1{i}", "last_seen": f"2{i % 3}:4{i}"}
    m.save()
    return m

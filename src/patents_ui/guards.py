# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Spend guards for the public page: daily caps (per instance, in memory) and an optional per-visitor limit.

The per-visitor limit is OFF by default so testers can ask many questions; the daily caps and an optional GCP budget
alert remain active. Set UI_PER_VISITOR > 0 to turn it back on.

Caps: questions per visitor per window, questions per day, and dollars per day (Gemini + data, summed from each
answer's record). Visitors are keyed by a salted hash of their IP address; the IP itself is never stored or logged.
The service runs with max 1 instance. The counters live in
memory, so a restart (cold start after idle, new revision, crash) starts them at 0 again: the daily caps limit a
running instance, they are not a strict daily bound."""

import datetime as dt
import hashlib
import os
import secrets
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

MAX_QUESTION_CHARS = int(os.environ.get("UI_MAX_QUESTION_CHARS", "500"))


@dataclass
class Refusal:
    kind: str  # "rate" (429) or "cap" (503)
    retry_after_s: int


@dataclass
class Guards:
    per_visitor: int = int(os.environ.get("UI_PER_VISITOR", "0"))  # 0 = no per-visitor limit
    window_s: int = int(os.environ.get("UI_WINDOW_S", "600"))
    daily_cap: int = int(os.environ.get("UI_DAILY_CAP", "300"))
    daily_usd: float = float(os.environ.get("UI_DAILY_USD", "5"))  # Gemini + data spend per running instance per day
    clock: Callable[[], float] = time.time
    _salt: str = field(default_factory=lambda: secrets.token_hex(16))
    _seen: dict[str, deque[float]] = field(default_factory=dict)
    _day: str = ""
    _count: int = 0
    _spent: float = 0.0

    def add_spend(self, usd: float) -> None:
        """Count what an answered question cost (Gemini + BigQuery + Cloud Storage, from its record)."""
        self._roll_day(self.clock())
        self._spent += max(usd, 0.0)

    def _roll_day(self, now: float) -> str:
        day = dt.datetime.fromtimestamp(now, dt.UTC).date().isoformat()
        if day != self._day:
            self._day, self._count, self._spent = day, 0, 0.0
        return day

    def visitor_key(self, ip: str) -> str:
        return hashlib.sha256((self._salt + ip).encode()).hexdigest()[:16]

    def admit(self, ip: str) -> Refusal | None:
        """None = go ahead (and count it); otherwise the refusal to return."""
        now = self.clock()
        day = self._roll_day(now)
        if self._count >= self.daily_cap or self._spent >= self.daily_usd:
            midnight = dt.datetime.fromisoformat(day).replace(tzinfo=dt.UTC) + dt.timedelta(days=1)
            return Refusal("cap", int(midnight.timestamp() - now))
        if self.per_visitor <= 0:
            self._count += 1
            return None
        q = self._seen.setdefault(self.visitor_key(ip), deque())
        while q and now - q[0] >= self.window_s:
            q.popleft()
        if len(q) >= self.per_visitor:
            return Refusal("rate", int(self.window_s - (now - q[0])) + 1)
        q.append(now)
        self._count += 1
        return None

    def limits(self) -> dict[str, float | int]:
        """The limits in force, for the page (so its text cannot drift from the server)."""
        return {
            "per_visitor": self.per_visitor,
            "window_min": self.window_s // 60,
            "daily_questions": self.daily_cap,
            "daily_usd": self.daily_usd,
            "max_question_chars": MAX_QUESTION_CHARS,
        }


def question_error(question: str) -> str | None:
    """Plain reason a question is refused before any model call, or None."""
    if not question.strip():
        return "empty"
    if len(question) > MAX_QUESTION_CHARS:
        return "too_long"
    return None

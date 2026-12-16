"""Smoke test for phone normalisation (app/jid.py) and time handling (app/timeutil.py).

Pure functions only: no database, no network, nothing is written. Safe to run
anywhere. Exits non-zero on the first wrong answer.

Run from `backend/`:
    uv run python scripts/smoke_phone_time.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel  # noqa: E402

from app.jid import InvalidPhoneError, normalize_phone  # noqa: E402
from app.timeutil import ScheduleError, UtcDatetime, as_utc, parse_schedule  # noqa: E402

STRICT = ""  # no default country code
IN = "91"

ACCEPT = [
    # (input, default country code, expected digits)
    ("+91 98765 43210", STRICT, "919876543210"),
    ("+919876543210", STRICT, "919876543210"),
    ("+91-98765-43210", STRICT, "919876543210"),
    ("(+91) 98765 43210", STRICT, "919876543210"),
    ("00919876543210", STRICT, "919876543210"),
    ("919876543210", STRICT, "919876543210"),  # 12 digits: already has a country code
    ("+14155552671", STRICT, "14155552671"),
    ("+1234567", STRICT, "1234567"),  # 7 digits, shortest accepted
    ("+123456789012345", STRICT, "123456789012345"),  # 15 digits, E.164 maximum
    # opt-in default country code completes a bare 10-digit number only
    ("9876543210", IN, "919876543210"),
    ("09876543210", IN, "919876543210"),
    ("919876543210", IN, "919876543210"),  # never double-prefixed
    ("+14155552671", IN, "14155552671"),  # an explicit other country is left alone
]

REFUSE = [
    # (input, default country code, text the message must contain)
    ("9876543210", STRICT, "country code"),  # the live failure: no country code
    ("09876543210", STRICT, "country code"),  # national format
    ("987654321", IN, "country code"),  # 9 digits: never guessed, even with a default
    ("+123456", STRICT, "7-15"),  # too short
    ("+1234567890123456", STRICT, "7-15"),  # too long
    ("+0919876543210", STRICT, "cannot start with 0"),
    ("٩٨٧٦٥٤٣٢١٠١٢", STRICT, "only digits"),  # Arabic-Indic digits
    ("+91९८७६५४३२१०", STRICT, "only digits"),  # Devanagari digits
    ("98765abcde12", STRICT, "only digits"),
    ("+91 98765 4321O", STRICT, "only digits"),  # letter O for zero
    ("++919876543210", STRICT, "only digits"),
    ("+91+9876543210", STRICT, "only digits"),
    ("919876543210x", STRICT, "only digits"),
    ("", STRICT, "only digits"),
    ("+", STRICT, "only digits"),
]


class Out(BaseModel):
    at: UtcDatetime
    maybe: UtcDatetime | None = None


def main() -> int:
    for raw, cc, want in ACCEPT:
        got = normalize_phone(raw, cc)
        assert got == want, f"{raw!r} (default {cc!r}): expected {want}, got {got}"
    print(f"accepted forms ok ({len(ACCEPT)})")

    for raw, cc, needle in REFUSE:
        try:
            got = normalize_phone(raw, cc)
        except InvalidPhoneError as e:
            assert needle in str(e), f"{raw!r}: message {str(e)!r} lacks {needle!r}"
        else:
            raise AssertionError(f"{raw!r} (default {cc!r}) should be refused, got {got}")
    print(f"refused forms ok ({len(REFUSE)})")

    # --- schedules: explicit zone required, everything returned as UTC
    ist = parse_schedule("2026-12-20T19:00:00+05:30")
    assert ist == datetime(2026, 12, 20, 13, 30, tzinfo=timezone.utc) and ist.utcoffset().total_seconds() == 0
    assert parse_schedule("2026-12-20T13:30:00Z") == ist
    assert parse_schedule("2026-12-20T05:30:00-08:00") == ist
    for bad, code in [
        ("2026-12-20T19:00:00", "schedule_needs_timezone"),
        ("2026-12-20", "schedule_needs_timezone"),
        ("tomorrow 7pm", "schedule_invalid"),
        ("", "schedule_invalid"),
    ]:
        try:
            parse_schedule(bad)
        except ScheduleError as e:
            assert e.code == code, f"{bad!r}: code {e.code}, expected {code}"
        else:
            raise AssertionError(f"{bad!r} should be refused")
    print("schedule parsing ok")

    # --- naive datetimes read back from SQLite are UTC and are serialized with a Z
    assert as_utc(datetime(2026, 12, 20, 13, 30)).tzinfo is timezone.utc
    j = Out(at=datetime(2026, 12, 20, 13, 30), maybe=None).model_dump_json()
    assert '"at":"2026-12-20T13:30:00Z"' in j and '"maybe":null' in j, j
    j2 = Out(at=datetime.fromisoformat("2026-12-20T19:00:00+05:30")).model_dump_json()
    assert '"at":"2026-12-20T13:30:00Z"' in j2, j2
    print("UTC serialization ok")

    print("smoke_phone_time: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

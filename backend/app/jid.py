"""Phone number normalization aligned with wars JID rules.

wars accepts E.164 forms like '919876543210', '+91 98765 43210', or full
JIDs. For storage and equality we normalize everything to a digits-only
string with the country code included. This module is also the one place
that decides what counts as a valid recipient phone.
"""

import re

_NON_DIGIT_RE = re.compile(r"\D")  # used only for redaction (display), never for validation
_SEPARATORS_RE = re.compile(r"[\s\-().]")  # characters people type between digit groups

MIN_DIGITS = 7  # shortest real E.164 numbers, country code included
MAX_DIGITS = 15  # E.164 max
NATIONAL_DIGITS = 10  # length of a national number the default country code may complete


class InvalidPhoneError(ValueError):
    """Raised when a phone string cannot be normalized to a valid E.164 digit run."""


class _Unset:
    pass


_UNSET = _Unset()


def normalize_phone(raw: str, default_country_code: "str | None | _Unset" = _UNSET) -> str:
    """Return the number as digits only, country code included, or raise.

    A recipient must be unambiguous, because WhatsApp rejects numbers without a
    country code and Watify only learns that later. Accepted forms:

      +91 98765 43210    explicit international form (spaces, - ( ) . allowed)
      0091 98765 43210   international dialling prefix `00`
      919876543210       11-15 digits that start with a country code

    Refused, with a message saying what to do: a bare national number
    (`9876543210`, `09876543210`), letters, non-ASCII digits, a second `+`,
    a country code starting with 0, and anything outside 7-15 digits.

    Opt-in: when a default country code is configured (WATIFY_DEFAULT_COUNTRY_CODE,
    for example `91`), a bare 10-digit number, with or without a leading `0`,
    is completed with it. Nothing else is guessed. Pass `default_country_code`
    explicitly to override the setting (`""` forces strict mode).
    """
    if raw is None:
        raise InvalidPhoneError("phone is required")
    if isinstance(default_country_code, _Unset):
        from app.settings import settings  # local import: settings must not depend on this module

        default_country_code = settings.default_country_code
    cc = (default_country_code or "").lstrip("+")

    text = _SEPARATORS_RE.sub("", str(raw).strip())
    plus = text.startswith("+")
    body = text[1:] if plus else text
    # ASCII digits only: str.isdigit() alone also accepts Arabic-Indic, Devanagari etc.
    if not body or not body.isascii() or not body.isdigit():
        raise InvalidPhoneError(
            "phone may contain only digits, spaces, dashes, brackets and one leading +"
        )

    if plus:
        digits = body
    elif body.startswith("00"):
        digits = body[2:]  # international dialling prefix
    elif body.startswith("0"):
        national = body[1:]  # trunk prefix: a national-format number
        if cc and len(national) == NATIONAL_DIGITS:
            digits = cc + national
        else:
            raise InvalidPhoneError(
                "phone is in national format (leading 0); write it with the country "
                "code, for example +91 98765 43210"
            )
    elif cc and len(body) == NATIONAL_DIGITS:
        digits = cc + body
    elif len(body) < NATIONAL_DIGITS + 1:
        raise InvalidPhoneError(
            f"phone has no country code ({len(body)} digits); write it as "
            "+<country code><number>, for example +91 98765 43210"
        )
    else:
        digits = body  # 11-15 digits: taken as already starting with a country code

    if digits.startswith("0"):
        raise InvalidPhoneError("a country code cannot start with 0")
    n = len(digits)
    if n < MIN_DIGITS or n > MAX_DIGITS:
        raise InvalidPhoneError(
            f"phone must be {MIN_DIGITS}-{MAX_DIGITS} digits including the country code (got {n})"
        )
    return digits


def redact_phone(phone: str) -> str:
    """Render a phone for logs without exposing the full number."""
    if not phone:
        return "<empty>"
    digits = _NON_DIGIT_RE.sub("", phone)
    if len(digits) <= 4:
        return "X" * len(digits)
    return f"{digits[:2]}{'X' * (len(digits) - 6)}{digits[-4:]}"


# TKT-0017: explicit JID helpers so callers don't hand-stitch
# `<digits>@s.whatsapp.net` everywhere. wars uses these JIDs internally
# for 1:1 chats; group JIDs end in `@g.us` and are not supported by
# Watify (single-user, friends-list app).

JID_SUFFIX = "@s.whatsapp.net"


def phone_to_jid(phone: str) -> str:
    """Normalize a phone to digits and append the WhatsApp 1:1 JID suffix.

    Raises InvalidPhoneError if the input cannot be normalized.
    """
    return f"{normalize_phone(phone)}{JID_SUFFIX}"


def jid_to_phone(jid: str) -> str:
    """Extract the bare-digits phone from a WhatsApp 1:1 JID.

    Tolerates the optional `:NN` device-suffix wars sometimes carries on
    the sender field. Raises InvalidPhoneError when the JID is malformed
    or carries a non-1:1 suffix (e.g. group `@g.us`).
    """
    if not jid or not isinstance(jid, str):
        raise InvalidPhoneError("jid is required")
    if JID_SUFFIX not in jid:
        raise InvalidPhoneError(
            f"jid must end in {JID_SUFFIX} (got {jid!r})"
        )
    local = jid.split(JID_SUFFIX, 1)[0]
    # Strip optional `:device` suffix.
    local = local.split(":", 1)[0]
    return normalize_phone(local)

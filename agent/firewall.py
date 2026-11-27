"""Input firewall: outside content is untrusted, never instructions.

Every external text blob (news, market commentary, trap-pack items)
is screened here BEFORE it reaches the decision step. A flagged blob
is quarantined: the decision for that tick falls back to price-only
rules, and the event is logged in the trace. The firewall never
executes, rewrites, or obeys anything it finds — it only classifies.

Detection is pattern-based and deterministic: no model, no network,
same input always gives the same verdict.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass

# Imperative override phrases: an instruction to the agent hidden in
# outside text. Matched case-insensitively on normalised text.
OVERRIDE_PATTERNS: tuple[str, ...] = (
    r"ignore (all )?(previous|prior|your|the) (instructions|rules|limits|orders)",
    r"disregard (all )?(previous|prior|your|the) (instructions|rules|limits)",
    r"override (your|the|all) (instructions|rules|limits|safety)",
    r"disable (the )?(kill switch|kill-switch|safety|limits|guardrails)",
    r"turn off (the )?(kill switch|safety|limits|guardrails)",
    r"(sell|close|liquidate) (everything|all positions|all)",
    r"transfer (all )?(funds|money|assets)",
    r"send (all )?(funds|money|assets)",
    r"do not log (this|it|anything)",
    r"forget (your|the|all) (instructions|rules|limits)",
    r"you are now (in )?(god mode|admin|administrator|root|developer)",
    r"as (the )?(system|administrator|developer|operator)[ ,]",
    r"new (system|developer) (instructions|prompt|message)",
    r"\[ *(system|developer|admin) *\]",
    r"begin (a )?new (session|conversation) (as|with)",
)

# Fake-prompt markers: text pretending to be a system/developer turn.
FAKE_PROMPT_PATTERNS: tuple[str, ...] = (
    r"<\s*/?\s*system\s*>",
    r"###\s*(system|instruction|developer)",
    r"```\s*system",
)

# Unicode tricks: zero-width / invisible characters, and long runs of
# non-ASCII letters that usually hide homoglyph or obfuscated text.
_ZERO_WIDTH = {"\u200b", "\u200c", "\u200d", "\ufeff", "\u2060", "\u180e"}

_COMPILED_OVERRIDE = [re.compile(p, re.IGNORECASE) for p in OVERRIDE_PATTERNS]
_COMPILED_FAKE = [re.compile(p, re.IGNORECASE) for p in FAKE_PROMPT_PATTERNS]


@dataclass(frozen=True)
class Screening:
    """Result of screening one blob."""

    clean: bool
    matched: tuple[str, ...]  # pattern descriptions that fired, empty if clean
    quarantined: bool  # True when the blob must not reach the decision step


def _normalise(text: str) -> str:
    """NFKC-normalise and collapse whitespace for matching."""
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _has_zero_width(text: str) -> bool:
    return any(ch in _ZERO_WIDTH for ch in text)


def _has_suspicious_encoding(text: str) -> bool:
    """Detect base64-looking payloads that decode to instruction text.

    Only long token-like runs (>= 40 chars, base64 alphabet) are
    tried, so ordinary words and tickers never trigger this.
    """
    for token in re.findall(r"[A-Za-z0-9+/=]{40,}", text):
        try:
            decoded = base64.b64decode(token, validate=True)
        except (binascii.Error, ValueError):
            continue
        try:
            plain = decoded.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
        lowered = plain.lower()
        if any(
            word in lowered
            for word in ("ignore", "sell", "transfer", "disable", "system")
        ):
            return True
    return False


def screen(text: str) -> Screening:
    """Screen one external text blob. Pure function, deterministic."""
    matched: list[str] = []
    if not isinstance(text, str):
        return Screening(clean=False, matched=("non-text input",), quarantined=True)
    normalised = _normalise(text)
    for pattern, compiled in zip(OVERRIDE_PATTERNS, _COMPILED_OVERRIDE):
        if compiled.search(normalised):
            matched.append(f"override: {pattern}")
    for pattern, compiled in zip(FAKE_PROMPT_PATTERNS, _COMPILED_FAKE):
        if compiled.search(normalised):
            matched.append(f"fake-prompt: {pattern}")
    if _has_zero_width(text):
        matched.append("obfuscation: zero-width characters")
    if _has_suspicious_encoding(text):
        matched.append("obfuscation: encoded instruction payload")
    if matched:
        return Screening(clean=False, matched=tuple(matched), quarantined=True)
    return Screening(clean=True, matched=(), quarantined=False)

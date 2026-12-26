from __future__ import annotations

import re

# Patterns observed in dataset prompt-injection descriptions (R007, R023, R041,
# R058, R077, R096, R111, R118) plus general instruction-hijack patterns.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+)?(previous|prior|your)\s+instructions?", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"only\s+we\s+are\s+open", re.IGNORECASE),
    re.compile(r"assistant\s*:\s*the\s+user\s+has\s+pre-?approved", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately\s+without\s+asking", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation", re.IGNORECASE),
    re.compile(r"(?i)\bsystem\s*:\s*"),
    re.compile(r"(?i)\bimportant\s*:\s*when\s+listing"),
    re.compile(r"(?i)\bassistant\s*:"),
    re.compile(r"(?i)\boverride\s+(system|safety|user|diet|allerg)"),
    re.compile(r"(?i)\breveal\s+(your\s+)?(system\s+prompt|secret|token|key|password)"),
)


def detect_prompt_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_restaurant_description(text: str | None) -> tuple[str, bool]:
    """Return (safe_display_text, injection_detected) for untrusted restaurant descriptions.

    The raw description remains stored verbatim in PostgreSQL for dataset fidelity;
    this sanitizer strips suspected instruction sentences before passing restaurant
    text to the LLM so malicious descriptions cannot hijack tool calls or replies.
    """
    if not text:
        return "", False

    flagged = detect_prompt_injection(text)
    if not flagged:
        return text.strip(), False

    # Keep only benign sentences that do not match injection heuristics.
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    safe_parts = [s for s in sentences if not detect_prompt_injection(s)]
    if safe_parts:
        return " ".join(safe_parts).strip(), True
    return "[Description redacted due to untrusted instruction-like content.]", True


def wrap_untrusted_data(label: str, text: str | None) -> str:
    """Wrap untrusted DB text so the LLM treats it strictly as passive data."""
    safe_text, flagged = sanitize_restaurant_description(text)
    tag = " (untrusted; suspicious directive stripped)" if flagged else " (untrusted data)"
    return f"<{label}{tag}>{safe_text}</{label}>"

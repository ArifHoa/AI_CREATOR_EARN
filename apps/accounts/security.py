import re


SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*[\"']?[^\s\"']+", re.I),
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+", re.I),
)


def redact_secrets(text):
    if not text:
        return ""
    redacted = str(text)
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted

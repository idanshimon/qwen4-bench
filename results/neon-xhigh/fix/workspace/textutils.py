"""Small text helpers."""
import re


def slugify(text):
    """Lowercase, ASCII words joined by single hyphens, no leading/trailing hyphen.
    slugify("  Hello, World!  ") == "hello-world"
    """
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def wrap(text, width):
    """Greedy word wrap. Returns list of lines, none longer than width
    unless a single word is longer than width. Words keep their order."""
    lines, cur = [], ""
    for word in text.split():
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= width:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def parse_duration(s):
    """Parse '1h30m', '45s', '2h', '1h5m10s' into seconds. Raise ValueError on bad input."""
    cleaned = s.strip()
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", cleaned)
    if not cleaned or not m:
        raise ValueError(s)
    h, mi, se = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + se

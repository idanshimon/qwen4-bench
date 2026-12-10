"""Exact money arithmetic in integer cents."""
from __future__ import annotations
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    cents: int
    currency: str = "USD"

    @classmethod
    def parse(cls, s: str, currency: str = "USD") -> "Money":
        """'12.34' -> 1234 cents, '-0.5' -> -50, '7' -> 700. Max 2 decimals else ValueError."""
        m = re.fullmatch(r"(-)?(\d+)(?:\.(\d{1,2}))?", s.strip())
        if not m:
            raise ValueError(f"bad amount: {s!r}")
        sign, whole, frac = m.groups()
        cents = int(whole) * 100 + int((frac or "0").ljust(2, "0"))
        return cls(-cents if sign else cents, currency)

    def __add__(self, other: "Money") -> "Money":
        if self.currency != other.currency:
            raise ValueError("currency mismatch")
        return Money(self.cents + other.cents, self.currency)

    def allocate(self, ratios: list[int]) -> list["Money"]:
        """Split by integer ratios; remainders go one cent at a time to the earliest parts.
        Total of parts always equals self. Empty or all-zero ratios -> ValueError."""
        total = sum(ratios)
        if not ratios or total <= 0 or any(r < 0 for r in ratios):
            raise ValueError("bad ratios")
        parts = [self.cents * r // total for r in ratios]
        rem = self.cents - sum(parts)
        for i in range(rem):
            parts[i % len(parts)] += 1
        return [Money(p, self.currency) for p in parts]

    def __str__(self) -> str:
        sign = "-" if self.cents < 0 else ""
        c = abs(self.cents)
        return f"{sign}{c // 100}.{c % 100:02d} {self.currency}"

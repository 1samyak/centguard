"""Bounded, integer-only arithmetic for money with explicit settlement policy."""
from dataclasses import dataclass
from enum import StrEnum
import re

MAX_DIGITS = 64
MAX_PARTS = 10_000
DECIMAL = re.compile(r"([+-]?)([0-9]+)(?:\.([0-9]+))?\Z")
CODE = re.compile(r"[A-Z][A-Z0-9]{2,11}\Z")
KEY = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


class MoneyError(ValueError):
    """A malformed amount or inconsistent monetary policy."""


class RoundMode(StrEnum):
    HALF_EVEN = "half_even"
    HALF_UP = "half_up"
    TOWARD_ZERO = "toward_zero"
    AWAY_ZERO = "away_zero"
    FLOOR = "floor"
    CEILING = "ceiling"


def _integer(value: int, label: str) -> int:
    if type(value) is not int or abs(value) >= 10 ** MAX_DIGITS:
        raise MoneyError(f"{label} must be an integer of at most {MAX_DIGITS} digits")
    return value


def _scale(scale: int) -> int:
    if type(scale) is not int or not 0 <= scale <= 12:
        raise MoneyError("scale must be an integer between 0 and 12")
    return scale


def round_minor(amount: str, scale: int, mode: RoundMode | str, increment: int = 1) -> int:
    """Round a plain decimal string to an integer number of settlement minor units.

    Increment is in minor units (e.g. 5 for 0.05 at scale 2), not a display
    rule. HALF_UP resolves ties away from zero. No intermediate rounding.
    """
    _scale(scale)
    _integer(increment, "increment")
    if increment <= 0:
        raise MoneyError("increment must be positive")
    try:
        mode = RoundMode(mode)
    except (ValueError, TypeError):
        raise MoneyError("unknown rounding mode") from None
    if not isinstance(amount, str) or len(amount) > MAX_DIGITS + 2:
        raise MoneyError("amount must be a bounded plain decimal string")
    match = DECIMAL.fullmatch(amount)
    if match is None:
        raise MoneyError("amount must be a plain decimal string")
    sign, whole, frac = match.groups()
    frac = frac or ""
    if len(whole + frac) > MAX_DIGITS:
        raise MoneyError("amount exceeds digit limit")
    numerator = int(whole + frac) * 10 ** scale
    denominator = 10 ** len(frac) * increment
    quotient, remainder = divmod(numerator, denominator)
    negative = sign == "-"
    if mode == RoundMode.HALF_EVEN:
        up = 2 * remainder > denominator or (2 * remainder == denominator and quotient % 2 == 1)
    elif mode == RoundMode.HALF_UP:
        up = 2 * remainder >= denominator
    elif mode == RoundMode.AWAY_ZERO:
        up = remainder != 0
    elif mode == RoundMode.FLOOR:
        up = negative and remainder != 0
    elif mode == RoundMode.CEILING:
        up = not negative and remainder != 0
    else:
        up = False
    return _integer((-1 if negative else 1) * (quotient + up) * increment, "rounded amount")


@dataclass(frozen=True, slots=True)
class Money:
    currency: str
    scale: int
    minor: int

    def __post_init__(self) -> None:
        if not isinstance(self.currency, str) or not CODE.fullmatch(self.currency):
            raise MoneyError("currency identifier must be 3–12 uppercase ASCII letters/digits")
        _scale(self.scale)
        _integer(self.minor, "minor")

    @classmethod
    def rounded(cls, currency: str, scale: int, amount: str, mode: RoundMode | str,
                increment: int = 1) -> "Money":
        return cls(currency, scale, round_minor(amount, scale, mode, increment))

    def _compatible(self, other: "Money") -> None:
        if not isinstance(other, Money) or (self.currency, self.scale) != (other.currency, other.scale):
            raise MoneyError("money currency and scale must match")

    def __add__(self, other: "Money") -> "Money":
        self._compatible(other)
        return Money(self.currency, self.scale, self.minor + other.minor)

    def __sub__(self, other: "Money") -> "Money":
        self._compatible(other)
        return Money(self.currency, self.scale, self.minor - other.minor)

    def decimal(self) -> str:
        magnitude = str(abs(self.minor)).zfill(self.scale + 1)
        sign = "-" if self.minor < 0 else ""
        if self.scale == 0:
            return sign + magnitude
        return sign + magnitude[:-self.scale] + "." + magnitude[-self.scale:]


def allocate(total: Money, weights: dict[str, int], *, increment: int = 1) -> dict[str, Money]:
    """Largest-remainder allocation, deterministic ASCII recipient ID tie break.

    Allocate magnitude then restore sign; all shares are nonnegative for positive
    totals and nonpositive for negative totals. Weights are integer ratios.
    The total must already be divisible by the specified settlement increment.
    """
    if not isinstance(total, Money):
        raise MoneyError("total must be Money")
    _integer(increment, "increment")
    if increment <= 0 or total.minor % increment:
        raise MoneyError("total must be divisible by a positive increment")
    if not isinstance(weights, dict) or not 1 <= len(weights) <= MAX_PARTS:
        raise MoneyError("weights must be a nonempty bounded dictionary")
    for key, value in weights.items():
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise MoneyError("recipient ID must be 1–64 ASCII letters, digits, hyphens or underscores")
        _integer(value, "weight")
        if value < 0:
            raise MoneyError("weight cannot be negative")
    denominator = sum(weights.values())
    if not denominator:
        raise MoneyError("at least one weight must be positive")
    units = abs(total.minor) // increment
    divisions = {key: divmod(units * weight, denominator) for key, weight in weights.items()}
    remaining = units - sum(quotient for quotient, _ in divisions.values())
    priority = sorted(weights, key=lambda key: (-divisions[key][1], key))
    bonuses = set(priority[:remaining])
    sign = -1 if total.minor < 0 else 1
    return {key: Money(total.currency, total.scale,
                       sign * (divisions[key][0] + (key in bonuses)) * increment)
            for key in sorted(weights)}


def reconcile(expected: Money, entries: list[Money], tolerance_minor: int = 0) -> dict:
    """Report exact signed delta (observed minus expected) and tolerance status."""
    if not isinstance(expected, Money):
        raise MoneyError("expected must be Money")
    _integer(tolerance_minor, "tolerance")
    if tolerance_minor < 0:
        raise MoneyError("tolerance cannot be negative")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_PARTS:
        raise MoneyError("entries must be a nonempty bounded list")
    for item in entries:
        expected._compatible(item)
    observed = Money(expected.currency, expected.scale, sum(item.minor for item in entries))
    delta = observed - expected
    return {"observed": observed, "delta": delta, "matches": abs(delta.minor) <= tolerance_minor}

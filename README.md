# Centguard

A one-cent mismatch is small until you need to explain it across thousands of refunds, fee splits or payout records. Centguard makes the rounding and allocation policy explicit, preserves every settlement unit, and reports discrepancies rather than hiding them.

Centguard is a Python 3.11+ offline reference library and command-line tool. It has no runtime dependencies, network calls, exchange rates, live payment integration, or built-in assumptions about a currency's settlement scale.

## Try it

From this checkout, use `python -m centguard` without installing anything; or run `python -m pip install .` to install the command locally. The project is not currently distributed on a package index.

```sh
python -m centguard round 1.025 --currency INR --scale 2 --mode half_up --increment 5
python -m centguard allocate examples/allocate.json
python -m centguard check examples/check.json
```

The first command returns 105 minor units (1.05). The second distributes 10.00 as 3.34, 3.33 and 3.33; ties go to ASCII-sorted recipient IDs. The final command confirms all three shares reconcile exactly.

## Library

```python
from centguard import Money, allocate, reconcile

total = Money.rounded("INR", scale=2, amount="10.005", mode="half_even")
shares = allocate(total, {"north": 1, "south": 1, "west": 1})
assert sum(share.minor for share in shares.values()) == total.minor
assert reconcile(total, list(shares.values()))["matches"]
```

A money value is a currency identifier, a scale (0–12), and a signed integer of minor units. Addition and subtraction reject mismatched currencies or scales, even when their displayed decimal values happen to match. A currency identifier is an opaque uppercase identifier, not ISO 4217 validation. You provide a policy approved for your own payment rail and date. Do not equate display precision and actual settlement increments.

### Rounding contract

Input is a plain signed ASCII decimal string, not a float, scientific notation, locale-formatted number or blank. Bounded to 64 digits and an output of 64 minor-unit digits. Negative zero becomes zero. A positive integer settlement increment defaults to one minor unit. All rounding is performed as an integer quotient and remainder directly against that increment: no intermediate rounding.

| Mode | 1.025, scale 2, increment 5 | -1.025, same policy |
|---|---:|---:|
| half_even | 1.00 | -1.00 |
| half_up | 1.05 | -1.05 |
| toward_zero | 1.00 | -1.00 |
| away_zero | 1.05 | -1.05 |
| floor | 1.00 | -1.05 |
| ceiling | 1.05 | -1.00 |

Half even uses parity in increment units, not minor units. Half up means ties away from zero.

### Allocation contract

Provide unique recipient IDs (1–64 ASCII letters, digits, underscore or hyphen), nonnegative integer weights and at least one positive weight. The total must already be divisible by the settlement increment. Split magnitude into quotient shares, then distribute remaining increments by descending fractional remainder; break equal remainders by ascending recipient ID. Restore original sign. No money disappears and each recipient differs from exact proportional quota by less than one increment. Zero weight always yields zero. This approach is deterministic, not an optimization for fairness over repeated allocations; small changes in total or weights may change recipients' shares in unintuitive ways.

### Reconciliation contract

Expected and observed entries must have identical currency and scale; at least one entry is required. Delta is observed minus expected, not the reverse. Tolerance is a nonnegative explicit integer in minor units (default zero in the library). JSON commands reject duplicate keys, unknown fields and malformed values. JSON files or stdin use the schemas in examples. Outputs use integer minor values and a display string; JavaScript consumers must use a lossless JSON parser for amounts outside the safe integer range. Exit 0 for success, 1 for check mismatch, 2 for invalid input.

## Tests and limits

```sh
python -m unittest discover -s tests -v
```

The suite checks known ties, negative and zero amounts, settlement increments, mixed units, bounds, duplicate JSON keys, CLI behavior, 10,000 seeded decimal-oracle vectors and 3,000 conservation/permutation scenarios. All fixtures are synthetic. This is an initial Python implementation, not a Rust/WASM port or cross-language certification. A common future language-neutral vector corpus should be versioned separately after independent implementation; no compatibility with a particular payment provider or accounting system is claimed. The library doesn't decide legal rounding rules, perform FX, compute taxes, post ledgers or process payments.

Apache-2.0 licensed. See CONTRIBUTING and SECURITY.

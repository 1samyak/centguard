"""Read explicit decimal policies and report integer amounts in JSON."""
import argparse
import json
from pathlib import Path
import sys

from .core import Money, MoneyError, RoundMode, allocate, reconcile

MAX_INPUT = 2_000_000


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MoneyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load(path):
    with (Path(path).open("rb") if path != "-" else _stdin()) as stream:
        data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise MoneyError("input exceeds size limit")
    def reject_constant(value):
        raise MoneyError(f"invalid numeric constant: {value}")
    return json.loads(data, object_pairs_hook=_pairs, parse_constant=reject_constant)


class _stdin:
    def __enter__(self):
        return sys.stdin.buffer

    def __exit__(self, *_):
        pass


def _object(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise MoneyError(f"expected fields: {', '.join(keys)}")
    return value


def _money(value):
    _object(value, ("currency", "scale", "minor"))
    return Money(**value)


def _render(money):
    return {"currency": money.currency, "scale": money.scale, "minor": money.minor,
            "decimal": money.decimal()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rounding = sub.add_parser("round")
    rounding.add_argument("amount")
    rounding.add_argument("--currency", required=True)
    rounding.add_argument("--scale", required=True, type=int)
    rounding.add_argument("--mode", required=True, choices=list(RoundMode))
    rounding.add_argument("--increment", type=int, default=1)
    allocation = sub.add_parser("allocate")
    allocation.add_argument("input", help="JSON file or - for stdin")
    check = sub.add_parser("check")
    check.add_argument("input", help="JSON file or - for stdin")
    args = parser.parse_args(argv)
    try:
        mismatch = False
        if args.command == "round":
            result = _render(Money.rounded(args.currency, args.scale, args.amount,
                                           args.mode, args.increment))
        elif args.command == "allocate":
            obj = _object(_load(args.input), ("total", "weights", "increment"))
            result = {key: _render(value) for key, value in
                      allocate(_money(obj["total"]), obj["weights"], increment=obj["increment"]).items()}
        else:
            obj = _object(_load(args.input), ("expected", "entries", "tolerance_minor"))
            if not isinstance(obj["entries"], list):
                raise MoneyError("entries must be a list")
            result = reconcile(_money(obj["expected"]), [_money(x) for x in obj["entries"]],
                               obj["tolerance_minor"])
            mismatch = not result["matches"]
            result.update(observed=_render(result["observed"]), delta=_render(result["delta"]))
        print(json.dumps(result, sort_keys=True))
        return 1 if mismatch else 0
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        print(f"centguard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

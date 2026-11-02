"""Command line: techdeal <command>.

  validate-config      check the YAML assumptions and the precedents CSV
  snapshot             pull filings and prices into snapshot/ (needs network
                       and TECHDEAL_SEC_USER_AGENT)
  synthetic-snapshot   write the synthetic test snapshot to a folder
  build                workbook, recalculation, Excel/Python cross-check,
                       charts, facts and the IC memo from a snapshot
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import yaml

from techdeal import precedents, synthetic
from techdeal import snapshot as snap_mod
from techdeal.lbo.inputs import load_assumptions
from techdeal.settings import CONFIG_DIR, OUTPUT_DIR, SNAPSHOT_DIR


def cmd_validate(args) -> int:
    a, ma = load_assumptions(CONFIG_DIR)
    deals = precedents.load(CONFIG_DIR / "precedents.csv")
    universe = yaml.safe_load((CONFIG_DIR / "universe.yml").read_text(encoding="utf-8"))
    print(f"lbo.yml: {len(a.cases)} cases, TLB {a.tlb_multiple}x + notes {a.notes_multiple}x PF EBITDA, "
          f"premium {a.premium:.0%}")
    print(f"merger.yml: {ma.stock_pct:.0%} stock, synergies {ma.synergies:,.0f}m")
    print(f"universe.yml: target {universe['target']}, acquirer {universe['acquirer']}, {len(universe['comps'])} comps")
    print(f"precedents.csv: {len(deals)} deals, {deals['source_url'].str.startswith('https://').sum()} with https "
          f"sources, {deals['announced'].min()} to {deals['announced'].max()}")
    return 0


def cmd_snapshot(args) -> int:
    as_of = dt.date.fromisoformat(args.as_of) if args.as_of else None
    snap = snap_mod.take(Path(args.out), as_of=as_of, refresh=args.refresh)
    m = snap["manifest"]
    print(f"snapshot {m['as_of']}: {m['counts']['companies']} companies, {m['counts']['precedents']} precedents -> "
          f"{args.out}")
    for p in m["problems"]:
        print(f"  problem: {p}")
    return 0


def cmd_synthetic(args) -> int:
    snap = synthetic.snapshot()
    snap_mod.save(snap, Path(args.out))
    print(f"synthetic snapshot -> {args.out}")
    return 0


def cmd_build(args) -> int:
    from techdeal import build

    if args.synthetic:
        snap = synthetic.snapshot()
        out = Path(args.out) if args.out else OUTPUT_DIR / "synthetic"
    else:
        snap = snap_mod.load(Path(args.snapshot))
        out = Path(args.out) if args.out else OUTPUT_DIR
    result = build.run(snap, out, do_recalc=not args.no_recalc, engine=args.engine, make_memo=not args.no_memo)
    f = result.facts
    print(f"built {len(result.files)} files in {out}")
    for case in f["cases"].values():
        print(f"  {case['label']}: IRR {case['irr']:.2%}, MOIC {case['moic']:.2f}x")
    if result.verification is None:
        print("  cross-check not run (--no-recalc)")
        return 0
    print("  " + result.verification.summary().replace("\n", "\n  "))
    return 0 if result.verification.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="techdeal", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate-config").set_defaults(fn=cmd_validate)
    p = sub.add_parser("snapshot")
    p.add_argument("--as-of", help="YYYY-MM-DD: keep filings and prices up to this date (default: today)")
    p.add_argument("--refresh", action="store_true", help="ignore the download cache")
    p.add_argument("--out", default=str(SNAPSHOT_DIR))
    p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser("synthetic-snapshot")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_synthetic)
    p = sub.add_parser("build")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--snapshot", default=str(SNAPSHOT_DIR))
    src.add_argument("--synthetic", action="store_true", help="use the built-in synthetic data")
    p.add_argument("--out", help="output folder (default outputs/, or outputs/synthetic/)")
    p.add_argument("--no-recalc", action="store_true", help="skip recalculation and the cross-check")
    p.add_argument("--engine", default="auto", choices=["auto", "libreoffice", "excel"])
    p.add_argument("--no-memo", action="store_true")
    p.set_defaults(fn=cmd_build)
    args = parser.parse_args(argv)
    try:
        return args.fn(args)
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("TECHDEAL_DEBUG"):
            raise
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

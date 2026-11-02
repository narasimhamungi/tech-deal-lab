"""Data snapshot: everything the build needs, pulled once and saved as JSON
so every output can be rebuilt offline and audited later.

`take()` pulls, for the target, the acquirer and the comps, the latest
company facts from SEC EDGAR and a year of daily closes; for each precedent
it pulls the target's company facts and keeps only what was filed before
the announcement. `load()` reads a saved snapshot back.

Files: companies.json, prices.json, precedents.json, manifest.json (as-of
date, sources, problems, SHA-256 of each file).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Callable

import pandas as pd
import yaml

from techdeal import metrics, precedents
from techdeal.edgar import SecClient
from techdeal.prices import fetch_summary
from techdeal.settings import CONFIG_DIR

DATA_FILES = ("companies.json", "prices.json", "precedents.json")
SUFFIXES = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "holdings",
            "holding", "the", "group", "sa", "nv", "lp"}


class SnapshotError(RuntimeError):
    pass


def _tokens(name: str) -> set[str]:
    words = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split()
    return {w for w in words if w not in SUFFIXES}


def names_match(expected: str, entity_name: str | None) -> bool:
    a, b = _tokens(expected), _tokens(entity_name or "")
    return bool(a) and bool(b) and (a <= b or b <= a)


def _json_default(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    if isinstance(o, float) and pd.isna(o):
        return None
    raise TypeError(f"not JSON serialisable: {type(o)}")


def _clean(value):
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def take(out_dir: Path, as_of: dt.date | None = None, refresh: bool = False, config_dir: Path = CONFIG_DIR,
         client: SecClient | None = None, price_fetch: Callable = fetch_summary) -> dict:
    universe = yaml.safe_load((Path(config_dir) / "universe.yml").read_text(encoding="utf-8"))
    concepts = yaml.safe_load((Path(config_dir) / "xbrl_concepts.yml").read_text(encoding="utf-8"))
    deals = precedents.load(Path(config_dir) / "precedents.csv")
    client = client or SecClient(refresh=refresh)
    ciks = client.ticker_map()
    target, acquirer = universe["target"], universe["acquirer"]
    tickers = list(dict.fromkeys([target, acquirer] + [c for c in universe["comps"] if c != target]))
    companies, prices, problems = {}, {}, []
    for tk in tickers:
        cik = ciks.get(tk)
        try:
            if cik is None:
                raise SnapshotError("not in the SEC ticker map")
            facts = client.company_facts(cik)
            companies[tk] = metrics.company_record(tk, cik, facts, concepts, filed_by=as_of)
            prices[tk] = {k: _clean(v) for k, v in asdict(price_fetch(tk, as_of=as_of)).items()}
        except Exception as exc:  # noqa: BLE001  (a comp can fail without stopping the snapshot)
            if tk in (target, acquirer):
                raise SnapshotError(f"{tk}: {exc}") from exc
            problems.append(f"{tk}: {exc}")
            companies.pop(tk, None)
    deal_rows, records = [], {}
    for deal in deals.to_dict("records"):
        row = {k: _clean(v) for k, v in deal.items()}
        deal_rows.append(row)
        try:
            facts = client.company_facts(int(deal["target_cik"]))
            rec = metrics.company_record(deal["target_ticker"], int(deal["target_cik"]), facts, concepts,
                                         name=deal["target"], filed_by=precedents.cutoff(deal["announced"]))
            rec["entity_name"] = facts.get("entityName")
            if not names_match(deal["target"], facts.get("entityName")):
                problems.append(f"{deal['deal_id']}: CIK {deal['target_cik']} is '{facts.get('entityName')}', "
                                f"not '{deal['target']}'")
            records[deal["deal_id"]] = rec
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{deal['deal_id']}: {exc}")
    snap = {
        "universe": {"target": target, "acquirer": acquirer, "comps": [t for t in tickers if t != target]},
        "companies": companies, "prices": prices, "precedents": {"deals": deal_rows, "records": records},
        "manifest": {
            "as_of": (as_of or dt.date.today()).isoformat(),
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "synthetic": False,
            "sources": {"filings": "SEC EDGAR XBRL company facts (data.sec.gov/api/xbrl/companyfacts)",
                        "prices": sorted({p["source"] for p in prices.values()}),
                        "precedent_terms": "config/precedents.csv (announcement URLs per deal)"},
            "counts": {"companies": len(companies), "precedents": len(records)},
            "problems": problems,
        },
    }
    save(snap, out_dir)
    return snap


def save(snap: dict, out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"companies.json": snap["companies"], "prices.json": snap["prices"],
               "precedents.json": snap["precedents"]}
    digests = {}
    for name, data in payload.items():
        text = json.dumps(data, indent=1, sort_keys=True, default=_json_default)
        (out_dir / name).write_text(text, encoding="utf-8")
        digests[name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    manifest = dict(snap["manifest"], universe=snap["universe"], sha256=digests)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, default=_json_default), encoding="utf-8")


def load(snap_dir: Path, verify_hashes: bool = True) -> dict:
    snap_dir = Path(snap_dir)
    if not (snap_dir / "manifest.json").exists():
        raise SnapshotError(f"no snapshot in {snap_dir}: run `techdeal snapshot` first (or build --synthetic)")
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    data = {}
    for name in DATA_FILES:
        text = (snap_dir / name).read_text(encoding="utf-8")
        if verify_hashes and hashlib.sha256(text.encode("utf-8")).hexdigest() != manifest["sha256"][name]:
            raise SnapshotError(f"{name} does not match the manifest hash; re-run `techdeal snapshot`")
        data[name] = json.loads(text)
    return {"universe": manifest["universe"], "companies": data["companies.json"], "prices": data["prices.json"],
            "precedents": data["precedents.json"], "manifest": manifest}

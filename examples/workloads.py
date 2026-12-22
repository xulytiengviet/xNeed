"""Run four offline agents through the same host. All data and prices are fixtures."""
from __future__ import annotations

import base64
import json
import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from xneed.ledger import Ledger, Read
from xneed.protocol import profile
from xneed.x402 import match_offer

# Keep content and credentials on the host. Only short references enter messages.
CACHE = {"station-1": (97, "sample-a"), "station-2": (57, "sample-b")}
PROVIDER = {"station-2": "sample-c"}
QUERIES = {"query-1": "delta gauges", "query-2": "tidal archive"}
SOURCES = {
    "local_index": {"local-9": "Delta gauges updated daily"},
    "web_search": {"web-3": "Coastal tide stations"},
    "specialist_search": {"catalog-5": "Tidal archive for the delta"},
}
QUESTIONS = {"q-1": "how long are logs stored", "q-2": "how to regain access"}
PASSAGES = {
    "handbook-8": "Logs are stored for thirty days.",
    "handbook-9": "Reset your password from account settings.",
}
# Tiny precomputed vectors for a deterministic cosine retrieval example.
EMBEDDINGS = {"q-1": (1, 0), "q-2": (0, 1), "handbook-8": (1, .2), "handbook-9": (.1, 1)}
ROWS = {"row-1": {"id": 7, "lat": 10.2, "lon": 106.3},
        "row-2": {"id": 3, "lat": 10.1, "lon": 106.2}}
KNOWN_IDS = {3, 16}
CASES = {"paid-api": tuple(CACHE), "search": tuple(QUERIES),
         "rag": tuple(QUESTIONS), "data": tuple(ROWS)}


def tokens(text):
    return set(re.findall(r"\w+", text.casefold())) - {"how", "to", "are", "the", "for"}


def cosine(a, b):
    return sum(x*y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))


def station(read: Read):
    if read.tool == "fresh_cache":
        timestamp, sample = CACHE[read.input_ref]
        # Reference time and freshness limit in fixture minutes.
        return sample if 0 <= 100 - timestamp <= 5 else None
    # Simulate a PAYMENT-REQUIRED response. All identifiers are placeholders.
    url = "https://stations.example.invalid/read"
    offer = dict(scheme="exact", network="eip155:84532", asset="demo-asset",
                 amount="8", payTo="demo-payee", maxTimeoutSeconds=60, extra={})
    challenge = dict(x402Version=2, resource={"url": url}, accepts=[offer])
    header = base64.b64encode(json.dumps(challenge).encode()).decode()
    index = match_offer(header, resource=url, network="eip155:84532", asset="demo-asset",
                        pay_to="demo-payee", amount=read.price)
    if index is None:
        raise ValueError("Quote mismatch")
    return PROVIDER.get(read.input_ref)


def search(read: Read):
    terms = tokens(QUERIES[read.input_ref])
    return next((ref for ref, title in SOURCES[read.tool].items()
                 if terms and terms <= tokens(title)), None)


def retrieve(read: Read):
    query = QUESTIONS[read.input_ref]
    if read.tool == "exact_passage":
        return next((ref for ref, text in PASSAGES.items() if query in text.casefold()), None)
    if read.tool == "lexical_passages":
        terms = tokens(query)
        score, ref = max((len(terms & tokens(text)) / max(1, len(terms)), ref)
                         for ref, text in PASSAGES.items())
        return ref if score >= .65 else None
    score, ref = max((cosine(EMBEDDINGS[read.input_ref], EMBEDDINGS[ref]), ref)
                     for ref in PASSAGES)
    return ref if score >= .90 else None


def validate(read: Read):
    row = ROWS[read.input_ref]
    if read.tool == "valid_schema":
        passed = (type(row.get("id")) is int and
                  all(type(row.get(k)) in (float, int) and math.isfinite(row[k])
                      for k in ("lat", "lon")))
    elif read.tool == "unique_record":
        passed = type(row.get("id")) is int and row["id"] not in KNOWN_IDS
    else:
        lat, lon = row.get("lat"), row.get("lon")
        passed = (type(lat) in (float, int) and type(lon) in (float, int)
                  and -90 <= lat <= 90 and -180 <= lon <= 180)
    return read.input_ref if passed else None


ADAPTERS = {"paid-api": station, "search": search, "rag": retrieve, "data": validate}


def run_batch(cycles=1):
    """Dispatch two inputs per workload per cycle, then repeat every ID once."""
    reports = []
    with TemporaryDirectory() as folder:
        path = Path(folder) / "host.sqlite"
        with Ledger(path, scope="demo", unit="credit", limit=100*cycles) as ledger:
            for cycle in range(cycles):
                for name, inputs in CASES.items():
                    for ref in inputs:
                        req = profile(name, scope="demo", request_id=f"job-{cycle}-{ref}",
                                      input_ref=ref)
                        calls = []

                        def dispatch(read):
                            calls.append(read)
                            evidence = ADAPTERS[name](read)
                            return read.result(1 if evidence else -1,
                                               evidence or f"miss-{ref}-{read.step}")

                        registry = {t["id"]: dispatch for t in req["tools"]}
                        receipt = ledger.run(req, registry)
                        count = len(calls)
                        duplicate = ledger.run(req, registry)
                        if (receipt["status"] != "DONE" or not duplicate["replay"]
                                or duplicate["packet"] != receipt["packet"] or len(calls) != count):
                            raise RuntimeError("Unexpected receipt or duplicate dispatch")
                        reports.append(dict(profile=name, input_ref=ref,
                                            decision=receipt["packet"]["decision"],
                                            spent=receipt["packet"]["spent"], history=receipt["history"],
                                            paid_calls=sum(r.price > 0 for r in calls),
                                            replay_calls=len(calls)-count))
            balance = ledger.balance()
    return dict(jobs=len(reports), replays=len(reports),
                paid_calls=sum(row["paid_calls"] for row in reports),
                replay_calls=sum(row["replay_calls"] for row in reports),
                balance=balance, results=reports)


if __name__ == "__main__":
    report = run_batch()
    for item in report.pop("results"):
        trace = " > ".join(entry["tool"] for entry in item["history"])
        print(f'{item["profile"]:8} {item["input_ref"]:10} {item["decision"]:+d}'
              f'   {item["spent"]} credits   {trace}')
    print(json.dumps(report, indent=2))

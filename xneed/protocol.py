"""xNeed Protocol. Compile a policy once and replay only its certified path."""
from __future__ import annotations

import json
import re
from fractions import Fraction
from functools import lru_cache
from typing import Any

from . import MAX_TESTS, _same, guard, threshold

PROTOCOL = "xneed/0.3"
MAX_UNITS = 10**12
MAX_BYTES = 65_536
Record = dict[str, Any]
# ID, cost, nominal pass %, lower and upper conditional pass %. Illustrative.
_PROFILES = {
    "paid-api": (("fresh_cache", 0, 70, 50, 85), ("paid_lookup", 8, 95, 80, 99)),
    "search": (("local_index", 0, 65, 45, 80), ("web_search", 4, 25, 15, 35),
               ("specialist_search", 6, 80, 70, 95)),
    "rag": (("exact_passage", 0, 40, 20, 65), ("lexical_passages", 2, 70, 45, 85),
            ("vector_passages", 6, 75, 45, 90)),
    "data": (("valid_schema", 0, 90, 70, 98), ("unique_record", 1, 85, 65, 95),
             ("valid_domain", 3, 90, 70, 99)),
}
PROFILES = tuple(_PROFILES)
_FIELDS = ("protocol", "scope", "request_id", "input_ref", "unit", "profile", "revision")


def token(value: str) -> str:
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}", value):
        raise ValueError("Expected a short opaque identifier")
    return value


def units(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_UNITS:
        raise ValueError(f"Expected integer units between 0 and {MAX_UNITS}")
    return value


def _keys(obj: Any, *keys: str) -> None:
    if type(obj) is not dict or obj.keys() != set(keys):
        raise ValueError("Expected exactly these fields " + ", ".join(keys))


def _table(name: str) -> list[int]:
    n = len(_PROFILES[name])
    return list(threshold(n, n if name == "data" else 1))


def profile(name: str, *, scope: str, request_id: str, input_ref: str,
            budget: int | None = None, unit: str = "credit") -> Record:
    """Create a template. Hosts must pin their own costs and evidence policy."""
    if token(name) not in PROFILES:
        raise ValueError("Unknown profile")
    tools = [dict(id=i, price=c, pass_pct=p, bounds=[lo, hi])
             for i, c, p, lo, hi in _PROFILES[name]]
    cap = sum(t["price"] for t in tools) if budget is None else units(budget)
    return dict(protocol=PROTOCOL, scope=token(scope), request_id=token(request_id),
                input_ref=token(input_ref), unit=token(unit), profile=name,
                revision="example-1", tools=tools, budget=cap, table=_table(name))


def validate_request(request: Record) -> None:
    _keys(request, *_FIELDS, "budget", "tools", "table")
    if request["protocol"] != PROTOCOL:
        raise ValueError("Unsupported protocol")
    for field in _FIELDS[1:]:
        token(request[field])
    units(request["budget"])
    name, tools, table = request["profile"], request["tools"], request["table"]
    if type(tools) is not list or not 1 <= len(tools) <= MAX_TESTS:
        raise ValueError("Expected 1 to 9 tools")
    if (type(table) is not list or len(table) != 1 << len(tools)
            or any(type(bit) is not int or bit not in (0, 1) for bit in table)):
        raise ValueError("Invalid binary decision table")
    ids = []
    for tool in tools:
        _keys(tool, "id", "price", "pass_pct", "bounds")
        ids.append(token(tool["id"]))
        units(tool["price"])
        p, bounds = tool["pass_pct"], tool["bounds"]
        if (type(bounds) is not list or len(bounds) != 2 or type(p) is not int
                or not 1 <= p <= 99 or any(type(x) is not int for x in bounds)
                or not 0 <= bounds[0] <= p <= bounds[1] <= 100):
            raise ValueError("Invalid conditional probabilities")
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate tool ID")
    if name != "custom" and (name not in PROFILES or table != _table(name)
                             or ids != [row[0] for row in _PROFILES[name]]):
        raise ValueError("Unexpected tools or rule for this profile")


def observation(tool: str, value: int, evidence_ref: str) -> Record:
    if type(value) is not int or value not in (-1, 1):
        raise ValueError("Expected a conclusive binary reading")
    return dict(tool=token(tool), value=value, evidence_ref=token(evidence_ref))


@lru_cache(maxsize=64)
def _compile(table: tuple[int, ...], models: tuple[tuple[int, int, tuple[int, ...]], ...],
             budget: int) -> Record:
    # Cache only numerical models, never host identifiers or observations.
    prices, probs, bounds = zip(*models)
    chosen = guard(table, prices, probs, budget, bounds, free_reads=True)

    def annotate(node: Record) -> tuple[Fraction, int]:
        if "decision" in node:
            return Fraction(0), 0
        low, a = annotate(node["minus"])
        high, b = annotate(node["plus"])
        p = Fraction(probs[node["test"]], 100)
        expected = node["price"] + p * high + (1 - p) * low
        node.update(expected=str(expected), worst=node["price"] + max(a, b))
        return expected, node["worst"]

    if "tree" in chosen:
        annotate(chosen["tree"])
    return chosen


def decide(request: Record, history: list[Record] | None = None) -> Record:
    """The host supplies the same immutable request and an ordered evidence log."""
    validate_request(request)
    tools = request["tools"]
    if history is None:
        history = []
    if type(history) is not list or len(history) > len(tools):
        raise ValueError("Invalid history")
    models = tuple((t["price"], t["pass_pct"], tuple(t["bounds"])) for t in tools)
    solved = _compile(tuple(request["table"]), models, request["budget"])
    node = solved.get("tree", {})
    spent = 0
    for item in history:
        _keys(item, "tool", "value", "evidence_ref")
        observation(**item)
        if "test" not in node or tools[node["test"]]["id"] != item["tool"]:
            raise ValueError("History diverges from the selected policy")
        spent += node["price"]
        node = node["plus" if item["value"] == 1 else "minus"]
    result = {k: request[k] for k in _FIELDS}
    result.update(strategy=solved["choice"], step=len(history), spent=spent,
                  remaining=request["budget"] - spent)
    if solved["choice"] == "HOLD":
        return dict(result, status="HOLD", reason=solved["reason"])
    if "decision" in node:
        return dict(result, status="DONE", decision=node["decision"], worst=0, expected="0")
    return dict(result, status="ASK", tool=tools[node["test"]]["id"], price=node["price"],
                expected=node["expected"], worst=node["worst"], pair=list(node["pair"]),
                outcomes=[request["table"][i] for i in node["pair"]])


def handle(message: Record) -> Record:
    _keys(message, "request", "history")
    if type(message["history"]) is not list:
        raise ValueError("Expected an array of observations")
    return decide(**message)


def verify_decision(packet: object, request: Record, history: list[Record]) -> bool:
    return _same(packet, handle(dict(request=request, history=history)))


def read_json(data: bytes) -> Record:
    def unique(fields: list[tuple[str, Any]]) -> Record:
        obj = dict(fields)
        if len(obj) != len(fields):
            raise ValueError("Duplicate JSON field")
        return obj

    def invalid(_: str) -> None:
        raise ValueError("Expected finite JSON numbers")

    if len(data) > MAX_BYTES:
        raise ValueError("Request exceeds 64 KiB")
    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=invalid)
    if type(value) is not dict:
        raise ValueError("Expected a JSON object")
    return value

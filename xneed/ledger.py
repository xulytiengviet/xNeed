"""Durable, single-host reservations and replay for trusted read-only handlers."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .protocol import Record, decide, observation, token, units, validate_request


class Conflict(ValueError):
    """A different request, unit, limit or pending operation owns this key."""


@dataclass(frozen=True)
class Read:
    scope: str
    request_id: str
    input_ref: str
    tool: str
    unit: str
    price: int
    step: int

    def result(self, value: int, evidence_ref: str) -> Record:
        return observation(self.tool, value, evidence_ref)


def _encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Ledger:
    """One connection per worker. Keep this object and its file on the host."""

    def __init__(self, path: str | Path, *, scope: str, unit: str, limit: int):
        self.scope, self.unit, self.limit = token(scope), token(unit), units(limit)
        self._db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self._db.row_factory = sqlite3.Row
        try:
            with self._write() as db:
                db.execute("""CREATE TABLE IF NOT EXISTS xn_buckets (
                    scope TEXT PRIMARY KEY, unit TEXT NOT NULL, cap INTEGER NOT NULL,
                    spent INTEGER NOT NULL DEFAULT 0, held INTEGER NOT NULL DEFAULT 0,
                    CHECK (spent >= 0 AND held >= 0 AND spent + held <= cap))""")
                db.execute("""CREATE TABLE IF NOT EXISTS xn_work (
                    scope TEXT NOT NULL, rid TEXT NOT NULL, request TEXT NOT NULL,
                    history TEXT NOT NULL DEFAULT '[]', pending TEXT,
                    held INTEGER NOT NULL DEFAULT 0 CHECK (held >= 0),
                    PRIMARY KEY (scope, rid))""")
                db.execute("INSERT OR IGNORE INTO xn_buckets (scope,unit,cap) VALUES (?,?,?)",
                           (self.scope, self.unit, self.limit))
                current = self.balance()
                if (current["unit"], current["limit"]) != (unit, limit):
                    raise Conflict("Scope is already bound to a unit and limit")
        except BaseException:
            self.close()
            raise

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._db.close()

    def balance(self) -> Record:
        row = self._db.execute("SELECT * FROM xn_buckets WHERE scope=?", (self.scope,)).fetchone()
        return dict(scope=self.scope, unit=row["unit"], limit=row["cap"], spent=row["spent"],
                    reserved=row["held"], available=row["cap"] - row["spent"] - row["held"])

    def _bind(self, request: Record) -> str:
        validate_request(request)
        if request["scope"] != self.scope or request["unit"] != self.unit:
            raise Conflict("Wrong ledger scope or price unit")
        return _encode(request)

    def _load(self, rid: str, encoded: str) -> sqlite3.Row | None:
        row = self._db.execute("SELECT * FROM xn_work WHERE scope=? AND rid=?",
                               (self.scope, rid)).fetchone()
        if row and row["request"] != encoded:
            raise Conflict("Request ID already bound to a different input or policy")
        return row

    def _reserve(self, request: Record, encoded: str, handlers: Mapping[str, Callable[[Read], Record]],
                 first: bool) -> Record:
        rid = request["request_id"]
        with self._write() as db:
            row = self._load(rid, encoded)
            history = json.loads(row["history"]) if row else []
            packet = decide(request, history)
            receipt = dict(status=packet["status"], packet=packet, history=history,
                           replay=False, reserved=row["held"] if row else 0)
            if packet["status"] == "HOLD":
                return dict(receipt, reason=packet["reason"])
            if packet["status"] == "DONE":
                if not row:
                    db.execute("INSERT INTO xn_work (scope,rid,request) VALUES (?,?,?)",
                               (self.scope, rid, encoded))
                return dict(receipt, replay=first and bool(row))
            if row and row["pending"] is not None:
                return dict(receipt, status="HOLD", reason="awaiting_reconciliation")
            tool, bound = packet["tool"], packet["worst"]
            if not callable(handlers.get(tool)):
                return dict(receipt, status="HOLD", reason="unregistered_tool")
            if row:
                if row["held"] != bound:
                    raise Conflict("Reserved cost no longer matches the policy")
                db.execute("UPDATE xn_work SET pending=? WHERE scope=? AND rid=?",
                           (tool, self.scope, rid))
            else:
                if bound > self.balance()["available"]:
                    return dict(receipt, status="HOLD", reason="scope_budget")
                db.execute("UPDATE xn_buckets SET held=held+? WHERE scope=?", (bound, self.scope))
                db.execute("""INSERT INTO xn_work (scope,rid,request,pending,held)
                              VALUES (?,?,?,?,?)""", (self.scope, rid, encoded, tool, bound))
            return dict(receipt, reserved=bound)

    def reconcile(self, request: Record, result: Record) -> Record:
        """Commit a host-verified outcome for the pending read at its fixed price."""
        encoded = self._bind(request)
        req = json.loads(encoded)
        rid = req["request_id"]
        if type(result) is not dict or result.keys() != {"tool", "value", "evidence_ref"}:
            raise ValueError("Expected a complete observation")
        result = observation(**result)
        with self._write() as db:
            row = self._load(rid, encoded)
            if row is None or row["pending"] != result["tool"]:
                raise Conflict("No matching pending read")
            history = json.loads(row["history"])
            current = decide(req, history)
            history.append(result)
            following = decide(req, history)
            release = row["held"] - following["worst"]
            if release < current["price"] or row["held"] != current["worst"]:
                raise Conflict("Invalid reservation transition")
            db.execute("UPDATE xn_buckets SET spent=spent+?,held=held-? WHERE scope=?",
                       (current["price"], release, self.scope))
            db.execute("""UPDATE xn_work SET history=?,pending=NULL,held=?
                          WHERE scope=? AND rid=?""",
                       (_encode(history), following["worst"], self.scope, rid))
            return following

    def run(self, request: Record, handlers: Mapping[str, Callable[[Read], Record]]) -> Record:
        """Reserve before dispatch. A crash or ambiguous response keeps the hold."""
        encoded = self._bind(request)
        req, registry = json.loads(encoded), dict(handlers)
        # Compile before taking a database write lock.
        decide(req)
        first = True
        while True:
            receipt = self._reserve(req, encoded, registry, first)
            if receipt["status"] != "ASK":
                return receipt
            first = False
            packet = receipt["packet"]
            read = Read(self.scope, req["request_id"], req["input_ref"], packet["tool"],
                        self.unit, packet["price"], packet["step"])
            # No SQLite transaction spans IO. Never retry unresolved calls.
            try:
                result = registry[read.tool](read)
            except Exception:
                return dict(receipt, status="HOLD", reason="awaiting_reconciliation")
            if type(result) is not dict or result.get("tool") != read.tool:
                return dict(receipt, status="HOLD", reason="awaiting_reconciliation")
            try:
                self.reconcile(req, result)
            except Conflict:
                raise
            except (TypeError, ValueError):
                return dict(receipt, status="HOLD", reason="awaiting_reconciliation")

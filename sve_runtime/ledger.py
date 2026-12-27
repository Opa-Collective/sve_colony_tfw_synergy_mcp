"""Durable reservations and task bindings, transactional across HTTP threads."""
from __future__ import annotations
import contextlib
import datetime as dt
import json
import math
import sqlite3
import uuid
from pathlib import Path


class BudgetError(RuntimeError):
    pass


class Ledger:
    def __init__(self, path, policy):
        self.path = str(path)
        self.policy = policy
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS calls (
                id TEXT PRIMARY KEY, task_id TEXT NOT NULL, scope TEXT NOT NULL,
                model TEXT NOT NULL, day TEXT NOT NULL, month TEXT NOT NULL,
                reserved REAL NOT NULL, charged REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL, usage TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
              );
              CREATE INDEX IF NOT EXISTS calls_day ON calls(day);
              CREATE INDEX IF NOT EXISTS calls_task ON calls(task_id);
              CREATE TABLE IF NOT EXISTS bindings (
                scope TEXT PRIMARY KEY, task_id TEXT NOT NULL, cap REAL NOT NULL, data_class TEXT NOT NULL
              );
              CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL,
                result TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
              );
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        return contextlib.closing(db)

    def bind(self, scope, task, cap, data_class):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT task_id FROM bindings WHERE scope=?", (scope,)).fetchone()
            if old and old[0] != task:
                raise BudgetError("Inference scope already in use")
            db.execute("INSERT OR REPLACE INTO bindings VALUES(?,?,?,?)", (scope, task, cap, data_class))
            db.commit()

    def unbind(self, scope, task):
        with self.connect() as db:
            db.execute("DELETE FROM bindings WHERE scope=? AND task_id=?", (scope, task))
            db.commit()

    def binding(self, scope):
        with self.connect() as db:
            r = db.execute("SELECT * FROM bindings WHERE scope=?", (scope,)).fetchone()
            return dict(r) if r else None

    def reserve(self, *, task, scope, model, amount, cap=None):
        if not math.isfinite(amount) or amount < 0:
            raise BudgetError("Invalid budget reservation")
        p = self.policy
        cap = min(float(cap or p["default_task_usd"]), p["default_task_usd"] if cap is None else float(cap))
        now = dt.datetime.now(dt.timezone.utc)
        day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if amount > p["max_call_usd"]:
                raise BudgetError("Per-call reservation exceeds limit")
            inflight = db.execute("SELECT count(*) FROM calls WHERE status='reserved'").fetchone()[0]
            if inflight >= p["max_inflight"]:
                raise BudgetError("Too many inflight reservations")
            count = db.execute("SELECT count(*) FROM calls WHERE task_id=?", (task,)).fetchone()[0]
            if count >= p["max_calls_per_task"]:
                raise BudgetError("Task call limit reached")
            for field, value, limit in (("day", day, p["daily_usd"]), ("month", month, p["monthly_usd"]), ("task_id", task, cap)):
                spent = db.execute(f"SELECT coalesce(sum(CASE WHEN status='reserved' THEN reserved ELSE charged END),0) FROM calls WHERE {field}=?", (value,)).fetchone()[0]
                if spent + amount > limit + 1e-10:
                    raise BudgetError(f"{field} budget exhausted")
            id_ = str(uuid.uuid4())
            db.execute("INSERT INTO calls(id,task_id,scope,model,day,month,reserved,status,created_at) VALUES(?,?,?,?,?,?,?,'reserved',?)", (id_, task, scope, model, day, month, amount, now.isoformat()))
            db.commit()
            return id_

    def settle(self, id_, cost=None, usage=None, *, rejected=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM calls WHERE id=?", (id_,)).fetchone()
            if not row or row["status"] != "reserved":
                raise BudgetError("Reservation absent or already settled")
            charged = 0.0 if rejected else (row["reserved"] if cost is None else cost)
            if not math.isfinite(charged) or charged < 0:
                charged = row["reserved"]
            db.execute("UPDATE calls SET status=?,charged=?,usage=? WHERE id=?", ("rejected" if rejected else "charged", charged, json.dumps(usage or {}), id_))
            db.commit()

    def recover(self):
        """Uncertain charges remain charged; interrupted tools are not auto-replayed."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE calls SET status='unknown',charged=reserved WHERE status='reserved'")
            db.execute("UPDATE jobs SET status='interrupted',result=? WHERE status='running'", (json.dumps({"error": "Interrupted on restart; inspect artifacts before a new heartbeat"}),))
            db.execute("DELETE FROM bindings")
            db.commit()

    def summary(self):
        with self.connect() as db:
            totals = db.execute("SELECT month,model,status,count(*) AS calls,sum(charged) AS charged_usd,sum(CASE WHEN status='reserved' THEN reserved ELSE 0 END) AS reserved_usd FROM calls GROUP BY month,model,status").fetchall()
            jobs = db.execute("SELECT status,count(*) AS jobs FROM jobs GROUP BY status").fetchall()
            return {"cost_basis": "operator_coefficients_not_invoice", "calls": [dict(r) for r in totals], "jobs": [dict(r) for r in jobs]}

    def task_costs(self, task):
        with self.connect() as db:
            rows = db.execute("SELECT model,charged,usage FROM calls WHERE task_id=? AND status!='rejected'", (task,)).fetchall()
        grouped = {}
        for row in rows:
            entry = grouped.setdefault(row["model"], {"model": row["model"], "cost_usd": 0, "input_tokens": 0, "output_tokens": 0})
            entry["cost_usd"] += row["charged"]
            usage = json.loads(row["usage"])
            entry["input_tokens"] += max(0, int(usage.get("prompt_tokens", 0)))
            entry["output_tokens"] += max(0, int(usage.get("completion_tokens", 0)))
        return list(grouped.values())

    def submit(self, id_, payload):
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT payload FROM jobs WHERE id=?", (id_,)).fetchone()
            if r and r[0] != serialized:
                raise ValueError("Idempotency conflict for heartbeat runId")
            if not r:
                db.execute("INSERT INTO jobs(id,payload,status,created_at) VALUES(?,?,'queued',?)", (id_, serialized, dt.datetime.now(dt.timezone.utc).isoformat()))
            db.commit()
        return self.job(id_)

    def job(self, id_):
        with self.connect() as db:
            r = db.execute("SELECT * FROM jobs WHERE id=?", (id_,)).fetchone()
            if not r:
                return None
            x = dict(r)
            x["payload"], x["result"] = json.loads(x["payload"]), json.loads(x["result"])
            return x

    def claim_job(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not r:
                db.rollback()
                return None
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (r["id"],))
            db.commit()
            return self.job(r["id"])

    def finish_job(self, id_, status, result):
        with self.connect() as db:
            db.execute("UPDATE jobs SET status=?,result=? WHERE id=? AND status='running'", (status, json.dumps(result), id_))
            db.commit()

# -*- coding: utf-8 -*-
"""SQLite-хранилище заявок, платежей и состояний диалогов Tanitsu Studio."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import catalog

ORDER_BASE = 1000
MSK = timezone(timedelta(hours=3))

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL DEFAULT '',
    package TEXT NOT NULL,
    addons TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL,
    deadline TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    paid_stars INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    stars INTEGER NOT NULL,
    charge_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    user_id INTEGER PRIMARY KEY,
    state TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_no);
"""

EDITABLE_ORDER_FIELDS = {"status", "paid_stars", "notes", "deadline", "contact"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fmt_dt(iso: str) -> str:
    """ISO UTC -> '17.12 21:40' по Москве."""
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(MSK).strftime("%d.%m %H:%M")
    except Exception:
        return iso or "—"


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            if path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # ---------------- заказы ----------------

    def create_order(
        self,
        user_id: int,
        username: str,
        full_name: str,
        package: str,
        addons: list[str] | None,
        description: str,
        deadline: str = "",
        contact: str = "",
    ) -> int:
        now = utc_now_iso()
        wanted = set(addons or ())
        addons_str = "_".join(a for a in catalog.ADDON_ORDER if a in wanted)
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO orders (user_id, username, full_name, package, addons, description,
                                       deadline, contact, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)""",
                (user_id, username or "", full_name or "", package, addons_str, description,
                 deadline or "", contact or "", now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid) + ORDER_BASE

    def _row_to_order(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        d["no"] = d["id"] + ORDER_BASE
        d["addons"] = [a for a in d["addons"].split("_") if a] if d.get("addons") else []
        return d

    def get_order(self, no: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM orders WHERE id = ?", (int(no) - ORDER_BASE,)).fetchone()
        return self._row_to_order(row) if row else None

    def update_order(self, no: int, **fields: Any) -> bool:
        clean = {k: v for k, v in fields.items() if k in EDITABLE_ORDER_FIELDS}
        if not clean:
            return False
        clean["updated_at"] = utc_now_iso()
        sets = ", ".join(f"{k} = ?" for k in clean)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE orders SET {sets} WHERE id = ?", (*clean.values(), int(no) - ORDER_BASE)
            )
            self._conn.commit()
        return cur.rowcount > 0

    def set_status(self, no: int, status: str) -> bool:
        return self.update_order(no, status=status)

    def add_note(self, no: int, text: str) -> bool:
        order = self.get_order(no)
        if not order:
            return False
        notes = (order["notes"] + "\n" if order["notes"] else "") + f"[{fmt_dt(utc_now_iso())}] {text}"
        return self.update_order(no, notes=notes)

    def list_orders(self, limit: int = 15, statuses: list[str] | None = None) -> list[dict]:
        q = "SELECT * FROM orders"
        params: list[Any] = []
        if statuses:
            q += " WHERE status IN (%s)" % ",".join("?" for _ in statuses)
            params.extend(statuses)
        q += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [self._row_to_order(r) for r in rows]

    def user_orders(self, user_id: int, limit: int = 5) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, int(limit))
            ).fetchall()
        return [self._row_to_order(r) for r in rows]

    def latest_active_order(self, user_id: int) -> dict | None:
        active = sorted(catalog.ACTIVE_STATUSES)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM orders WHERE user_id = ? AND status IN (%s) ORDER BY id DESC LIMIT 1"
                % ",".join("?" for _ in active),
                (user_id, *active),
            ).fetchone()
        return self._row_to_order(row) if row else None

    # ---------------- платежи ----------------

    def add_payment(self, order_no: int, user_id: int, stars: int, charge_id: str) -> bool:
        """Идемпотентно записывает платёж. False — если такой charge_id уже был."""
        now = utc_now_iso()
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO payments (order_no, user_id, stars, charge_id, created_at) VALUES (?, ?, ?, ?, ?)",
                    (int(order_no), int(user_id), int(stars), charge_id, now),
                )
            except sqlite3.IntegrityError:
                return False
            self._conn.execute(
                "UPDATE orders SET paid_stars = paid_stars + ?, updated_at = ? WHERE id = ?",
                (int(stars), now, int(order_no) - ORDER_BASE),
            )
            self._conn.commit()
        return True

    def payment_exists(self, charge_id: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM payments WHERE charge_id = ?", (charge_id,)).fetchone()
        return row is not None

    # ---------------- сессии ----------------

    def get_session(self, user_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT state, data FROM sessions WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["data"] or "{}")
        except Exception:
            data = {}
        return {"state": row["state"], "data": data}

    def set_session(self, user_id: int, state: str, data: dict | None = None) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO sessions (user_id, state, data, updated_at) VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET state = excluded.state, data = excluded.data,
                                                       updated_at = excluded.updated_at""",
                (user_id, state, json.dumps(data or {}, ensure_ascii=False), utc_now_iso()),
            )
            self._conn.commit()

    def clear_session(self, user_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self._conn.commit()

    # ---------------- статистика ----------------

    def stats(self) -> dict:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
            rows = self._conn.execute("SELECT status, COUNT(*) AS c FROM orders GROUP BY status").fetchall()
            paid = self._conn.execute("SELECT COALESCE(SUM(stars), 0) AS s, COUNT(*) AS c FROM payments").fetchone()
        return {
            "total": total,
            "by_status": {r["status"]: r["c"] for r in rows},
            "paid_stars": int(paid["s"]),
            "payments": int(paid["c"]),
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()

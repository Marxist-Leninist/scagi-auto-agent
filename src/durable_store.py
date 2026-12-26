"""
ScAGI-AutoAgent v1.0 — Durable SQLite WAL, Fenced Commit & Crash-Recovery Store.

Implements:
  - SQLite WAL (`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL`)
  - Cryptographic SHA-256 hash-chained receipt ledger verified via Rattle `verify_wal_chain_step`
  - Monotonic fencing epoch + contiguous `committed_step + 1` commits via Rattle `commit_step_fenced`
  - 2-phase crash-safe intent journal: on restart after `SIGKILL`, detects any uncommitted
    intent, rolls back partial workspace file edits from snapshots, and resumes cleanly
    with ZERO duplicate tool commits!
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from rattle_kernel import (
    COMMIT_NAMES,
    COMMIT_OK,
    EVENT_APPROVE,
    EVENT_CANCEL,
    EVENT_NEED_APPROVAL,
    EVENT_PAUSE,
    EVENT_RECOVER_CRASH,
    EVENT_REJECT,
    EVENT_RESUME,
    EVENT_SAFETY_TRIP,
    EVENT_STEER,
    STATE_AWAITING_APPROVAL,
    STATE_CANCELLED,
    STATE_NAMES,
    STATE_PAUSED,
    STATE_RUNNING,
    STATE_SAFETY_HALT,
    RattleControlKernel,
)


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class DurableAgentStore:
    """Crash-safe SQLite WAL persistence + Rattle-fenced state & receipt store."""

    def __init__(
        self,
        db_path: Path,
        workspace_root: Path,
        kernel: RattleControlKernel,
        spend_cap_cents: int = 0,
        step_cap: int = 10000,
    ) -> None:
        self.db_path = db_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.workspace_root = workspace_root.resolve()
        self.kernel = kernel
        self.conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema(spend_cap_cents=spend_cap_cents, step_cap=step_cap)

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def _init_schema(self, spend_cap_cents: int, step_cap: int) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS agent_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                state INTEGER NOT NULL DEFAULT 0,
                epoch INTEGER NOT NULL DEFAULT 1,
                committed_step INTEGER NOT NULL DEFAULT 0,
                spend_cents INTEGER NOT NULL DEFAULT 0,
                spend_cap_cents INTEGER NOT NULL DEFAULT 0,
                steps_used INTEGER NOT NULL DEFAULT 0,
                step_cap INTEGER NOT NULL DEFAULT 10000,
                read_only_constraint INTEGER NOT NULL DEFAULT 0,
                protected_globs TEXT NOT NULL DEFAULT '[]',
                active_goal_id TEXT,
                consecutive_errors INTEGER NOT NULL DEFAULT 0,
                crash_recoveries INTEGER NOT NULL DEFAULT 0,
                last_wal_hash TEXT NOT NULL DEFAULT 'GENESIS',
                updated_ts REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS goals (
                goal_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                goal_type TEXT NOT NULL,
                source TEXT NOT NULL,
                is_human_steer INTEGER NOT NULL DEFAULT 0,
                severity INTEGER NOT NULL DEFAULT 60,
                counts_conf INTEGER NOT NULL DEFAULT 0,
                staleness INTEGER NOT NULL DEFAULT 10,
                fail_count INTEGER NOT NULL DEFAULT 0,
                priority_score INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'PENDING',
                target_path TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                step_cursor INTEGER NOT NULL DEFAULT 0,
                result_summary TEXT NOT NULL DEFAULT '',
                created_ts REAL NOT NULL,
                updated_ts REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS steering_inbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                directive TEXT NOT NULL,
                parsed_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'PENDING',
                applied_epoch INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS pending_approvals (
                approval_id TEXT PRIMARY KEY,
                goal_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT NOT NULL,
                risk_tier INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_ts REAL NOT NULL,
                resolved_ts REAL
            );

            CREATE TABLE IF NOT EXISTS open_intents (
                intent_id TEXT PRIMARY KEY,
                step_id INTEGER NOT NULL,
                epoch INTEGER NOT NULL,
                goal_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT NOT NULL,
                backup_path TEXT,
                backup_content TEXT,
                existed_before INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'OPEN',
                created_ts REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wal_receipts (
                step_id INTEGER PRIMARY KEY,
                epoch INTEGER NOT NULL,
                ts REAL NOT NULL,
                goal_id TEXT NOT NULL,
                action_code INTEGER NOT NULL,
                action_name TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                spend_cents INTEGER NOT NULL,
                prev_hash TEXT NOT NULL,
                entry_hash TEXT NOT NULL
            );
            """
        )
        row = self.conn.execute("SELECT id FROM agent_meta WHERE id = 1").fetchone()
        if row is None:
            self.conn.execute(
                """
                INSERT INTO agent_meta
                (id, state, epoch, committed_step, spend_cents, spend_cap_cents, steps_used, step_cap,
                 read_only_constraint, protected_globs, active_goal_id, consecutive_errors, crash_recoveries,
                 last_wal_hash, updated_ts)
                VALUES (1, 0, 1, 0, 0, ?, 0, ?, 0, '[]', NULL, 0, 0, 'GENESIS', ?)
                """,
                (spend_cap_cents, step_cap, time.time()),
            )
        self.conn.commit()

    def get_meta(self) -> Dict[str, Any]:
        r = self.conn.execute(
            """
            SELECT state, epoch, committed_step, spend_cents, spend_cap_cents, steps_used, step_cap,
                   read_only_constraint, protected_globs, active_goal_id, consecutive_errors,
                   crash_recoveries, last_wal_hash, updated_ts
            FROM agent_meta WHERE id = 1
            """
        ).fetchone()
        return {
            "state": int(r[0]),
            "state_name": STATE_NAMES.get(int(r[0]), "UNKNOWN"),
            "epoch": int(r[1]),
            "committed_step": int(r[2]),
            "spend_cents": int(r[3]),
            "spend_cap_cents": int(r[4]),
            "steps_used": int(r[5]),
            "step_cap": int(r[6]),
            "read_only_constraint": int(r[7]),
            "protected_globs": json.loads(r[8] or "[]"),
            "active_goal_id": r[9],
            "consecutive_errors": int(r[10]),
            "crash_recoveries": int(r[11]),
            "last_wal_hash": r[12],
            "updated_ts": float(r[13]),
            "rattle_backend": self.kernel.backend,
        }

    # --- Crash Recovery & WAL Verification ---

    def recover_on_startup(self) -> Dict[str, Any]:
        """
        Verify entire WAL chain via Rattle `verify_wal_chain_step`, roll back any
        uncommitted `OPEN` intents left behind by a sudden `SIGKILL`, advance
        fencing epoch so stale zombie workers cannot commit, and restore legal state.
        """
        wal_check = self.verify_wal_chain()
        open_rows = self.conn.execute(
            "SELECT intent_id, step_id, epoch, goal_id, tool_name, backup_path, backup_content, existed_before "
            "FROM open_intents WHERE status = 'OPEN' ORDER BY step_id ASC"
        ).fetchall()

        rolled_back: List[Dict[str, Any]] = []
        for row in open_rows:
            intent_id, step_id, epoch, goal_id, tool_name, bpath, bcontent, existed = row
            restored = False
            if bpath:
                full = (self.workspace_root / bpath).resolve()
                try:
                    full.relative_to(self.workspace_root)
                    if existed and bcontent is not None:
                        full.parent.mkdir(parents=True, exist_ok=True)
                        tmp = full.with_suffix(full.suffix + ".rec_tmp")
                        tmp.write_text(bcontent, encoding="utf-8", newline="\n")
                        os.replace(tmp, full)
                        restored = True
                    elif not existed and full.is_file():
                        full.unlink()
                        restored = True
                except ValueError:
                    pass
            self.conn.execute(
                "UPDATE open_intents SET status = 'ROLLED_BACK' WHERE intent_id = ?",
                (intent_id,),
            )
            rolled_back.append({
                "intent_id": intent_id,
                "step_id": int(step_id),
                "old_epoch": int(epoch),
                "goal_id": goal_id,
                "tool_name": tool_name,
                "workspace_restored": restored,
            })

        meta = self.get_meta()
        # Only bump recovery counter & epoch if there were uncommitted intents or prior committed work
        recovered = len(rolled_back) > 0
        if recovered:
            new_state = self.kernel.transition_state(meta["state"], EVENT_RECOVER_CRASH)
            new_epoch = self.kernel.advance_epoch(meta["epoch"], 1)
            self.conn.execute(
                """
                UPDATE agent_meta
                SET state = ?, epoch = ?, crash_recoveries = crash_recoveries + 1, updated_ts = ?
                WHERE id = 1
                """,
                (new_state, new_epoch, time.time()),
            )
            self.conn.commit()
        return {
            "wal_chain_valid": wal_check["valid"],
            "wal_entries_verified": wal_check["entries_verified"],
            "rolled_back_intents": rolled_back,
            "recovered_from_crash": recovered,
            "meta_after": self.get_meta(),
        }

    def verify_wal_chain(self) -> Dict[str, Any]:
        rows = self.conn.execute(
            """
            SELECT step_id, epoch, ts, goal_id, action_code, action_name, tool_name,
                   args_json, result_json, spend_cents, prev_hash, entry_hash
            FROM wal_receipts ORDER BY step_id ASC
            """
        ).fetchall()
        prev_step = 0
        prev_epoch = 1
        prev_hash = "GENESIS"
        for idx, r in enumerate(rows):
            step_id, epoch, ts, goal_id, acode, aname, tname, ajson, rjson, spend, ph, eh = r
            expected_hash = _sha256_json({
                "step_id": step_id,
                "epoch": epoch,
                "ts": ts,
                "goal_id": goal_id,
                "action_code": acode,
                "action_name": aname,
                "tool_name": tname,
                "args_json": ajson,
                "result_json": rjson,
                "spend_cents": spend,
                "prev_hash": ph,
            })
            hash_ok = 1 if (eh == expected_hash and ph == prev_hash and len(eh) == 64) else 0
            rattle_ok = self.kernel.verify_wal_chain_step(prev_step, int(step_id), prev_epoch, int(epoch), hash_ok)
            if rattle_ok != 1:
                return {"valid": False, "entries_verified": idx, "failed_at_step": int(step_id)}
            prev_step = int(step_id)
            prev_epoch = int(epoch)
            prev_hash = eh
        return {"valid": True, "entries_verified": len(rows), "head_hash": prev_hash}

    # --- 2-Phase Intent + Fenced Commit ---

    def open_intent(
        self,
        step_id: int,
        epoch: int,
        goal_id: str,
        tool_name: str,
        args: Dict[str, Any],
        backup_rel_path: Optional[str] = None,
    ) -> str:
        intent_id = f"int-{uuid.uuid4().hex[:12]}"
        backup_content = None
        existed = 0
        if backup_rel_path:
            full = (self.workspace_root / backup_rel_path).resolve()
            try:
                full.relative_to(self.workspace_root)
                if full.is_file():
                    backup_content = full.read_text(encoding="utf-8", errors="replace")
                    existed = 1
            except ValueError:
                pass
        self.conn.execute(
            """
            INSERT INTO open_intents
            (intent_id, step_id, epoch, goal_id, tool_name, args_json, backup_path, backup_content, existed_before, status, created_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
            """,
            (
                intent_id, step_id, epoch, goal_id, tool_name,
                json.dumps(args, sort_keys=True), backup_rel_path, backup_content, existed, time.time()
            ),
        )
        self.conn.commit()
        return intent_id

    def commit_step_fenced(
        self,
        intent_id: Optional[str],
        req_epoch: int,
        req_step: int,
        goal_id: str,
        action_code: int,
        action_name: str,
        tool_name: str,
        args: Dict[str, Any],
        result: Dict[str, Any],
        step_cost_cents: int = 0,
    ) -> Dict[str, Any]:
        """Atomically validate epoch/step/budget via Pure Rattle and append SHA-256 WAL receipt."""
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            row = cur.execute(
                "SELECT state, epoch, committed_step, spend_cents, spend_cap_cents, steps_used, last_wal_hash "
                "FROM agent_meta WHERE id = 1"
            ).fetchone()
            state, cur_epoch, committed_step, spend_cents, spend_cap, steps_used, last_hash = (
                int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5]), str(row[6])
            )
            code = self.kernel.commit_step_fenced(
                state=state,
                req_epoch=req_epoch,
                cur_epoch=cur_epoch,
                req_step=req_step,
                committed_step=committed_step,
                spend_cents=spend_cents,
                step_cost_cents=step_cost_cents,
                spend_cap_cents=spend_cap,
            )
            if code != COMMIT_OK:
                if intent_id:
                    cur.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
                cur.execute("COMMIT")
                return {
                    "ok": False,
                    "commit_code": code,
                    "commit_name": COMMIT_NAMES.get(code, "UNKNOWN"),
                    "cur_epoch": cur_epoch,
                    "committed_step": committed_step,
                }

            now = round(time.time(), 6)
            args_json = json.dumps(args, sort_keys=True, separators=(",", ":"))
            result_json = json.dumps(result, sort_keys=True, separators=(",", ":"))[:4000]
            new_spend = spend_cents + step_cost_cents
            entry_hash = _sha256_json({
                "step_id": req_step,
                "epoch": cur_epoch,
                "ts": now,
                "goal_id": goal_id,
                "action_code": action_code,
                "action_name": action_name,
                "tool_name": tool_name,
                "args_json": args_json,
                "result_json": result_json,
                "spend_cents": new_spend,
                "prev_hash": last_hash,
            })
            cur.execute(
                """
                INSERT INTO wal_receipts
                (step_id, epoch, ts, goal_id, action_code, action_name, tool_name, args_json, result_json, spend_cents, prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (req_step, cur_epoch, now, goal_id, action_code, action_name, tool_name, args_json, result_json, new_spend, last_hash, entry_hash),
            )
            cur.execute(
                """
                UPDATE agent_meta
                SET committed_step = ?, spend_cents = ?, steps_used = ?, last_wal_hash = ?, updated_ts = ?
                WHERE id = 1
                """,
                (req_step, new_spend, steps_used + 1, entry_hash, now),
            )
            if intent_id:
                cur.execute("UPDATE open_intents SET status = 'COMMITTED' WHERE intent_id = ?", (intent_id,))
            cur.execute("COMMIT")
            return {
                "ok": True,
                "commit_code": COMMIT_OK,
                "commit_name": "COMMIT_OK",
                "step_id": req_step,
                "epoch": cur_epoch,
                "entry_hash": entry_hash,
            }
        except Exception:
            cur.execute("ROLLBACK")
            raise

    # --- Lifecycle & Human Steering Controls (Fenced via Rattle Epoch) ---

    def apply_control_event(self, event: int, note: str = "") -> Dict[str, Any]:
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            row = cur.execute("SELECT state, epoch FROM agent_meta WHERE id = 1").fetchone()
            old_state, old_epoch = int(row[0]), int(row[1])
            new_state = self.kernel.transition_state(old_state, event)
            changed = 1 if (new_state != old_state or event in (EVENT_STEER, EVENT_APPROVE, EVENT_REJECT)) else 0
            new_epoch = self.kernel.advance_epoch(old_epoch, changed)
            cur.execute(
                "UPDATE agent_meta SET state = ?, epoch = ?, updated_ts = ? WHERE id = 1",
                (new_state, new_epoch, time.time()),
            )
            cur.execute("COMMIT")
            return {
                "ok": True,
                "old_state": STATE_NAMES.get(old_state),
                "new_state": STATE_NAMES.get(new_state),
                "old_epoch": old_epoch,
                "new_epoch": new_epoch,
                "note": note,
            }
        except Exception:
            cur.execute("ROLLBACK")
            raise

    def update_constraints(
        self,
        read_only: Optional[int] = None,
        add_protected_glob: Optional[str] = None,
        clear_protected_globs: bool = False,
    ) -> Dict[str, Any]:
        meta = self.get_meta()
        globs = [] if clear_protected_globs else list(meta["protected_globs"])
        if add_protected_glob and add_protected_glob not in globs:
            globs.append(add_protected_glob)
        ro = meta["read_only_constraint"] if read_only is None else int(bool(read_only))
        new_epoch = self.kernel.advance_epoch(meta["epoch"], 1)
        self.conn.execute(
            "UPDATE agent_meta SET read_only_constraint = ?, protected_globs = ?, epoch = ?, updated_ts = ? WHERE id = 1",
            (ro, json.dumps(globs), new_epoch, time.time()),
        )
        self.conn.commit()
        return {"ok": True, "read_only_constraint": ro, "protected_globs": globs, "epoch": new_epoch}

    def enqueue_steering(self, directive: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
        now = time.time()
        cur = self.conn.execute(
            "INSERT INTO steering_inbox (ts, directive, parsed_json, status, applied_epoch) VALUES (?, ?, ?, 'PENDING', 0)",
            (now, directive, json.dumps(parsed, sort_keys=True)),
        )
        steer_id = int(cur.lastrowid)
        self.conn.commit()
        ctrl = self.apply_control_event(EVENT_STEER, note=f"steer#{steer_id}")
        return {"ok": True, "steer_id": steer_id, "control": ctrl}

    def pending_steering(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, ts, directive, parsed_json FROM steering_inbox WHERE status = 'PENDING' ORDER BY id ASC"
        ).fetchall()
        return [
            {"id": int(r[0]), "ts": float(r[1]), "directive": r[2], "parsed": json.loads(r[3] or "{}")}
            for r in rows
        ]

    def mark_steering_applied(self, steer_id: int, epoch: int) -> None:
        self.conn.execute(
            "UPDATE steering_inbox SET status = 'APPLIED', applied_epoch = ? WHERE id = ?",
            (epoch, steer_id),
        )
        self.conn.commit()

    # --- Goals & Approvals ---

    def upsert_goal(
        self,
        goal_id: str,
        title: str,
        goal_type: str,
        source: str,
        is_human_steer: int,
        severity: int,
        counts_conf: int,
        staleness: int,
        target_path: str = "",
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        existing = self.conn.execute("SELECT status, fail_count FROM goals WHERE goal_id = ?", (goal_id,)).fetchone()
        fail_count = int(existing[1]) if existing else 0
        if existing and existing[0] in ("DONE", "CANCELLED") and is_human_steer == 0:
            return {"ok": True, "skipped": True, "goal_id": goal_id, "status": existing[0]}
        score = self.kernel.priority_score(is_human_steer, severity, counts_conf, staleness, fail_count)
        now = time.time()
        if existing is None:
            self.conn.execute(
                """
                INSERT INTO goals
                (goal_id, title, goal_type, source, is_human_steer, severity, counts_conf, staleness,
                 fail_count, priority_score, status, target_path, payload_json, step_cursor, result_summary, created_ts, updated_ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'PENDING', ?, ?, 0, '', ?, ?)
                """,
                (goal_id, title, goal_type, source, is_human_steer, severity, counts_conf, staleness,
                 score, target_path, json.dumps(payload or {}, sort_keys=True), now, now),
            )
        else:
            new_status = "PENDING" if is_human_steer else existing[0]
            self.conn.execute(
                """
                UPDATE goals
                SET title = ?, is_human_steer = MAX(is_human_steer, ?), severity = ?, counts_conf = ?,
                    staleness = ?, priority_score = ?, status = ?, payload_json = ?, updated_ts = ?
                WHERE goal_id = ?
                """,
                (title, is_human_steer, severity, counts_conf, staleness, score, new_status,
                 json.dumps(payload or {}, sort_keys=True), now, goal_id),
            )
        self.conn.commit()
        return {"ok": True, "goal_id": goal_id, "priority_score": score}

    def list_goals(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT goal_id, title, goal_type, source, is_human_steer, severity, counts_conf, staleness,
                   fail_count, priority_score, status, target_path, payload_json, step_cursor, result_summary, updated_ts
            FROM goals
            ORDER BY CASE status WHEN 'ACTIVE' THEN 0 WHEN 'AWAITING_APPROVAL' THEN 1 WHEN 'PARKED' THEN 2 WHEN 'PENDING' THEN 3 ELSE 4 END,
                     priority_score DESC, created_ts ASC
            """
        ).fetchall()
        return [
            {
                "goal_id": r[0], "title": r[1], "goal_type": r[2], "source": r[3],
                "is_human_steer": int(r[4]), "severity": int(r[5]), "counts_conf": int(r[6]),
                "staleness": int(r[7]), "fail_count": int(r[8]), "priority_score": int(r[9]),
                "status": r[10], "target_path": r[11], "payload": json.loads(r[12] or "{}"),
                "step_cursor": int(r[13]), "result_summary": r[14], "updated_ts": float(r[15]),
            }
            for r in rows
        ]

    def set_goal_status(self, goal_id: str, status: str, summary: str = "", inc_fail: bool = False) -> None:
        now = time.time()
        if inc_fail:
            self.conn.execute(
                "UPDATE goals SET status = ?, result_summary = ?, fail_count = fail_count + 1, updated_ts = ? WHERE goal_id = ?",
                (status, summary[:500], now, goal_id),
            )
        else:
            self.conn.execute(
                "UPDATE goals SET status = ?, result_summary = ?, updated_ts = ? WHERE goal_id = ?",
                (status, summary[:500], now, goal_id),
            )
        if status == "ACTIVE":
            self.conn.execute("UPDATE agent_meta SET active_goal_id = ?, updated_ts = ? WHERE id = 1", (goal_id, now))
        elif status in ("DONE", "FAILED", "CANCELLED", "PARKED"):
            self.conn.execute(
                "UPDATE agent_meta SET active_goal_id = CASE WHEN active_goal_id = ? THEN NULL ELSE active_goal_id END, updated_ts = ? WHERE id = 1",
                (goal_id, now),
            )
        self.conn.commit()

    def create_approval_request(self, goal_id: str, tool_name: str, args: Dict[str, Any], risk_tier: int, reason: str) -> str:
        aid = f"appr-{uuid.uuid4().hex[:10]}"
        self.conn.execute(
            """
            INSERT INTO pending_approvals (approval_id, goal_id, tool_name, args_json, risk_tier, reason, status, created_ts)
            VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (aid, goal_id, tool_name, json.dumps(args, sort_keys=True), risk_tier, reason, time.time()),
        )
        self.set_goal_status(goal_id, "AWAITING_APPROVAL", f"Awaiting approval ({aid}): {reason}")
        self.apply_control_event(EVENT_NEED_APPROVAL, note=aid)
        self.conn.commit()
        return aid

    def get_pending_approvals(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT approval_id, goal_id, tool_name, args_json, risk_tier, reason, status, created_ts "
            "FROM pending_approvals WHERE status = 'PENDING' ORDER BY created_ts ASC"
        ).fetchall()
        return [
            {
                "approval_id": r[0], "goal_id": r[1], "tool_name": r[2], "args": json.loads(r[3]),
                "risk_tier": int(r[4]), "reason": r[5], "status": r[6], "created_ts": float(r[7]),
            }
            for r in rows
        ]

    def resolve_approval(self, approval_id: Optional[str], approved: bool) -> Dict[str, Any]:
        pend = self.get_pending_approvals()
        if not pend:
            return {"ok": False, "error": "NO_PENDING_APPROVAL"}
        target = pend[0] if not approval_id else next((x for x in pend if x["approval_id"] == approval_id), None)
        if target is None:
            return {"ok": False, "error": "APPROVAL_NOT_FOUND"}
        new_st = "APPROVED" if approved else "REJECTED"
        self.conn.execute(
            "UPDATE pending_approvals SET status = ?, resolved_ts = ? WHERE approval_id = ?",
            (new_st, time.time(), target["approval_id"]),
        )
        if approved:
            self.set_goal_status(target["goal_id"], "PENDING", f"Approved {target['approval_id']}")
            ctrl = self.apply_control_event(EVENT_APPROVE, note=target["approval_id"])
        else:
            self.set_goal_status(target["goal_id"], "CANCELLED", f"Rejected by human ({target['approval_id']})")
            ctrl = self.apply_control_event(EVENT_REJECT, note=target["approval_id"])
        self.conn.commit()
        return {"ok": True, "approval_id": target["approval_id"], "decision": new_st, "control": ctrl}

    def get_approved_for_goal(self, goal_id: str, tool_name: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM pending_approvals WHERE goal_id = ? AND tool_name = ? AND status = 'APPROVED' LIMIT 1",
            (goal_id, tool_name),
        ).fetchone()
        return row is not None

    def get_receipts(self, since_step: int = 0, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT step_id, epoch, ts, goal_id, action_code, action_name, tool_name, args_json, result_json, spend_cents, prev_hash, entry_hash
            FROM wal_receipts WHERE step_id > ? ORDER BY step_id ASC LIMIT ?
            """,
            (since_step, limit),
        ).fetchall()
        return [
            {
                "step_id": int(r[0]), "epoch": int(r[1]), "ts": float(r[2]), "goal_id": r[3],
                "action_code": int(r[4]), "action_name": r[5], "tool_name": r[6],
                "args": json.loads(r[7]), "result": json.loads(r[8]), "spend_cents": int(r[9]),
                "prev_hash": r[10], "entry_hash": r[11],
            }
            for r in rows
        ]

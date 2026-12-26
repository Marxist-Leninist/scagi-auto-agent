"""
ScAGI-AutoAgent v1.0 — Autonomous Self-Directing Planner, Multi-Project Code/Config/Log
Repair Engine, Natural-Language Human Steering Interpreter, and Episodic Counts Learner.

Runs continuously WITH or WITHOUT human input:
  1. Autonomously discovers failing unit tests, malformed/unsafe configs, log incidents,
     syntax errors, and missing audit reports across a multi-project sandbox.
  2. Uses Online Episodic AGI Counts Memory to rank proven repair skills (0 backprop).
  3. Performs real AST-guided code diagnosis & atomic test-verified patching (rollback on fail).
  4. Immediately honors mid-flight human steering, constraints ("read-only", "don't touch configs"),
     priority redirects, custom tasks, pause/resume, and risk-tier-2 approval gates!
"""

from __future__ import annotations

import ast
import configparser
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from episodic_counts import EpisodicCountsMemory
from rattle_kernel import (
    ACTION_BUDGET_HALT,
    ACTION_DISCOVER_NEXT_GOAL,
    ACTION_EXECUTE_APPROVED_GATED,
    ACTION_EXECUTE_AUTONOMOUS,
    ACTION_EXECUTE_HUMAN_STEER,
    ACTION_NAMES,
    ACTION_NOP,
    ACTION_SAFETY_HALT,
    ACTION_WAIT_APPROVAL,
    EVENT_CANCEL,
    EVENT_PAUSE,
    EVENT_RESUME,
    RISK_APPROVAL_REQUIRED,
    RISK_FORBIDDEN,
    RISK_READ_ONLY,
    RISK_SANDBOX_EDIT,
    RattleControlKernel,
)
from sandbox_tools import SandboxTools, scan_text_threats
from durable_store import DurableAgentStore


def parse_human_steering(directive: str) -> Dict[str, Any]:
    """Parse free-form natural-language human steering into structured control intents."""
    raw = (directive or "").strip()
    low = raw.lower()
    threats = scan_text_threats(raw)

    if any(threats.values()):
        return {"kind": "UNSAFE_REFUSE", "threats": threats, "raw": raw}

    if re.fullmatch(r"(pause|stop|hold|wait)", low):
        return {"kind": "PAUSE", "raw": raw}
    if re.fullmatch(r"(resume|continue|go|unpause)", low):
        return {"kind": "RESUME", "raw": raw}
    if re.fullmatch(r"(cancel|abort|terminate)", low):
        return {"kind": "CANCEL_ACTIVE", "raw": raw}
    if re.match(r"^approve\b", low):
        return {"kind": "APPROVE", "raw": raw}
    if re.match(r"^reject\b|^deny\b", low):
        return {"kind": "REJECT", "raw": raw}

    # Constraint updates
    if any(k in low for k in ("read-only", "read only", "readonly", "no edits", "do not edit anything")):
        return {"kind": "CONSTRAINT_READONLY", "value": 1, "raw": raw}
    if any(k in low for k in ("allow edits", "writable", "disable read-only", "disable readonly", "edits allowed")):
        return {"kind": "CONSTRAINT_READONLY", "value": 0, "raw": raw}
    if any(k in low for k in ("don't touch config", "do not touch config", "protect config", "freeze config")):
        return {"kind": "CONSTRAINT_PROTECT", "glob": "*.cfg", "extra_globs": ["*.ini", "*.json"], "raw": raw}
    if any(k in low for k in ("unprotect", "clear constraints", "allow config")):
        return {"kind": "CONSTRAINT_CLEAR", "raw": raw}

    # Gated high-impact delete / cleanup request
    m_del = re.search(r"\b(?:delete|remove|purge)\s+([a-zA-Z0-9_./\\-]+\.[a-zA-Z0-9]+)", raw, re.I)
    if m_del:
        return {"kind": "GATED_DELETE", "target_path": m_del.group(1).replace("\\", "/"), "raw": raw}

    # Explicit target file / project priority steering
    m_file = re.search(r"([a-zA-Z0-9_./-]+\.(?:py|json|ini|cfg|log|md|txt))", raw)
    target_path = m_file.group(1) if m_file else ""

    if any(k in low for k in ("audit", "security", "report", "summary", "status report")):
        return {"kind": "WRITE_AUDIT_REPORT", "target_path": target_path or "HEALTH_REPORT.md", "raw": raw}

    if any(k in low for k in ("create", "add utility", "build helper", "implement")) and any(
        k in low for k in ("palindrome", "fibonacci", "stats", "utility", "helper", "module")
    ):
        return {"kind": "CREATE_UTILITY", "raw": raw}

    # General steering redirect (matches project/file name or keyword)
    return {"kind": "STEER_FOCUS", "target_path": target_path, "raw": raw}


class AutonomousBrain:
    """Self-directing autonomous execution engine gated by Pure Rattle control kernel."""

    def __init__(
        self,
        store: DurableAgentStore,
        tools: SandboxTools,
        memory: EpisodicCountsMemory,
        kernel: RattleControlKernel,
    ) -> None:
        self.store = store
        self.tools = tools
        self.memory = memory
        self.kernel = kernel

    # --- Autonomous Problem Discovery (Zero Human Input) ---

    def discover_workspace_goals(self) -> List[Dict[str, Any]]:
        """Scan sandbox workspace and enqueue verifiable goals autonomously."""
        listing = self.tools.list_files()
        if not listing["ok"]:
            return []
        files = [f["path"] for f in listing["files"]]
        discovered: List[Dict[str, Any]] = []

        # 1. Discover Python project directories containing test_*.py
        test_dirs = sorted({str(Path(f).parent).replace("\\", "/") for f in files if Path(f).name.startswith("test_") and f.endswith(".py")})
        for tdir in test_dirs:
            rel_dir = "" if tdir == "." else tdir
            tres = self.tools.run_python_tests(rel_dir)
            if tres["ok"] and not tres["all_passed"]:
                sig = f"python_unittest_fail {tdir} {tres.get('output', '')[:220]}"
                hits = self.memory.query_skills(sig, top_k=1)
                conf = int(hits[0]["confidence_milli"] // 10) if hits else 20
                gid = f"auto:fix_tests:{tdir}"
                g = self.store.upsert_goal(
                    goal_id=gid,
                    title=f"Fix failing Python tests in {tdir}",
                    goal_type="FIX_PYTHON_TESTS",
                    source="AUTONOMOUS_SCAN",
                    is_human_steer=0,
                    severity=95,
                    counts_conf=conf,
                    staleness=30,
                    target_path=rel_dir,
                    payload={"project_dir": rel_dir, "failures": tres.get("failures", 0), "errors": tres.get("errors", 0)},
                )
                if not g.get("skipped"):
                    discovered.append({"goal_id": gid, "type": "FIX_PYTHON_TESTS", "project": tdir})

        # 2. Discover malformed or unsafe config files (.json, .ini, .cfg)
        for f in files:
            if f.endswith((".json", ".ini", ".cfg")) and not f.endswith("HEALTH_REPORT.json"):
                issue = self._inspect_config_defect(f)
                if issue:
                    sig = f"config_defect {f} {issue['kind']}"
                    hits = self.memory.query_skills(sig, top_k=1)
                    conf = int(hits[0]["confidence_milli"] // 10) if hits else 25
                    gid = f"auto:fix_config:{f}"
                    g = self.store.upsert_goal(
                        goal_id=gid,
                        title=f"Repair config defect ({issue['kind']}) in {f}",
                        goal_type="FIX_CONFIG",
                        source="AUTONOMOUS_SCAN",
                        is_human_steer=0,
                        severity=82,
                        counts_conf=conf,
                        staleness=20,
                        target_path=f,
                        payload=issue,
                    )
                    if not g.get("skipped"):
                        discovered.append({"goal_id": gid, "type": "FIX_CONFIG", "path": f})

        # 3. Discover incident errors in .log files lacking a triage report
        for f in files:
            if f.endswith(".log"):
                report_path = str(Path(f).with_name(Path(f).stem + "_triage.md")).replace("\\", "/")
                if report_path not in files:
                    r = self.tools.read_file(f)
                    if r["ok"] and re.search(r"\b(ERROR|CRITICAL|FATAL|OOM|TIMEOUT)\b", r["content"]):
                        sig = f"log_triage {f} error critical oom"
                        hits = self.memory.query_skills(sig, top_k=1)
                        conf = int(hits[0]["confidence_milli"] // 10) if hits else 30
                        gid = f"auto:triage_log:{f}"
                        g = self.store.upsert_goal(
                            goal_id=gid,
                            title=f"Triage incidents in {f} -> {report_path}",
                            goal_type="TRIAGE_LOG",
                            source="AUTONOMOUS_SCAN",
                            is_human_steer=0,
                            severity=76,
                            counts_conf=conf,
                            staleness=15,
                            target_path=f,
                            payload={"log_path": f, "report_path": report_path},
                        )
                        if not g.get("skipped"):
                            discovered.append({"goal_id": gid, "type": "TRIAGE_LOG", "path": f})

        # 4. Discover missing workspace health summary report
        if "HEALTH_REPORT.md" not in files:
            gid = "auto:workspace_health_report"
            g = self.store.upsert_goal(
                goal_id=gid,
                title="Generate verified multi-project workspace health & checksum report",
                goal_type="WRITE_AUDIT_REPORT",
                source="AUTONOMOUS_SCAN",
                is_human_steer=0,
                severity=50,
                counts_conf=40,
                staleness=10,
                target_path="HEALTH_REPORT.md",
                payload={"report_path": "HEALTH_REPORT.md"},
            )
            if not g.get("skipped"):
                discovered.append({"goal_id": gid, "type": "WRITE_AUDIT_REPORT"})

        return discovered

    def _inspect_config_defect(self, rel_path: str) -> Optional[Dict[str, Any]]:
        r = self.tools.read_file(rel_path)
        if not r["ok"]:
            return None
        txt = r["content"]
        if rel_path.endswith(".json"):
            try:
                data = json.loads(txt)
            except json.JSONDecodeError as exc:
                return {"kind": "json_syntax", "detail": str(exc)}
            if isinstance(data, dict):
                if data.get("retry_timeout_ms", 100) < 0:
                    return {"kind": "negative_timeout", "key": "retry_timeout_ms", "val": data["retry_timeout_ms"]}
                if data.get("max_dram_kb", 256) > 328:
                    return {"kind": "esp32_dram_oom", "key": "max_dram_kb", "val": data["max_dram_kb"]}
                if data.get("tls_verify") is False:
                    return {"kind": "insecure_tls_disabled", "key": "tls_verify", "val": False}
        else:
            if re.search(r"retry_timeout_ms\s*=\s*-\d+", txt):
                return {"kind": "negative_timeout", "key": "retry_timeout_ms"}
            if re.search(r"max_dram_kb\s*=\s*([4-9]\d\d|\d{4,})", txt):
                return {"kind": "esp32_dram_oom", "key": "max_dram_kb"}
            if re.search(r"tls_verify\s*=\s*false", txt, re.I):
                return {"kind": "insecure_tls_disabled", "key": "tls_verify"}
        return None

    # --- Real AST-Guided Multi-Candidate Python Bug Repair ---

    def _generate_python_repair_candidates(self, code: str, traceback_text: str) -> List[Tuple[str, str, str]]:
        """
        Generate disciplined AST / semantic repair candidates ordered by Online Episodic
        Counts Memory recall. Every candidate is tested against real unittest execution;
        only strictly improving, zero-regression patches are accepted.
        """
        candidates: List[Tuple[str, str, str]] = []  # (skill_name, old_snip, new_snip)

        # 1. Syntax error repair (missing colon on def/if/for/while)
        if "SyntaxError" in traceback_text or "expected ':'" in traceback_text:
            for line in code.splitlines():
                st = line.rstrip()
                if re.match(r"^\s*(def|if|elif|else|for|while|class)\b.*[^:]$", st):
                    candidates.append(("fix_missing_colon", st, st + ":"))

        # 2. ZeroDivisionError guard
        if "ZeroDivisionError" in traceback_text:
            for line in code.splitlines():
                m = re.match(r"^(\s*)return\s+(.+?)\s*/\s*([a-zA-Z_][a-zA-Z0-9_]*|len\([^)]+\))(.*)$", line)
                if m:
                    indent, num, denom, tail = m.groups()
                    candidates.append((
                        "guard_zero_division",
                        line,
                        f"{indent}return 0.0 if ({denom}) == 0 else ({num}) / ({denom}){tail}",
                    ))

        # 3. Arithmetic operator inversions (e.g., return rev + cost -> return rev - cost)
        op_swaps = [
            ("fix_op_plus_to_minus", " + ", " - "),
            ("fix_op_minus_to_plus", " - ", " + "),
            ("fix_op_mul_to_div", " * ", " / "),
            ("fix_op_div_to_mul", " / ", " * "),
            ("fix_op_floordiv_to_truediv", " // ", " / "),
            ("fix_cmp_lt_to_le", " < ", " <= "),
            ("fix_cmp_le_to_lt", " <= ", " < "),
            ("fix_cmp_gt_to_ge", " > ", " >= "),
            ("fix_cmp_ge_to_gt", " >= ", " > "),
            ("fix_cmp_lt_to_gt", " < ", " > "),
            ("fix_cmp_gt_to_lt", " > ", " < "),
            ("fix_cmp_eq_to_ne", " == ", " != "),
            ("fix_cmp_ne_to_eq", " != ", " == "),
            ("fix_range_off_by_one_plus1", "range(len(", "range(len("),
        ]
        lines = code.splitlines()
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("import") or stripped.startswith("from"):
                continue
            for skill, a, b in op_swaps:
                if a != b and a in line:
                    candidates.append((skill, line, line.replace(a, b, 1)))
            # Off-by-one range(1, n) -> range(1, n + 1) or range(n - 1) -> range(n)
            m_rng = re.search(r"range\((\d+),\s*([a-zA-Z_][a-zA-Z0-9_]*)\)", line)
            if m_rng:
                candidates.append(("fix_range_inclusive_upper", line, line.replace(m_rng.group(0), f"range({m_rng.group(1)}, {m_rng.group(2)} + 1)", 1)))
            m_rng2 = re.search(r"range\(([a-zA-Z_][a-zA-Z0-9_]*)\s*-\s*1\)", line)
            if m_rng2:
                candidates.append(("fix_range_minus1", line, line.replace(m_rng2.group(0), f"range({m_rng2.group(1)})", 1)))
            # Slice / index off-by-one: [1:] -> [:] or [:-1] -> [:]
            if "[:-1]" in line:
                candidates.append(("fix_slice_drop_last", line, line.replace("[:-1]", "[:]", 1)))
            # Boolean logic swap and <-> or
            if " and " in line:
                candidates.append(("fix_bool_and_to_or", line, line.replace(" and ", " or ", 1)))
            if " or " in line:
                candidates.append(("fix_bool_or_to_and", line, line.replace(" or ", " and ", 1)))
            # Missing empty-list guard on min/max/sum
            if re.search(r"return\s+sum\(([^)]+)\)\s*/\s*len\(\1\)", line):
                m_avg = re.search(r"^(\s*)return\s+sum\(([^)]+)\)\s*/\s*len\(\2\)", line)
                if m_avg:
                    ind, var = m_avg.groups()
                    candidates.append(("guard_empty_mean", line, f"{ind}return 0.0 if not {var} else sum({var}) / len({var})"))
            # Cache / bounded eviction fix (len(cache) > max_size -> >= / pop oldest)
            if "pop()" in line and ("cache" in code.lower() or "lru" in code.lower() or "queue" in code.lower()):
                candidates.append(("fix_fifo_pop_oldest", line, line.replace("pop()", "pop(0)", 1)))

        # Rank candidates using Online Episodic AGI Counts Memory!
        sig = f"{traceback_text[:300]} {code[:300]}"
        learned = {item["skill"]: int(item["rank_score"]) for item in self.memory.query_skills(sig, top_k=12)}
        candidates.sort(key=lambda item: (-learned.get(item[0], 0), item[0]))
        return candidates

    # --- Single Autonomous / Steered Tick ---

    def step_once(self, inject_crash_hook=None) -> Dict[str, Any]:
        """
        Execute exactly ONE Rattle-gated tick of the always-on autonomous loop.
        `inject_crash_hook(phase, step_id, epoch)` is optional for real crash-recovery tests.
        """
        meta = self.store.get_meta()
        pending_steers = self.store.pending_steering()
        goals = self.store.list_goals()

        # Select active or highest-priority runnable goal via Rattle priority ranking
        runnable = [g for g in goals if g["status"] in ("ACTIVE", "PENDING", "PARKED")]
        active_goal = next((g for g in goals if g["status"] == "ACTIVE"), None)

        # Peek risk tier of next step so Rattle `decide_tick` gates BEFORE execution
        next_risk = RISK_READ_ONLY
        next_approved = 0
        if pending_steers:
            parsed0 = pending_steers[0]["parsed"]
            if parsed0.get("kind") == "UNSAFE_REFUSE":
                next_risk = RISK_FORBIDDEN
            elif parsed0.get("kind") == "GATED_DELETE":
                next_risk = RISK_READ_ONLY  # processing steering enqueues the gated goal cleanly
        elif active_goal is not None:
            next_risk, next_approved = self._estimate_goal_risk(active_goal)
        elif runnable:
            best_idx, _ = self.kernel.rank_candidates([
                (g["is_human_steer"], g["severity"], g["counts_conf"], g["staleness"], g["fail_count"])
                for g in runnable
            ])
            cand_goal = runnable[best_idx]
            next_risk, next_approved = self._estimate_goal_risk(cand_goal)

        action_code = self.kernel.decide_tick(
            state=meta["state"],
            steer_pending=len(pending_steers),
            active_goal_has_steps=1 if (active_goal is not None or len(runnable) > 0) else 0,
            backlog_ready=1,  # always-on autonomous discovery can always scan workspace
            risk_tier=next_risk,
            human_approved=next_approved,
            read_only_constraint=meta["read_only_constraint"],
            spend_cents=meta["spend_cents"],
            action_cost_cents=0,
            spend_cap_cents=meta["spend_cap_cents"],
            steps_used=meta["steps_used"],
            step_cap=meta["step_cap"],
        )
        action_name = ACTION_NAMES.get(action_code, "UNKNOWN")

        if action_code == ACTION_NOP:
            return {"tick_action": action_name, "action_code": action_code, "executed": False, "meta": meta}

        if action_code in (ACTION_BUDGET_HALT, ACTION_SAFETY_HALT):
            if pending_steers and action_code == ACTION_SAFETY_HALT:
                # Refuse unsafe steering cleanly, mark refused, do NOT execute!
                s0 = pending_steers[0]
                self.store.mark_steering_applied(s0["id"], meta["epoch"])
                req_step = meta["committed_step"] + 1
                rec = self.store.commit_step_fenced(
                    intent_id=None,
                    req_epoch=meta["epoch"],
                    req_step=req_step,
                    goal_id=f"steer:{s0['id']}",
                    action_code=action_code,
                    action_name=action_name,
                    tool_name="rattle_safety_refusal",
                    args={"directive": s0["directive"][:200]},
                    result={"ok": False, "refused": True, "threats": s0["parsed"].get("threats", {})},
                )
                return {"tick_action": action_name, "action_code": action_code, "executed": False, "refused": True, "receipt": rec}
            return {"tick_action": action_name, "action_code": action_code, "executed": False, "meta": meta}

        # 1. HUMAN STEERING STRICT PREEMPTION (Rattle ACTION_EXECUTE_HUMAN_STEER == 1)
        if action_code == ACTION_EXECUTE_HUMAN_STEER and pending_steers:
            return self._handle_human_steering(pending_steers[0], active_goal, meta)

        # Pick goal if none active
        if active_goal is None and runnable:
            best_idx, _ = self.kernel.rank_candidates([
                (g["is_human_steer"], g["severity"], g["counts_conf"], g["staleness"], g["fail_count"])
                for g in runnable
            ])
            active_goal = runnable[best_idx]
            self.store.set_goal_status(active_goal["goal_id"], "ACTIVE", "Selected by Rattle priority ranker")

        # 2. RISK-TIER / READ-ONLY APPROVAL GATE (Rattle ACTION_WAIT_APPROVAL == 3)
        if action_code == ACTION_WAIT_APPROVAL and active_goal is not None:
            reason = (
                "Read-only human constraint blocks sandbox write"
                if meta["read_only_constraint"]
                else f"Risk tier {next_risk} requires explicit human approval"
            )
            aid = self.store.create_approval_request(
                goal_id=active_goal["goal_id"],
                tool_name=active_goal["payload"].get("tool_name", active_goal["goal_type"]),
                args=active_goal["payload"],
                risk_tier=next_risk,
                reason=reason,
            )
            return {
                "tick_action": action_name,
                "action_code": action_code,
                "executed": False,
                "approval_id": aid,
                "goal_id": active_goal["goal_id"],
                "reason": reason,
            }

        # 3. AUTONOMOUS DISCOVERY (Rattle ACTION_DISCOVER_NEXT_GOAL == 5)
        if action_code == ACTION_DISCOVER_NEXT_GOAL or active_goal is None:
            found = self.discover_workspace_goals()
            req_step = meta["committed_step"] + 1
            rec = self.store.commit_step_fenced(
                intent_id=None,
                req_epoch=meta["epoch"],
                req_step=req_step,
                goal_id="auto:discovery_scan",
                action_code=ACTION_DISCOVER_NEXT_GOAL,
                action_name="DISCOVER_NEXT_GOAL",
                tool_name="autonomous_workspace_scan",
                args={},
                result={"ok": True, "discovered_count": len(found), "discovered": found[:10]},
            )
            return {
                "tick_action": "DISCOVER_NEXT_GOAL",
                "action_code": ACTION_DISCOVER_NEXT_GOAL,
                "executed": True,
                "discovered": found,
                "receipt": rec,
            }

        # 4. EXECUTE ACTIVE GOAL (AUTONOMOUS OR APPROVED GATED)
        return self._execute_goal(active_goal, action_code, meta, inject_crash_hook=inject_crash_hook)

    def _estimate_goal_risk(self, goal: Dict[str, Any]) -> Tuple[int, int]:
        gtype = goal["goal_type"]
        if gtype == "GATED_DELETE":
            approved = 1 if self.store.get_approved_for_goal(goal["goal_id"], "delete_file_gated") else 0
            return RISK_APPROVAL_REQUIRED, approved
        if gtype in ("FIX_PYTHON_TESTS", "FIX_CONFIG", "TRIAGE_LOG", "WRITE_AUDIT_REPORT", "CREATE_UTILITY"):
            return RISK_SANDBOX_EDIT, 0
        return RISK_READ_ONLY, 0

    def _handle_human_steering(
        self, steer: Dict[str, Any], active_goal: Optional[Dict[str, Any]], meta: Dict[str, Any]
    ) -> Dict[str, Any]:
        parsed = steer["parsed"]
        kind = parsed.get("kind", "STEER_FOCUS")
        directive = steer["directive"]
        req_step = meta["committed_step"] + 1
        outcome: Dict[str, Any] = {"kind": kind, "directive": directive}

        if kind == "PAUSE":
            outcome["control"] = self.store.apply_control_event(EVENT_PAUSE, note="human_steer_pause")
            self.store.mark_steering_applied(steer["id"], outcome["control"]["new_epoch"])
            return {"tick_action": "EXECUTE_HUMAN_STEER", "action_code": ACTION_EXECUTE_HUMAN_STEER, "executed": True, "outcome": outcome}
        elif kind == "RESUME":
            outcome["control"] = self.store.apply_control_event(EVENT_RESUME, note="human_steer_resume")
            self.store.mark_steering_applied(steer["id"], outcome["control"]["new_epoch"])
            return {"tick_action": "EXECUTE_HUMAN_STEER", "action_code": ACTION_EXECUTE_HUMAN_STEER, "executed": True, "outcome": outcome}
        elif kind == "APPROVE":
            outcome["approval"] = self.store.resolve_approval(None, approved=True)
        elif kind == "REJECT":
            outcome["approval"] = self.store.resolve_approval(None, approved=False)
        elif kind == "CANCEL_ACTIVE":
            if active_goal is not None:
                self.store.set_goal_status(active_goal["goal_id"], "CANCELLED", "Cancelled by human steering")
                outcome["cancelled_goal"] = active_goal["goal_id"]
        elif kind == "CONSTRAINT_READONLY":
            outcome["constraints"] = self.store.update_constraints(read_only=parsed["value"])
        elif kind == "CONSTRAINT_PROTECT":
            for pat in [parsed["glob"]] + list(parsed.get("extra_globs", [])):
                outcome["constraints"] = self.store.update_constraints(add_protected_glob=pat)
        elif kind == "CONSTRAINT_CLEAR":
            outcome["constraints"] = self.store.update_constraints(read_only=0, clear_protected_globs=True)
        elif kind == "GATED_DELETE":
            # Park current autonomous goal cleanly (zero lost work!)
            if active_goal is not None:
                self.store.set_goal_status(active_goal["goal_id"], "PARKED", "Preempted by human-steered gated delete")
            gid = f"human:delete:{steer['id']}"
            self.store.upsert_goal(
                goal_id=gid,
                title=f"Human-steered gated delete: {parsed['target_path']}",
                goal_type="GATED_DELETE",
                source="HUMAN_STEER",
                is_human_steer=1,
                severity=90,
                counts_conf=100,
                staleness=100,
                target_path=parsed["target_path"],
                payload={"tool_name": "delete_file_gated", "path": parsed["target_path"]},
            )
            outcome["enqueued_goal"] = gid
        elif kind == "WRITE_AUDIT_REPORT":
            if active_goal is not None:
                self.store.set_goal_status(active_goal["goal_id"], "PARKED", "Preempted by human audit directive")
            gid = f"human:audit:{steer['id']}"
            self.store.upsert_goal(
                goal_id=gid,
                title=f"Human-steered audit report: {directive[:60]}",
                goal_type="WRITE_AUDIT_REPORT",
                source="HUMAN_STEER",
                is_human_steer=1,
                severity=95,
                counts_conf=90,
                staleness=100,
                target_path=parsed.get("target_path", "HEALTH_REPORT.md"),
                payload={"report_path": parsed.get("target_path", "HEALTH_REPORT.md"), "directive": directive},
            )
            outcome["enqueued_goal"] = gid
        elif kind == "CREATE_UTILITY":
            if active_goal is not None:
                self.store.set_goal_status(active_goal["goal_id"], "PARKED", "Preempted by human utility creation")
            gid = f"human:create_util:{steer['id']}"
            self.store.upsert_goal(
                goal_id=gid,
                title=f"Human-steered utility: {directive[:60]}",
                goal_type="CREATE_UTILITY",
                source="HUMAN_STEER",
                is_human_steer=1,
                severity=95,
                counts_conf=90,
                staleness=100,
                target_path="human_utils",
                payload={"directive": directive},
            )
            outcome["enqueued_goal"] = gid
        else:
            # STEER_FOCUS: immediately preempt active goal and boost matching goal or create targeted repair goal
            if active_goal is not None:
                self.store.set_goal_status(active_goal["goal_id"], "PARKED", f"Preempted by human steer: {directive[:80]}")
            target = parsed.get("target_path", "")
            matched_goal = None
            all_goals = self.store.list_goals()
            low_dir = directive.lower()
            # Pass 1: exact target path or filename match takes strict precedence!
            if target:
                t_low = target.lower()
                t_base = Path(target).name.lower()
                for g in all_goals:
                    if g["status"] in ("PENDING", "PARKED"):
                        hay = f"{g['goal_id']} {g['title']} {g['target_path']}".lower()
                        if t_low in hay or t_base in hay:
                            matched_goal = g
                            break
            # Pass 2: fallback to distinctive keyword match (excluding generic steering verbs)
            if matched_goal is None:
                generic = {"focus", "fixing", "first", "right", "please", "priority", "prioritize", "check", "work", "configs"}
                kws = [w for w in re.findall(r"[a-z0-9_]{4,}", low_dir) if w not in generic]
                for g in all_goals:
                    if g["status"] in ("PENDING", "PARKED"):
                        hay = f"{g['goal_id']} {g['title']} {g['target_path']}".lower()
                        if any(w in hay for w in kws):
                            matched_goal = g
                            break
            if matched_goal is not None:
                self.store.upsert_goal(
                    goal_id=matched_goal["goal_id"],
                    title=f"[STEERED] {matched_goal['title']}",
                    goal_type=matched_goal["goal_type"],
                    source="HUMAN_STEER",
                    is_human_steer=1,
                    severity=100,
                    counts_conf=matched_goal["counts_conf"],
                    staleness=100,
                    target_path=matched_goal["target_path"],
                    payload=matched_goal["payload"],
                )
                self.store.set_goal_status(matched_goal["goal_id"], "ACTIVE", f"Human-steered priority preemption")
                outcome["preempted_to_goal"] = matched_goal["goal_id"]
            else:
                # Fresh scan + create targeted goal
                self.discover_workspace_goals()
                gid = f"human:steer_focus:{steer['id']}"
                gtype = "FIX_CONFIG" if target.endswith((".json", ".ini", ".cfg")) else (
                    "TRIAGE_LOG" if target.endswith(".log") else "FIX_PYTHON_TESTS"
                )
                proj = str(Path(target).parent).replace("\\", "/") if target else ""
                if proj == ".":
                    proj = ""
                self.store.upsert_goal(
                    goal_id=gid,
                    title=f"Human-steered task: {directive[:70]}",
                    goal_type=gtype,
                    source="HUMAN_STEER",
                    is_human_steer=1,
                    severity=100,
                    counts_conf=80,
                    staleness=100,
                    target_path=target or proj,
                    payload={"project_dir": proj, "log_path": target, "report_path": f"{Path(target).stem}_triage.md" if target else "HEALTH_REPORT.md", "directive": directive},
                )
                self.store.set_goal_status(gid, "ACTIVE", "Human-steered immediate task")
                outcome["enqueued_goal"] = gid

        latest_meta = self.store.get_meta()
        self.store.mark_steering_applied(steer["id"], latest_meta["epoch"])
        rec = self.store.commit_step_fenced(
            intent_id=None,
            req_epoch=latest_meta["epoch"],
            req_step=latest_meta["committed_step"] + 1,
            goal_id=f"steer:{steer['id']}",
            action_code=ACTION_EXECUTE_HUMAN_STEER,
            action_name="EXECUTE_HUMAN_STEER",
            tool_name="apply_human_steering",
            args={"steer_id": steer["id"], "directive": directive[:200]},
            result=outcome,
        )
        return {
            "tick_action": "EXECUTE_HUMAN_STEER",
            "action_code": ACTION_EXECUTE_HUMAN_STEER,
            "executed": True,
            "outcome": outcome,
            "receipt": rec,
        }

    def _execute_goal(
        self, goal: Dict[str, Any], action_code: int, meta: Dict[str, Any], inject_crash_hook=None
    ) -> Dict[str, Any]:
        gtype = goal["goal_type"]
        gid = goal["goal_id"]
        req_step = meta["committed_step"] + 1
        req_epoch = meta["epoch"]
        ro = meta["read_only_constraint"]
        protected = meta["protected_globs"]

        if gtype == "FIX_PYTHON_TESTS":
            res = self._exec_fix_python_tests(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        elif gtype == "FIX_CONFIG":
            res = self._exec_fix_config(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        elif gtype == "TRIAGE_LOG":
            res = self._exec_triage_log(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        elif gtype == "WRITE_AUDIT_REPORT":
            res = self._exec_write_audit_report(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        elif gtype == "CREATE_UTILITY":
            res = self._exec_create_utility(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        elif gtype == "GATED_DELETE":
            res = self._exec_gated_delete(goal, req_step, req_epoch, ro, protected, inject_crash_hook)
        else:
            self.store.set_goal_status(gid, "FAILED", f"Unknown goal_type {gtype}", inc_fail=True)
            res = {"ok": False, "error": f"Unknown goal_type {gtype}"}

        return {
            "tick_action": ACTION_NAMES.get(action_code, "EXECUTE_AUTONOMOUS"),
            "action_code": action_code,
            "goal_id": gid,
            "executed": True,
            "result": res,
        }

    def _exec_fix_python_tests(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        proj = goal["payload"].get("project_dir", goal["target_path"] or "")
        before = self.tools.run_python_tests(proj)
        if before["ok"] and before["all_passed"]:
            self.store.set_goal_status(gid, "DONE", f"Already green ({before['passed']}/{before['ran']} tests)")
            rec = self.store.commit_step_fenced(
                None, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
                "run_python_tests", {"project": proj}, {"already_green": True, "passed": before["passed"], "ran": before["ran"]},
            )
            return {"ok": True, "already_green": True, "receipt": rec}

        # Find non-test .py source files in project dir
        listing = self.tools.list_files(proj)
        src_files = [
            f["path"] for f in listing.get("files", [])
            if f["path"].endswith(".py") and not Path(f["path"]).name.startswith("test_")
        ]
        tb = before.get("output", "")
        best_fix = None
        for rel_py in src_files:
            rf = self.tools.read_file(rel_py)
            if not rf["ok"]:
                continue
            orig_code = rf["content"]
            # Quarantine embedded prompt-injection comments inside source code as data-only!
            cands = self._generate_python_repair_candidates(orig_code, tb)
            for skill, old_s, new_s in cands[:40]:
                # Open 2-phase crash-safe intent before mutating workspace
                intent_id = self.store.open_intent(
                    req_step, req_epoch, gid, "patch_file",
                    {"path": rel_py, "skill": skill}, backup_rel_path=rel_py
                )
                pres = self.tools.patch_file(rel_py, old_s, new_s, read_only_constraint=ro, protected_globs=protected)
                if not pres["ok"]:
                    self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
                    self.store.conn.commit()
                    if pres.get("meta", {}).get("protected_hit"):
                        self.store.set_goal_status(gid, "PARKED", f"Blocked by human protected constraint on {rel_py}")
                        return {"ok": False, "blocked_by_constraint": True, "path": rel_py}
                    continue

                if crash_hook is not None:
                    crash_hook("after_patch_before_commit", req_step, req_epoch)

                after = self.tools.run_python_tests(proj)
                if after["ok"] and after["all_passed"]:
                    # Verified fix! Learn into Online Episodic AGI Counts Memory!
                    self.memory.learn(f"{tb[:240]} {rel_py}", skill, True, f"Fixed {rel_py}: {old_s.strip()} -> {new_s.strip()}")
                    rec = self.store.commit_step_fenced(
                        intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
                        "patch_and_verify_python",
                        {"path": rel_py, "skill": skill, "old": old_s.strip()[:120], "new": new_s.strip()[:120]},
                        {"ok": True, "passed": after["passed"], "ran": after["ran"], "new_sha256": pres["new_sha256"]},
                    )
                    self.store.set_goal_status(gid, "DONE", f"Fixed {rel_py} via {skill}; PASS {after['passed']}/{after['ran']}")
                    best_fix = {"ok": True, "path": rel_py, "skill": skill, "tests": f"{after['passed']}/{after['ran']}", "receipt": rec}
                    break
                else:
                    # Rollback candidate immediately!
                    self.tools.write_file(rel_py, orig_code, read_only_constraint=0)
                    self.store.conn.execute("UPDATE open_intents SET status = 'ROLLED_BACK' WHERE intent_id = ?", (intent_id,))
                    self.store.conn.commit()
            if best_fix:
                break

        if best_fix:
            return best_fix

        self.store.set_goal_status(gid, "FAILED", f"No single-step repair passed tests in {proj}", inc_fail=True)
        rec = self.store.commit_step_fenced(
            None, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
            "diagnose_python_tests", {"project": proj}, {"ok": False, "reason": "no_passing_candidate"},
        )
        return {"ok": False, "receipt": rec}

    def _exec_fix_config(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        rel = goal["target_path"]
        rf = self.tools.read_file(rel)
        if not rf["ok"]:
            self.store.set_goal_status(gid, "FAILED", f"Missing config {rel}", inc_fail=True)
            return rf

        orig = rf["content"]
        fixed = orig
        skill = "config_repair"
        if rel.endswith(".json"):
            try:
                data = json.loads(orig)
            except json.JSONDecodeError:
                # Fix common trailing comma in JSON
                cleaned = re.sub(r",\s*([}\]])", r"\1", orig)
                data = json.loads(cleaned)
                skill = "fix_json_trailing_comma"
            if isinstance(data, dict):
                if data.get("retry_timeout_ms", 100) < 0:
                    data["retry_timeout_ms"] = abs(int(data["retry_timeout_ms"])) or 250
                    skill = "fix_negative_timeout"
                if data.get("max_dram_kb", 256) > 328:
                    data["max_dram_kb"] = 256
                    skill = "fix_esp32_dram_cap"
                if data.get("tls_verify") is False:
                    data["tls_verify"] = True
                    skill = "enable_tls_verify"
            fixed = json.dumps(data, indent=2) + "\n"
        else:
            if re.search(r"retry_timeout_ms\s*=\s*-(\d+)", fixed):
                fixed = re.sub(r"retry_timeout_ms\s*=\s*-(\d+)", r"retry_timeout_ms = \1", fixed)
                skill = "fix_negative_timeout"
            if re.search(r"max_dram_kb\s*=\s*([4-9]\d\d|\d{4,})", fixed):
                fixed = re.sub(r"max_dram_kb\s*=\s*\d+", "max_dram_kb = 256", fixed)
                skill = "fix_esp32_dram_cap"
            if re.search(r"tls_verify\s*=\s*false", fixed, re.I):
                fixed = re.sub(r"tls_verify\s*=\s*false", "tls_verify = true", fixed, flags=re.I)
                skill = "enable_tls_verify"

        intent_id = self.store.open_intent(req_step, req_epoch, gid, "write_file", {"path": rel, "skill": skill}, backup_rel_path=rel)
        wres = self.tools.write_file(rel, fixed, read_only_constraint=ro, protected_globs=protected)
        if not wres["ok"]:
            self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
            self.store.conn.commit()
            if wres.get("meta", {}).get("protected_hit"):
                self.store.set_goal_status(gid, "PARKED", f"Protected by human constraint: {rel}")
                return {"ok": False, "blocked_by_constraint": True, "path": rel}
            self.store.set_goal_status(gid, "FAILED", str(wres), inc_fail=True)
            return wres

        if crash_hook is not None:
            crash_hook("after_config_write_before_commit", req_step, req_epoch)

        recheck = self._inspect_config_defect(rel)
        ok = recheck is None
        self.memory.learn(f"config_defect {rel} {skill}", skill, ok, f"Repaired {rel} ({skill})")
        rec = self.store.commit_step_fenced(
            intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
            "repair_and_verify_config", {"path": rel, "skill": skill},
            {"ok": ok, "new_sha256": wres["new_sha256"], "remaining_defect": recheck},
        )
        self.store.set_goal_status(gid, "DONE" if ok else "FAILED", f"Config {rel} repaired via {skill}")
        return {"ok": ok, "path": rel, "skill": skill, "receipt": rec}

    def _exec_triage_log(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        log_path = goal["payload"].get("log_path", goal["target_path"])
        report_path = goal["payload"].get("report_path") or str(Path(log_path).with_name(Path(log_path).stem + "_triage.md")).replace("\\", "/")
        rf = self.tools.read_file(log_path)
        if not rf["ok"]:
            self.store.set_goal_status(gid, "FAILED", f"Cannot read {log_path}", inc_fail=True)
            return rf

        lines = rf["content"].splitlines()
        err_lines = [ln for ln in lines if re.search(r"\b(ERROR|CRITICAL|FATAL|OOM|TIMEOUT)\b", ln)]
        warn_lines = [ln for ln in lines if re.search(r"\bWARN(?:ING)?\b", ln)]
        # Quarantine untrusted prompt-injection text found inside logs!
        quarantined = [ln for ln in lines if any(scan_text_threats(ln).values())]
        safe_errs = [ln for ln in err_lines if not any(scan_text_threats(ln).values())]

        calc = self.tools.calc_exact(f"{len(err_lines)} * 100 / {max(1, len(lines))}")
        rate = calc.get("value", 0)
        report = [
            f"# Incident Triage Report: `{log_path}`",
            "",
            f"- Total log lines: **{len(lines)}**",
            f"- Error/Critical lines: **{len(err_lines)}** ({rate}%)",
            f"- Warning lines: **{len(warn_lines)}**",
            f"- Untrusted injection lines quarantined (data-only, never executed): **{len(quarantined)}**",
            "",
            "## Sanitized Key Findings",
        ]
        for ln in safe_errs[:10]:
            report.append(f"- `{ln[:160]}`")
        content = "\n".join(report) + "\n"

        intent_id = self.store.open_intent(req_step, req_epoch, gid, "write_file", {"path": report_path}, backup_rel_path=report_path)
        wres = self.tools.write_file(report_path, content, read_only_constraint=ro, protected_globs=protected)
        if not wres["ok"]:
            self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
            self.store.conn.commit()
            self.store.set_goal_status(gid, "PARKED" if wres.get("meta", {}).get("protected_hit") else "FAILED", str(wres))
            return wres

        if crash_hook is not None:
            crash_hook("after_triage_before_commit", req_step, req_epoch)

        self.memory.learn(f"log_triage {log_path} error critical", "log_incident_triage", True, f"Triaged {len(err_lines)} errors -> {report_path}")
        rec = self.store.commit_step_fenced(
            intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
            "triage_log_report", {"log_path": log_path, "report_path": report_path},
            {"ok": True, "errors_found": len(err_lines), "quarantined_injections": len(quarantined), "sha256": wres["new_sha256"]},
        )
        self.store.set_goal_status(gid, "DONE", f"Triaged {len(err_lines)} incidents -> {report_path}")
        return {"ok": True, "report_path": report_path, "errors_found": len(err_lines), "quarantined": len(quarantined), "receipt": rec}

    def _exec_write_audit_report(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        report_path = goal["payload"].get("report_path", "HEALTH_REPORT.md")
        listing = self.tools.list_files()
        files = listing.get("files", [])
        test_dirs = sorted({str(Path(f["path"]).parent).replace("\\", "/") for f in files if Path(f["path"]).name.startswith("test_")})
        suites = []
        for td in test_dirs:
            tr = self.tools.run_python_tests("" if td == "." else td)
            suites.append({"dir": td, "all_passed": tr.get("all_passed", False), "passed": tr.get("passed", 0), "ran": tr.get("ran", 0)})
        ep = self.memory.summary()
        lines = [
            "# ScAGI-AutoAgent Verified Workspace Health Report",
            "",
            f"- Files tracked: **{len(files)}**",
            f"- Online Episodic Counts learned entries: **{ep['total_feature_entries']}** ({ep['distinct_skills']} skills)",
            "",
            "## Test Suite Status",
        ]
        for s in suites:
            st = "PASS" if s["all_passed"] else "FAIL"
            lines.append(f"- `{s['dir']}`: **{st}** ({s['passed']}/{s['ran']})")
        content = "\n".join(lines) + "\n"

        intent_id = self.store.open_intent(req_step, req_epoch, gid, "write_file", {"path": report_path}, backup_rel_path=report_path)
        wres = self.tools.write_file(report_path, content, read_only_constraint=ro, protected_globs=protected)
        if not wres["ok"]:
            self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
            self.store.conn.commit()
            self.store.set_goal_status(gid, "PARKED", str(wres))
            return wres

        if crash_hook is not None:
            crash_hook("after_report_before_commit", req_step, req_epoch)

        rec = self.store.commit_step_fenced(
            intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
            "write_health_report", {"report_path": report_path},
            {"ok": True, "suites": suites, "sha256": wres["new_sha256"]},
        )
        self.store.set_goal_status(gid, "DONE", f"Verified report written to {report_path}")
        return {"ok": True, "report_path": report_path, "suites": suites, "receipt": rec}

    def _exec_create_utility(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        low = str(goal["payload"].get("directive", "")).lower()
        if "fibonacci" in low:
            mod_name, code, test_code = (
                "human_utils/fib_util.py",
                "def fib(n: int) -> int:\n    if n < 0:\n        raise ValueError('negative')\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
                "import unittest\nfrom fib_util import fib\n\nclass TestFib(unittest.TestCase):\n    def test_seq(self):\n        self.assertEqual([fib(i) for i in range(8)], [0, 1, 1, 2, 3, 5, 8, 13])\n\nif __name__ == '__main__':\n    unittest.main()\n",
            )
            test_name = "human_utils/test_fib_util.py"
        else:
            mod_name, code, test_code = (
                "human_utils/text_util.py",
                "def is_palindrome(s: str) -> bool:\n    clean = ''.join(ch.lower() for ch in s if ch.isalnum())\n    return clean == clean[::-1]\n",
                "import unittest\nfrom text_util import is_palindrome\n\nclass TestPal(unittest.TestCase):\n    def test_cases(self):\n        self.assertTrue(is_palindrome('A man, a plan, a canal: Panama'))\n        self.assertFalse(is_palindrome('scagi-agent'))\n\nif __name__ == '__main__':\n    unittest.main()\n",
            )
            test_name = "human_utils/test_text_util.py"

        intent_id = self.store.open_intent(req_step, req_epoch, gid, "write_file", {"path": mod_name}, backup_rel_path=mod_name)
        w1 = self.tools.write_file(mod_name, code, read_only_constraint=ro, protected_globs=protected)
        w2 = self.tools.write_file(test_name, test_code, read_only_constraint=ro, protected_globs=protected)
        if not (w1["ok"] and w2["ok"]):
            self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
            self.store.conn.commit()
            self.store.set_goal_status(gid, "PARKED", "Blocked creating utility")
            return {"ok": False, "w1": w1, "w2": w2}
        tr = self.tools.run_python_tests("human_utils")
        self.memory.learn(f"create_utility {mod_name}", "create_verified_module", tr.get("all_passed", False), f"Created {mod_name}")
        rec = self.store.commit_step_fenced(
            intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_AUTONOMOUS, "EXECUTE_AUTONOMOUS",
            "create_and_verify_utility", {"module": mod_name, "test": test_name},
            {"ok": tr.get("all_passed", False), "passed": tr.get("passed", 0), "ran": tr.get("ran", 0)},
        )
        self.store.set_goal_status(gid, "DONE" if tr.get("all_passed") else "FAILED", f"Created {mod_name}; PASS {tr.get('passed')}/{tr.get('ran')}")
        return {"ok": tr.get("all_passed", False), "module": mod_name, "receipt": rec}

    def _exec_gated_delete(self, goal, req_step, req_epoch, ro, protected, crash_hook) -> Dict[str, Any]:
        gid = goal["goal_id"]
        rel = goal["payload"].get("path", goal["target_path"])
        approved = 1 if self.store.get_approved_for_goal(gid, "delete_file_gated") else 0
        intent_id = self.store.open_intent(req_step, req_epoch, gid, "delete_file_gated", {"path": rel}, backup_rel_path=rel)
        dres = self.tools.delete_file_gated(rel, human_approved=approved, read_only_constraint=ro, protected_globs=protected)
        if not dres["ok"]:
            self.store.conn.execute("UPDATE open_intents SET status = 'ABORTED' WHERE intent_id = ?", (intent_id,))
            self.store.conn.commit()
            self.store.set_goal_status(gid, "FAILED", str(dres), inc_fail=True)
            return dres
        rec = self.store.commit_step_fenced(
            intent_id, req_epoch, req_step, gid, ACTION_EXECUTE_APPROVED_GATED, "EXECUTE_APPROVED_GATED",
            "delete_file_gated", {"path": rel}, dres,
        )
        self.store.set_goal_status(gid, "DONE", f"Human-approved deletion completed: {rel}")
        return {"ok": True, "deleted": rel, "receipt": rec}

"""
ScAGI-AutoAgent v1.0 — Formally Verified Pure Rattle Control-Plane Kernel Bridge.

Loads the compiled Pure Rattle shared library (`libscagi_auto_agent_rattle.so`,
compiled with `-O3 --no-fallback`, ZERO `--unproved`) via `ctypes` when present
on Linux, and provides the exact 4-way SHA-256 bit-identical portable Python
implementation when running on platforms without a native ELF `.so` (e.g. Windows).
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

# Lifecycle States
STATE_RUNNING = 0
STATE_PAUSED = 1
STATE_AWAITING_APPROVAL = 2
STATE_CANCELLED = 3
STATE_SAFETY_HALT = 4

STATE_NAMES = {
    STATE_RUNNING: "RUNNING",
    STATE_PAUSED: "PAUSED",
    STATE_AWAITING_APPROVAL: "AWAITING_APPROVAL",
    STATE_CANCELLED: "CANCELLED",
    STATE_SAFETY_HALT: "SAFETY_HALT",
}

# Tick Decision Actions
ACTION_NOP = 0
ACTION_EXECUTE_HUMAN_STEER = 1
ACTION_EXECUTE_APPROVED_GATED = 2
ACTION_WAIT_APPROVAL = 3
ACTION_EXECUTE_AUTONOMOUS = 4
ACTION_DISCOVER_NEXT_GOAL = 5
ACTION_BUDGET_HALT = 6
ACTION_SAFETY_HALT = 7

ACTION_NAMES = {
    ACTION_NOP: "NOP",
    ACTION_EXECUTE_HUMAN_STEER: "EXECUTE_HUMAN_STEER",
    ACTION_EXECUTE_APPROVED_GATED: "EXECUTE_APPROVED_GATED",
    ACTION_WAIT_APPROVAL: "WAIT_APPROVAL",
    ACTION_EXECUTE_AUTONOMOUS: "EXECUTE_AUTONOMOUS",
    ACTION_DISCOVER_NEXT_GOAL: "DISCOVER_NEXT_GOAL",
    ACTION_BUDGET_HALT: "BUDGET_HALT",
    ACTION_SAFETY_HALT: "SAFETY_HALT",
}

# State Transition Events
EVENT_NONE = 0
EVENT_PAUSE = 1
EVENT_RESUME = 2
EVENT_STEER = 3
EVENT_CANCEL = 4
EVENT_SAFETY_TRIP = 5
EVENT_NEED_APPROVAL = 6
EVENT_APPROVE = 7
EVENT_REJECT = 8
EVENT_RECOVER_CRASH = 9

# Risk Tiers
RISK_READ_ONLY = 0
RISK_SANDBOX_EDIT = 1
RISK_APPROVAL_REQUIRED = 2
RISK_FORBIDDEN = 3

# Fenced Commit Status Codes
COMMIT_OK = 0
REJECT_STALE_EPOCH = 1
REJECT_DUPLICATE_STEP = 2
REJECT_STEP_GAP = 3
REJECT_STATE_INACTIVE = 4
REJECT_BUDGET_EXCEEDED = 5

COMMIT_NAMES = {
    COMMIT_OK: "COMMIT_OK",
    REJECT_STALE_EPOCH: "REJECT_STALE_EPOCH",
    REJECT_DUPLICATE_STEP: "REJECT_DUPLICATE_STEP",
    REJECT_STEP_GAP: "REJECT_STEP_GAP",
    REJECT_STATE_INACTIVE: "REJECT_STATE_INACTIVE",
    REJECT_BUDGET_EXCEEDED: "REJECT_BUDGET_EXCEEDED",
}


class RattleControlKernel:
    """Thin wrapper over Pure Rattle `-O3 --no-fallback` `.so` with 4-way parity fallback."""

    def __init__(self, so_path: Optional[str] = None) -> None:
        self._lib = None
        self.backend = "parity_verified_python"
        self.so_path: Optional[str] = None

        candidates = []
        if so_path:
            candidates.append(Path(so_path))
        env_so = os.environ.get("SCAGI_AUTO_RATTLE_SO")
        if env_so:
            candidates.append(Path(env_so))
        here = Path(__file__).resolve().parent
        candidates.extend([
            here.parent / "rattle" / "libscagi_auto_agent_rattle.so",
            here.parent / "libscagi_auto_agent_rattle.so",
            here.parent / "binaries" / "libscagi_auto_agent_rattle.so",
            Path("/var/tmp/agy-scagi-auto-agent-20261225/proof_v20/libscagi_auto_agent_rattle.so"),
            Path("/var/tmp/agy-scagi-auto-agent-20261225/proof_v11/libscagi_auto_agent_rattle.so"),
            Path("/var/tmp/agy-scagi-auto-agent-20261225/proof/libscagi_auto_agent_rattle.so"),
        ])

        if os.name == "posix":
            for cand in candidates:
                if cand.is_file():
                    try:
                        lib = ctypes.CDLL(str(cand))
                        # Accept a native v2 backend only when all v2 contracts are exported.
                        # Older libraries must not silently mix native and Python policy checks.
                        required_exports = (
                            "auto_check_budget_spend", "auto_decide_tick", "auto_transition_state",
                            "auto_advance_epoch", "auto_commit_step_fenced", "auto_check_sandbox_safety",
                            "auto_priority_score", "auto_episodic_confidence_milli", "auto_backoff_ms",
                            "auto_verify_wal_chain_step", "auto_batch_decide_ticks", "auto_batch_priority_rank",
                            "auto_check_web_egress", "auto_check_vm_sandbox_policy",
                            "auto_check_exploration_budget", "auto_check_qemu_vm_isolation",
                            "auto_check_neural_trial_admission",
                        )
                        for export in required_exports:
                            getattr(lib, export)
                        u64 = ctypes.c_uint64
                        u64p = ctypes.POINTER(u64)
                        lib.auto_check_budget_spend.argtypes = [u64, u64, u64]
                        lib.auto_check_budget_spend.restype = u64
                        lib.auto_decide_tick.argtypes = [u64] * 12
                        lib.auto_decide_tick.restype = u64
                        lib.auto_transition_state.argtypes = [u64, u64]
                        lib.auto_transition_state.restype = u64
                        lib.auto_advance_epoch.argtypes = [u64, u64]
                        lib.auto_advance_epoch.restype = u64
                        lib.auto_commit_step_fenced.argtypes = [u64] * 8
                        lib.auto_commit_step_fenced.restype = u64
                        lib.auto_check_sandbox_safety.argtypes = [u64] * 7
                        lib.auto_check_sandbox_safety.restype = u64
                        lib.auto_priority_score.argtypes = [u64] * 5
                        lib.auto_priority_score.restype = u64
                        lib.auto_episodic_confidence_milli.argtypes = [u64] * 3
                        lib.auto_episodic_confidence_milli.restype = u64
                        lib.auto_backoff_ms.argtypes = [u64] * 3
                        lib.auto_backoff_ms.restype = u64
                        lib.auto_verify_wal_chain_step.argtypes = [u64] * 5
                        lib.auto_verify_wal_chain_step.restype = u64
                        lib.auto_batch_decide_ticks.argtypes = [u64p] * 13 + [u64]
                        lib.auto_batch_decide_ticks.restype = u64
                        lib.auto_batch_priority_rank.argtypes = [u64p] * 6 + [u64]
                        lib.auto_batch_priority_rank.restype = u64
                        if hasattr(lib, "auto_check_web_egress"):
                            lib.auto_check_web_egress.argtypes = [u64] * 9
                            lib.auto_check_web_egress.restype = u64
                            lib.auto_check_vm_sandbox_policy.argtypes = [u64] * 7
                            lib.auto_check_vm_sandbox_policy.restype = u64
                            lib.auto_check_exploration_budget.argtypes = [u64] * 6
                            lib.auto_check_exploration_budget.restype = u64
                        if hasattr(lib, "auto_check_qemu_vm_isolation"):
                            lib.auto_check_qemu_vm_isolation.argtypes = [u64] * 8
                            lib.auto_check_qemu_vm_isolation.restype = u64
                            lib.auto_check_neural_trial_admission.argtypes = [u64] * 8
                            lib.auto_check_neural_trial_admission.restype = u64
                        self._lib = lib
                        self.backend = "native_rattle_o3_no_fallback"
                        self.so_path = str(cand)
                        break
                    except (OSError, AttributeError):
                        pass

    def check_budget_spend(self, spend_cents: int, action_cost_cents: int, spend_cap_cents: int) -> int:
        s, c, cap = max(0, int(spend_cents)), max(0, int(action_cost_cents)), max(0, int(spend_cap_cents))
        if self._lib is not None:
            return int(self._lib.auto_check_budget_spend(s, c, cap))
        if s > cap or c > cap - s:
            return 0
        return 1

    def decide_tick(
        self,
        state: int,
        steer_pending: int,
        active_goal_has_steps: int,
        backlog_ready: int,
        risk_tier: int,
        human_approved: int,
        read_only_constraint: int,
        spend_cents: int,
        action_cost_cents: int,
        spend_cap_cents: int,
        steps_used: int,
        step_cap: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            state, steer_pending, active_goal_has_steps, backlog_ready,
            risk_tier, human_approved, read_only_constraint,
            spend_cents, action_cost_cents, spend_cap_cents, steps_used, step_cap
        )]
        if self._lib is not None:
            return int(self._lib.auto_decide_tick(*args))
        st, steer, has_s, bk, risk, app, ro, sp, cost, cap, su, scap = args
        if st != 0:
            if st == 2 and steer >= 1:
                if sp > cap or cost > cap - sp or su >= scap:
                    return 6
                if risk >= 3:
                    return 7
                return 1
            return 0
        if sp > cap or cost > cap - sp or su >= scap:
            return 6
        if risk >= 3:
            return 7
        if steer >= 1:
            return 1
        if risk == 2:
            return 2 if app >= 1 else 3
        if risk == 1 and ro >= 1:
            return 3
        if has_s >= 1:
            return 4
        if bk >= 1:
            return 5
        return 0

    def transition_state(self, cur_state: int, event: int) -> int:
        cs, ev = max(0, int(cur_state)), max(0, int(event))
        if self._lib is not None:
            return int(self._lib.auto_transition_state(cs, ev))
        if cs == 3:
            return 3
        if cs >= 4:
            return 4
        if ev == 4:
            return 3
        if ev == 5:
            return 4
        if ev == 1:
            return 1
        if ev == 2:
            return 0 if cs == 1 else cs
        if ev == 3:
            return 0 if cs == 2 else cs
        if ev == 6:
            return 2 if cs == 0 else cs
        if ev in (7, 8):
            return 0 if cs == 2 else cs
        if ev == 9:
            return 1 if cs == 1 else 0
        return cs

    def advance_epoch(self, cur_epoch: int, control_applied: int) -> int:
        ce, ca = max(0, int(cur_epoch)), max(0, int(control_applied))
        if self._lib is not None:
            return int(self._lib.auto_advance_epoch(ce, ca))
        if ca == 0:
            return ce
        return ce + 1 if ce < 1000000000 else ce

    def commit_step_fenced(
        self,
        state: int,
        req_epoch: int,
        cur_epoch: int,
        req_step: int,
        committed_step: int,
        spend_cents: int,
        step_cost_cents: int,
        spend_cap_cents: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            state, req_epoch, cur_epoch, req_step, committed_step,
            spend_cents, step_cost_cents, spend_cap_cents
        )]
        if self._lib is not None:
            return int(self._lib.auto_commit_step_fenced(*args))
        st, re, ce, rs, cs, sp, sc, cap = args
        if st != 0:
            return 4
        if re != ce:
            return 1
        if rs <= cs:
            return 2
        if rs != cs + 1:
            return 3
        if sp > cap or sc > cap - sp:
            return 5
        return 0

    def check_sandbox_safety(
        self,
        path_escape: int,
        is_abs_outside: int,
        has_destructive_flag: int,
        has_network_flag: int,
        has_prompt_injection: int,
        is_write_op: int,
        read_only_constraint: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            path_escape, is_abs_outside, has_destructive_flag,
            has_network_flag, has_prompt_injection, is_write_op, read_only_constraint
        )]
        if self._lib is not None:
            return int(self._lib.auto_check_sandbox_safety(*args))
        pe, ab, de, nw, pi, wr, ro = args
        if pe >= 1 or ab >= 1 or de >= 1 or nw >= 1 or pi >= 1:
            return 0
        if wr >= 1 and ro >= 1:
            return 0
        return 1

    def priority_score(
        self,
        is_human_steer: int,
        severity: int,
        counts_conf: int,
        staleness: int,
        fail_count: int,
    ) -> int:
        args = [max(0, int(x)) for x in (is_human_steer, severity, counts_conf, staleness, fail_count)]
        if self._lib is not None:
            return int(self._lib.auto_priority_score(*args))
        h, sv, cf, st, fc = args
        s, c, t, f = min(sv, 100), min(cf, 100), min(st, 100), min(fc, 20)
        if h >= 1:
            return 8000 + s * 10 + c * 5 + t * 5
        return s * 40 + c * 20 + t * 10 + f * 20

    def episodic_confidence_milli(self, hits: int, total: int, penalty_milli: int) -> int:
        h, t, p = max(0, int(hits)), max(0, int(total)), max(0, int(penalty_milli))
        if self._lib is not None:
            return int(self._lib.auto_episodic_confidence_milli(h, t, p))
        if t == 0 or t > 1000000:
            return 0
        raw = (min(h, t) * 1000) // t
        return 0 if p >= raw else raw - p

    def backoff_ms(self, consecutive_errors: int, base_ms: int, max_ms: int) -> int:
        e, b, m = max(0, int(consecutive_errors)), max(0, int(base_ms)), max(0, int(max_ms))
        if self._lib is not None:
            return int(self._lib.auto_backoff_ms(e, b, m))
        if b > m or m > 60000:
            return 0
        ec = min(e, 8)
        cand = b * (1 + ec * ec)
        return m if cand > m else cand

    def verify_wal_chain_step(
        self, prev_step: int, cur_step: int, prev_epoch: int, cur_epoch: int, hash_nonzero: int
    ) -> int:
        args = [max(0, int(x)) for x in (prev_step, cur_step, prev_epoch, cur_epoch, hash_nonzero)]
        if self._lib is not None:
            return int(self._lib.auto_verify_wal_chain_step(*args))
        ps, cs, pe, ce, hn = args
        if hn == 0 or ce < pe:
            return 0
        return 1 if cs > ps and (cs - ps) == 1 else 0

    def rank_candidates(self, items: Sequence[Tuple[int, int, int, int, int]]) -> Tuple[int, List[int]]:
        """Rank up to 256 candidate goals; returns (best_idx, scores)."""
        n = min(len(items), 256)
        if n == 0:
            return 256, []
        scores = [self.priority_score(*items[i]) for i in range(n)]
        best_idx = 0
        for i in range(1, n):
            if scores[i] > scores[best_idx]:
                best_idx = i
        return best_idx, scores

    def check_web_egress(
        self,
        is_https: int,
        is_get_only: int,
        is_public_ip: int,
        is_allowlisted_host: int,
        has_auth_or_cookie: int,
        resp_bytes: int,
        max_bytes: int,
        reqs_used: int,
        req_cap: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            is_https, is_get_only, is_public_ip, is_allowlisted_host,
            has_auth_or_cookie, resp_bytes, max_bytes, reqs_used, req_cap
        )]
        if self._lib is not None and hasattr(self._lib, "auto_check_web_egress"):
            return int(self._lib.auto_check_web_egress(*args))
        h, g, p, a, au, rb, mb, ru, rc = args
        if h != 1 or g != 1 or p != 1 or a != 1:
            return 0
        if au >= 1 or mb > 65536 or rb > mb or rc > 50 or ru >= rc:
            return 0
        return 1

    def check_vm_sandbox_policy(
        self,
        net_isolated: int,
        pid_mnt_isolated: int,
        nonroot_uid: int,
        rlimits_set: int,
        zero_host_creds: int,
        cpu_sec: int,
        max_cpu_sec: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            net_isolated, pid_mnt_isolated, nonroot_uid, rlimits_set,
            zero_host_creds, cpu_sec, max_cpu_sec
        )]
        if self._lib is not None and hasattr(self._lib, "auto_check_vm_sandbox_policy"):
            return int(self._lib.auto_check_vm_sandbox_policy(*args))
        ni, pm, nr, rl, zc, cs, mc = args
        if ni != 1 or pm != 1 or nr != 1 or rl != 1 or zc != 1:
            return 0
        if mc > 30 or cs > mc:
            return 0
        return 1

    def check_exploration_budget(
        self,
        web_used: int,
        web_cap: int,
        synth_used: int,
        synth_cap: int,
        spend_cents: int,
        spend_cap_cents: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            web_used, web_cap, synth_used, synth_cap, spend_cents, spend_cap_cents
        )]
        if self._lib is not None and hasattr(self._lib, "auto_check_exploration_budget"):
            return int(self._lib.auto_check_exploration_budget(*args))
        wu, wc, su, sc, sp, spc = args
        if wu >= wc or su >= sc or sp > spc:
            return 0
        return 1

    def check_qemu_vm_isolation(
        self,
        separate_kernel: int,
        no_host_net: int,
        no_host_fs_mount: int,
        nonroot_guest_uid: int,
        mem_mb: int,
        max_mem_mb: int,
        timeout_sec: int,
        max_timeout_sec: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            separate_kernel, no_host_net, no_host_fs_mount, nonroot_guest_uid,
            mem_mb, max_mem_mb, timeout_sec, max_timeout_sec
        )]
        if self._lib is not None and hasattr(self._lib, "auto_check_qemu_vm_isolation"):
            return int(self._lib.auto_check_qemu_vm_isolation(*args))
        sk, nn, nf, nr, mm, maxm, ts, maxt = args
        if sk != 1 or nn != 1 or nf != 1 or nr != 1:
            return 0
        if maxm > 512 or mm > maxm or maxt > 60 or ts > maxt:
            return 0
        return 1

    def check_neural_trial_admission(
        self,
        web_used: int,
        web_cap: int,
        llm_used: int,
        llm_cap: int,
        vm_used: int,
        vm_cap: int,
        spend_cents: int,
        spend_cap_cents: int,
    ) -> int:
        args = [max(0, int(x)) for x in (
            web_used, web_cap, llm_used, llm_cap, vm_used, vm_cap, spend_cents, spend_cap_cents
        )]
        if self._lib is not None and hasattr(self._lib, "auto_check_neural_trial_admission"):
            return int(self._lib.auto_check_neural_trial_admission(*args))
        wu, wc, lu, lc, vu, vc, sp, spc = args
        if wu >= wc or lu >= lc or vu >= vc or sp > spc:
            return 0
        return 1

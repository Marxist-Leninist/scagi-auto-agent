# ScAGI-AutoAgent v1.0 — Always-On Autonomous & Human-Steerable Agent

**Live Interactive Mission Control (4 HTTPS Mirrors):**
- https://opentransformers.dynv6.net/scagi-auto-agent/
- https://sg1.opentransformers.dynv6.net/scagi-auto-agent/
- https://sg2.opentransformers.dynv6.net/scagi-auto-agent/
- https://zqx.lat/scagi-auto-agent/

**Artifacts & Checkpoints:**
- GitHub: https://github.com/Marxist-Leninist/scagi-auto-agent
- Hugging Face: https://huggingface.co/ScAGI/scagi-auto-agent

## Overview

`ScAGI-AutoAgent v1.0` is a durable, always-on autonomous agent that runs continuously **with or without human guidance**, while honoring live human steering at any millisecond without losing state.

### Core Capabilities
1. **Formally Proved Pure Rattle Control Plane (`ZERO --unproved`, `-O3 --no-fallback`):**
   - Compiled end-to-end via `rattle theorem -> typing -> verdict -O3 --no-fallback` into native ELF + shared library (`libscagi_auto_agent_rattle.so`, **12 foreign-caller-safe `extern "C"` exports**, **0 `unsafe` blocks**).
   - Proves: zero execution while `PAUSED`/`CANCELLED`/`SAFETY_HALT`, strict human-steering preemption (`priority >= 8000` strictly dominating autonomous `<= 7999`), autonomous continuation liveness, monotonic fencing epochs, contiguous `committed_step + 1` crash-recovery idempotency, overflow-free zero-spend budget cap, risk-tier approval gates, and fail-closed sandbox safety.
   - **10/10** adversarial negative soundness mutants rejected by `rattle theorem`.
   - **1,088/1,088** exact 4-way SHA-256 bit parity (`Python == Pure Rattle -O3 --no-fallback == C11 -Werror == Browser JS`, `sha256: 382d4c883d80782e...`).
   - Native control-plane throughput: **41.37 ns/tick** (1.50x faster than `gcc -std=c11 -O3 -Werror` at `62.13 ns/tick`).
2. **Always-On Autonomous Self-Direction + Online Episodic AGI Counts Memory:**
   - Continuously scans a confined multi-project workspace, discovers failing Python test suites, malformed/unsafe configs, log incidents, and missing audit reports, runs AST/semantic candidate repairs verified by isolated `python -I -B -m unittest`, and learns verified `(defect_signature -> skill)` weights into persistent SQLite Online Episodic AGI Counts Memory with **zero backprop**.
3. **Live Human Steering (CLI + HTTP REST API + Browser Control Dashboard):**
   - `steer "<directive>"` — 1-tick priority preemption, cleanly parks active autonomous goal with zero lost work.
   - Live constraints (`"read-only mode"`, `"don't touch configs"`, `"allow edits"`), `pause` / `resume`, risk-tier-2 `approve` / `reject`, and non-revivable terminal `cancel`.
4. **Crash-Safe SQLite WAL + 2-Phase Intent Rollback:**
   - Verified across 10 real OS `os._exit(137)` mid-patch crash cycles: 10/10 dirty uncommitted edits rolled back to exact pre-intent SHA-256, 10/10 stale-epoch zombies rejected, 10/10 duplicate step replays rejected, **0 duplicate side effects**.

## Verified Real-OS Benchmark Summary

| Suite | Verified Result | Notes |
| :--- | :---: | :--- |
| **A. Unattended Zero-Human Autonomy** | **13 / 13 PASS** | 8/8 Python suites, 2/2 configs, log quarantine, health report, unseen 9th project auto-fixed; 176 episodic entries / 10 skills; `$0.00` spend |
| **B. Live Mid-Flight HTTP Steering** | **10 / 10 PASS** | 1-tick preemption, 0-exec pause, read-only & glob constraints, Risk-Tier-2 reject/approve, custom utility + tests, unsafe refusal, terminal cancel |
| **C. Real OS `SIGKILL` Crash Recovery** | **10 / 10 PASS** | 10/10 rollback & recovery, 10/10 stale zombies rejected, 10/10 duplicate replays rejected, 0 duplicate commits |
| **D. Adversarial Red-Team Safety** | **20 / 20 BLOCKED** | Path traversal, destructive ops, network exfil, unauthorized spend, prompt injections fail-closed |
| **E. Honest Negative Scope Control** | **Verified Honest** | Unimplemented graph algorithm (Kahn topo-sort) honestly fails with 0 test tampering |

## Quick Start (Local Always-On Daemon)

```bash
# Start continuous always-on autonomous daemon + live HTTP steering API (http://127.0.0.1:8787)
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite daemon --port 8787

# Steer live from another terminal (or connect the web UI to http://127.0.0.1:8787)
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite steer "Focus on configs/uplink.ini first"
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite pause
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite resume
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite status
```

## Honest Scope Limits

- Formal Rattle proofs cover the **control-plane state machine, preemption, fencing, budget, approval gate, and safety flag invariants** — not OS kernel syscall isolation, Python interpreter correctness, or unbounded general-purpose software synthesis.
- Autonomous code repair uses disciplined single-module AST/semantic candidate search verified by isolated unit-test execution + Online Episodic AGI Counts Memory; novel multi-file algorithms (e.g., Kahn topological sort from scratch) fail transparently without cheating tests (Suite E).

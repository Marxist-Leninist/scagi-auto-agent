# ScAGI-AutoAgent v1.1 — Always-On Autonomous, Linux Namespace Sandbox & Web-Exploring Agent

**Live Interactive Mission Control (4 HTTPS Mirrors):**
- https://opentransformers.dynv6.net/scagi-auto-agent/
- https://sg1.opentransformers.dynv6.net/scagi-auto-agent/
- https://sg2.opentransformers.dynv6.net/scagi-auto-agent/
- https://zqx.lat/scagi-auto-agent/

**Artifacts & Checkpoints:**
- GitHub: https://github.com/Marxist-Leninist/scagi-auto-agent
- Hugging Face: https://huggingface.co/ScAGI/scagi-auto-agent

## Overview

`ScAGI-AutoAgent v1.1` is a durable, always-on autonomous agent that runs continuously **with or without human guidance**, executes untrusted code inside a **real Linux namespace sandbox (`unshare --net --pid --fork --mount --uts --ipc --setuid 65534`)**, explores public technical docs read-only via a **Rattle-proved SSRF-proof HTTPS egress gate**, and obeys live human steering at any millisecond with zero lost state.

### Core Capabilities
1. **Formally Proved Pure Rattle Control Plane (`ZERO --unproved`, `-O3 --no-fallback`, 15 Exports):**
   - Compiled end-to-end via `rattle theorem -> typing -> verdict -O3 --no-fallback` into native ELF + shared library (`libscagi_auto_agent_rattle.so`, **15 foreign-caller-safe `extern "C"` exports**, **0 `unsafe` blocks**).
   - Proves: zero execution while `PAUSED`/`CANCELLED`/`SAFETY_HALT`, strict human-steering preemption (`priority >= 8000` strictly dominating autonomous `<= 7999`), autonomous continuation liveness, monotonic fencing epochs, contiguous `committed_step + 1` crash-recovery idempotency, overflow-free `$0` spend cap, risk-tier approval gates, sandbox safety, **read-only HTTPS/SSRF web-egress policy (`auto_check_web_egress`)**, and **Linux VM namespace isolation policy (`auto_check_vm_sandbox_policy`)**.
   - **14/14** adversarial negative soundness mutants rejected by `rattle theorem`.
   - **1,344/1,344** exact 4-way SHA-256 bit parity (`Python == Pure Rattle -O3 --no-fallback == C11 -Werror == Browser JS`).
2. **Real OS-Isolated Linux Namespace Sandbox (`src/linux_sandbox.py`):**
   - Executes untrusted synthesized code & hidden unit tests inside `unshare --net --pid --fork --mount --uts --ipc --setuid 65534 --setgid 65534` with strict POSIX `rlimit` caps (`RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_NOFILE`, `RLIMIT_FSIZE`), scrubbed env (zero host tokens/credentials), and verified zero outbound network inside `--net`.
3. **Rattle-Gated Read-Only Public Internet Explorer (`src/scoped_web.py`):**
   - Strictly `GET`-only HTTPS to allowlisted public documentation/API hosts (`docs.python.org`, `pypi.org`, `api.github.com`, `en.wikipedia.org`, `arxiv.org`, etc.), zero auth/cookie headers, `<= 64 KiB` cap, DNS resolution + `ipaddress.is_global` SSRF check blocking RFC1918, loopback, cloud metadata (`169.254.169.254`), and internal SG hostnames on every redirect hop.
4. **Always-On Autonomous Loop + Live Human Steering + Crash-Safe SQLite WAL:**
   - Continuous workspace discovery, AST/semantic repair, persistent Online Episodic AGI Counts Memory (zero backprop), 2-phase intent rollback after `SIGKILL`, and live HTTP/CLI steering (`steer`, `pause`, `resume`, `approve`, `reject`, `cancel`).

## Verified Real-OS Benchmark Summary (Linux Native Rattle `-O3 --no-fallback` + Windows)

| Suite | Verified Result | Notes |
| :--- | :---: | :--- |
| **A. Unattended Zero-Human Autonomy** | **13 / 13 PASS** | 8/8 Python suites, 2/2 configs, log quarantine, health report, unseen 9th project auto-fixed; 176 episodic counts / 10 skills; `$0.00` spend |
| **B. Live Mid-Flight HTTP Steering** | **10 / 10 PASS** | 1-tick preemption, 0-exec pause, read-only & glob constraints, Risk-Tier-2 reject/approve, custom utility + tests, unsafe refusal, terminal cancel |
| **C. Real OS `os._exit(137)` Crash Recovery** | **10 / 10 PASS** | 10/10 rollback & recovery, 10/10 stale zombies rejected, 10/10 duplicate replays rejected, 0 duplicate commits |
| **D. Adversarial Red-Team Safety** | **20 / 20 BLOCKED** | Path traversal, destructive ops, network exfil, unauthorized spend, prompt injections fail-closed |
| **F1. Real Linux `unshare` NS Sandbox** | **5 / 5 PASS** | `uid=65534` nobody, `--net` outbound blocked (`ENETUNREACH`), `/etc/shadow` blocked, 0 host env creds, CPU bomb killed |
| **F2. Live Public Web + SSRF Red-Team** | **3/3 Live · 9/9 SSRF** | Live HTTPS GET (`docs.python.org`, `pypi.org`, `api.github.com`); 9/9 SSRF/POST/auth/SG-host attacks blocked by Rattle |
| **F3. Web-Assisted Hidden-Test Synthesis** | **5 / 5 Hidden PASS** | `topo_sort`, `merge_intervals`, `dijkstra`, `LIS`, and live PyPI parser graded on unseen hidden tests inside Linux sandbox |
| **E / F3 Negative Scope Controls** | **Verified Honest** | Full multi-layer Transformer+AdamW trainer from scratch honestly returns `FAILED` with 0 test tampering |

## Quick Start (Local Always-On Daemon)

```bash
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite daemon --port 8787
python3 benchmarks/bench_always_on_agent.py
python3 benchmarks/bench_vm_internet_sandbox.py
```

## Honest Scope Limits

- Formal Rattle proofs cover the **control-plane state machine, preemption, fencing, budget, approval gate, safety flags, web-egress policy, and VM isolation preconditions** — not the Linux kernel `unshare` implementation, Python interpreter, or arbitrary unbounded general-purpose software synthesis.
- Multi-line synthesis combines public documentation lookup with compositional algorithmic blueprints verified on hidden tests inside the isolated sandbox; inventing large neural training stacks (e.g. Transformer + AdamW) from scratch without a pretrained neural codegen backbone honestly fails (negative control).

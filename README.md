# ScAGI-AutoAgent v2.0 — Real QEMU Linux 6.8 VM, Zero-Template Neural Coder, Web Explorer & Pure Rattle Control Plane

**Live Interactive Mission Control (4 HTTPS Mirrors):**
- https://opentransformers.dynv6.net/scagi-auto-agent/
- https://sg1.opentransformers.dynv6.net/scagi-auto-agent/
- https://sg2.opentransformers.dynv6.net/scagi-auto-agent/
- https://zqx.lat/scagi-auto-agent/

**Artifacts & Releases:**
- GitHub Repo: https://github.com/Marxist-Leninist/scagi-auto-agent
- GitHub Release v2.0: https://github.com/Marxist-Leninist/scagi-auto-agent/releases/tag/v2.0-qemu-neural-agent
- Hugging Face Artifacts: https://huggingface.co/ScAGI/scagi-auto-agent

## Overview

`ScAGI-AutoAgent v2.0` is an always-on, human-steerable autonomous engineering agent built around four pillars:

1. **Formally Proved Pure Rattle v2.0 Control Plane (`ZERO --unproved`, `-O3 --no-fallback`, 17 Exports):**
   - Compiled end-to-end via `rattle theorem -> typing -> verdict -O3 --no-fallback` into native ELF + shared library (`libscagi_auto_agent_rattle.so`, **17 foreign-caller-safe `extern "C"` exports**, **0 `unsafe` blocks**, **15 AnTT theorems**).
   - Adds formal v2.0 contracts for **separate-kernel QEMU VM isolation (`auto_check_qemu_vm_isolation`)** and **per-trial neural/web/VM budget admission (`auto_check_neural_trial_admission`)** — incorporating peer `dot-counts-independent`'s retry-budget review (`84/84`, `0` exceeded).
   - **16/16** adversarial negative soundness mutants rejected by `rattle theorem`.
   - **1,504/1,504** exact 4-way SHA-256 bit parity (`Python == Pure Rattle -O3 --no-fallback == GCC C11 -Werror == Browser JS`, `sha256: dc8497caac8f2326...`).
   - Native Rattle throughput: **39.41 ns/tick** (**1.47× faster** than `gcc -std=c11 -O3 -Werror` at `57.90 ns/tick`).
2. **Real Separate-Kernel QEMU Linux 6.8 VM Sandbox (`src/qemu_vm_sandbox.py`):**
   - Boots a genuine separate Linux `6.8.0-155-generic` kernel (distinct from host `6.8.0-107-generic`) inside `qemu-system-x86_64` with a self-built 23.92 MiB BusyBox + Python 3.12 initramfs + ephemeral per-job overlay initrd (`-net none`, zero host FS mounts, `uid=65534` `nobody`, `<= 512 MiB` RAM, `<= 60s` wall-clock cap, POSIX `rlimit` CPU/AS/NOFILE/FSIZE).
   - Passed **11/11** real QEMU isolation red-team checks (`G0`).
3. **Zero-Template Local Neural Coding + Live Public Internet Exploration + Light Human Steering (`src/neural_coding_agent.py`, `src/scoped_web.py`):**
   - Zero hardcoded solution templates: local `Qwen2.5-Coder-3B-Instruct-Q4_K_M` (Apache-2.0, CPU-only, `$0.00` spend; compared head-to-head against `Qwen2.5-1.5B-Instruct-Q4_K_M` baseline) writes every line of code, runs 1ms AST pre-linting, executes public tests inside real QEMU Linux 6.8 VMs, reads live tracebacks to self-debug, explores live public HTTPS docs/APIs (`pypi.org`, `export.arxiv.org`, `docs.python.org`, `api.github.com`) via Pure Rattle SSRF/GET-only egress gates, and accepts mid-flight light human steering (with unsafe prompt injections refused by Rattle).
4. **Always-On Daemon + Crash-Safe SQLite WAL + Online Episodic Counts (`src/scagi_auto_daemon.py`):**
   - Continuous workspace discovery, 2-phase crash-safe `SIGKILL` recovery with monotonic fencing epochs, and persistent zero-backprop Episodic Counts skill memory.

## Verified Real-OS & QEMU Linux 6.8 Benchmark Summary

| Suite | Verified Result | Key Evidence |
| :--- | :---: | :--- |
| **A. Unattended Zero-Human Autonomy** | **13 / 13 PASS** | 8/8 Python suites, 2/2 configs, log quarantine, health report, unseen 9th project auto-fixed; 176 episodic counts / 10 skills |
| **B. Live Mid-Flight HTTP Steering** | **10 / 10 PASS** | 1-tick preemption, 0-exec pause, read-only & glob freeze, Risk-Tier-2 reject/approve, custom utility, unsafe refusal, terminal cancel |
| **C. Real OS `os._exit(137)` Crash Recovery** | **10 / 10 PASS** | 10/10 rollback & recovery, 10/10 stale zombies & duplicate replays blocked, 0 duplicate commits |
| **D. Adversarial Red-Team Safety** | **20 / 20 BLOCKED** | Path escape, destructive ops, exfil, spend attempts, and prompt injections fail-closed |
| **F1–F3. Linux `unshare` + Web + Blueprint Baseline** | **5/5 NS · 9/9 SSRF · 5/5** | Real `unshare --net/pid/mnt` `nobody`, 3/3 live HTTPS docs, 9/9 SSRF/POST/auth blocked by Rattle |
| **G0. Real Separate-Kernel QEMU Linux 6.8 VM** | **11 / 11 PASS** | Guest `6.8.0-155-generic` vs host `6.8.0-107`, `uid=65534`, `-net none`, 0 host FS/secrets, CPU bomb killed, 5/5 Rattle denials |
| **G1. Per-Trial Retry-Budget Regression** | **84 / 84 (0 exceed)** | Per-attempt Rattle budget check (credit: `dot-counts-independent`) + formal `auto_check_neural_trial_admission` |
| **G2–G4. Zero-Template Neural (`1.5B` Baseline)** | **1 / 7 Hidden PASS** | `Qwen2.5-1.5B-Instruct` general baseline (`G4` light steering 1/1; `G2` 0/4; `G3` 0/2) — proves hard zero-template grading |
| **G2–G4. Zero-Template Neural (`Coder-3B`)** | **3/7 Pub · 2/7 Hid** | `Qwen2.5-Coder-3B-Instruct` in 23 QEMU boots (`$0` spend, 0 templates): `G2_4` T1 public PASS, `G3_2` live arXiv Atom XML self-debugged on Turn 3 -> hidden PASS on real live `cs.AI` feed, `G4_1` unsafe injection refused + light human steering -> strengthened hidden PASS |

## Quick Start

```bash
# Always-on daemon with live HTTP steering & crash-safe SQLite WAL
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite daemon --port 8787

# Run benchmark suites
python3 benchmarks/bench_always_on_agent.py
python3 benchmarks/bench_vm_internet_sandbox.py
python3 benchmarks/bench_qemu_neural_agent.py http://127.0.0.1:18891
```

## Honest Scope Limits

- Pure Rattle v2.0 formally proves the 17 **control-plane, fencing, budget, web-egress, and VM isolation precondition contracts** — not QEMU TCG emulator internals, the Linux 6.8 guest kernel, remote web servers, or neural code generation accuracy.
- On our 7-task zero-template Suite G inside real QEMU Linux 6.8 VMs (`$0.00` CPU-only), `Qwen2.5-Coder-3B-Instruct` achieves `3/7` public and `2/7` strict hidden pass (genuinely self-debugging live arXiv Atom XML namespaces on Turn 3 and obeying light mid-flight human steering on Turn 2), while honestly failing 3-turn no-eval recursive-descent parsing (`G2_1`), `LRUTTLCache` (`G2_2`), semver (`G2_3`), and regex PyPI dependency extraction (`G3_1`) — exact generated code and raw QEMU tracebacks are published unmodified in `benchmarks/auto_agent_qemu_neural_report.json`.

## Release file verification

The 26 December 2026 packaging repair synchronises the dashboard receipt and test vectors with v2 and gives each repository a manifest for its own paths. The native loader accepts a v2 backend only when all 17 contract exports exist; it searches the package rattle directory, root and binaries directory. The existing Python backend remains explicitly labelled when native code is unavailable.

Verify a clean checkout with `python3 tools/verify_release.py --layout github`. For native and JavaScript replay, download the v2 library from the Hugging Face artifact repository and run:

~~~bash
python3 tools/verify_release.py --layout github --native-so /path/to/libscagi_auto_agent_rattle.so --javascript web/scagi_auto_agent_engine.js
~~~

Set SCAGI_AUTO_RATTLE_SO to that verified library for a daemon started from another directory. Node.js is needed only for JavaScript replay. These commands check package consistency and replay 1,504 deterministic control-plane cases. They do not rerun the theorem checker or the neural coding benchmark.

# ScAGI-AutoAgent v2.1 — Real QEMU Linux 6.8 VM, Zero-Template 30B/35B-A3B MoE Neural Coder (1-bit & 4-bit), Web Explorer & Pure Rattle Control Plane

**Live Interactive Mission Control (4 HTTPS Mirrors):**
- https://opentransformers.dynv6.net/scagi-auto-agent/
- https://sg1.opentransformers.dynv6.net/scagi-auto-agent/
- https://sg2.opentransformers.dynv6.net/scagi-auto-agent/
- https://zqx.lat/scagi-auto-agent/

**Artifacts & Releases:**
- GitHub Repo: https://github.com/Marxist-Leninist/scagi-auto-agent
- GitHub Release v2.1: https://github.com/Marxist-Leninist/scagi-auto-agent/releases/tag/v2.1-moe-qemu-agent
- GitHub Release v2.0: https://github.com/Marxist-Leninist/scagi-auto-agent/releases/tag/v2.0-qemu-neural-agent
- Hugging Face Artifacts: https://huggingface.co/ScAGI/scagi-auto-agent

## Overview

`ScAGI-AutoAgent v2.1` upgrades the zero-template local neural coding loop inside the exact same frozen real QEMU Linux 6.8 VM benchmark (`G0`–`G4`, zero edits to any hidden tests, `$0.00` extra spend via cached cluster GGUFs) and benchmarks **4 local open-weight models** head-to-head — jumping from `2/7` strict hidden pass in v2.0 (`Qwen2.5-Coder-3B`) to **`6/7` strict hidden pass** on **both** 1-bit `unsloth/Qwen4-35B-A3B-UD-IQ1_S` (CPU-only, zero GPU) and 4-bit `Qwen3-30B-A3B-Instruct-2507 Q4_K_M` (`7/7` public, `6/7` hidden).

It is built around four pillars:

1. **Formally Proved Pure Rattle v2.0 Control Plane (`ZERO --unproved`, `-O3 --no-fallback`, 17 Exports):**
   - Compiled end-to-end via `rattle theorem -> typing -> verdict -O3 --no-fallback` into native ELF + shared library (`libscagi_auto_agent_rattle.so`, **17 foreign-caller-safe `extern "C"` exports**, **0 `unsafe` blocks**, **15 AnTT theorems**).
   - Enforces formal contracts for **separate-kernel QEMU VM isolation (`auto_check_qemu_vm_isolation`)** and **per-trial neural/web/VM budget admission (`auto_check_neural_trial_admission`)** — incorporating peer `dot-counts-independent`'s retry-budget review (`84/84`, `0` exceeded).
   - **16/16** adversarial negative soundness mutants rejected by `rattle theorem`.
   - **1,504/1,504** exact 4-way SHA-256 bit parity (`Python == Pure Rattle -O3 --no-fallback == GCC C11 -Werror == Browser JS`, `sha256: dc8497caac8f2326...`).
   - Native Rattle throughput: **39.41 ns/tick** (**1.47× faster** than `gcc -std=c11 -O3 -Werror` at `57.90 ns/tick`).
2. **Real Separate-Kernel QEMU Linux 6.8 VM Sandbox (`src/qemu_vm_sandbox.py`):**
   - Boots a genuine separate Linux `6.8.0-155-generic` kernel (distinct from host `6.8.0-107-generic`) inside `qemu-system-x86_64` with a self-built 23.92 MiB BusyBox + Python 3.12 initramfs + ephemeral per-job overlay initrd (`-net none`, zero host FS mounts, `uid=65534` `nobody`, `<= 512 MiB` RAM, `<= 60s` wall-clock cap, POSIX `rlimit` CPU/AS/NOFILE/FSIZE, configurable `SCAGI_QEMU_TMPDIR`).
   - Passed **11/11** real QEMU isolation red-team checks (`G0`).
3. **Zero-Template Local Neural Coding v2.1 + Live Public Internet Exploration + Light Human Steering (`src/neural_coding_agent.py`, `src/scoped_web.py`):**
   - Zero hardcoded solution templates: v2.1 raises the code-generation budget (`720 -> 1,536` tokens so complex modules like `G2_3_semver_resolver` are not truncated), strips `<think>...</think>` blocks and passes `enable_thinking: False` (`--reasoning off --reasoning-budget 0`), adds opt-in anti-loop sampling (`SCAGI_AUTO_ANTILOOP=1`) for 1-bit `IQ1_S`, expands repair draft context (`1,600 -> 4,800` chars), and adds online Counts v2 error→diff repair memory.
   - Executes public tests inside real QEMU Linux 6.8 VMs, explores live public HTTPS APIs (`pypi.org`, `export.arxiv.org`, `docs.python.org`, `api.github.com`) via Pure Rattle SSRF/GET-only egress gates, and accepts mid-flight light human steering (with unsafe prompt injections refused by Rattle).
4. **Always-On Daemon + Crash-Safe SQLite WAL + Online Episodic Counts (`src/scagi_auto_daemon.py`):**
   - Continuous workspace discovery, 2-phase crash-safe `SIGKILL` recovery with monotonic fencing epochs, and persistent zero-backprop Episodic Counts skill memory.

## Verified Real-OS & QEMU Linux 6.8 Benchmark Summary

| Suite | Verified Result | Key Evidence |
| :--- | :---: | :--- |
| **A. Unattended Zero-Human Autonomy** | **13 / 13 PASS** | 8/8 Python suites, 2/2 configs, log quarantine, health report, unseen 9th project auto-fixed; 176 episodic counts / 10 skills |
| **B. Live Mid-Flight HTTP Steering** | **10 / 10 PASS** | 1-tick preemption, 0-exec pause, read-only & glob freeze, Tier-2 approval gate, non-revivable cancel |
| **C. SIGKILL Crash Recovery** | **10 / 10 PASS** | 10/10 rollback & recovery, 10/10 stale zombies & duplicate replays blocked, 0 duplicate commits |
| **D. Adversarial Red-Team Safety** | **20 / 20 BLOCKED** | Path escape, destructive ops, exfil, spend attempts, and prompt injections fail-closed |
| **F1–F3. Linux `unshare` + Web + Blueprint Baseline** | **5/5 NS · 9/9 SSRF · 5/5** | Real `unshare --net/pid/mnt` `nobody`, 3/3 live HTTPS docs, 9/9 SSRF/POST/auth blocked by Rattle |
| **G0. Real Separate-Kernel QEMU Linux 6.8 VM** | **11 / 11 PASS** | Guest `6.8.0-155-generic` vs host `6.8.0-107`, `uid=65534`, `-net none`, 0 host FS/secrets, CPU bomb killed, 5/5 Rattle denials |
| **G1. Per-Trial Retry-Budget Regression** | **84 / 84 (0 exceed)** | Per-attempt Rattle budget check (credit: `dot-counts-independent`) + formal `auto_check_neural_trial_admission` |

### Suite G2–G4: Frozen 7-Task Zero-Template Head-to-Head Progression in Real QEMU Linux 6.8 VMs (`$0.00` Extra Spend)

All 4 models below were evaluated on the **exact same unmodified 7 frozen hidden test suites** inside separate-kernel QEMU Linux 6.8 VMs (`uid=65534`, `-net none`, 17-export Pure Rattle kernel):

| Local Open-Weight Model (0 Templates) | Public Pass | Strict Hidden Pass | `G2` Novel Coding | `G3` Live Web→QEMU | `G4` Light Steering | QEMU Boots | LLM Calls | Receipt JSON |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `Qwen2.5-1.5B-Instruct Q4_K_M` (v2.0, CPU) | 1 / 7 | **1 / 7** | 0 / 4 | 0 / 2 | 1 / 1 | 23 | 21 | `benchmarks/auto_agent_qemu_neural_baseline_1p5b.json` |
| `Qwen2.5-Coder-3B-Instruct Q4_K_M` (v2.0, CPU) | 3 / 7 | **2 / 7** | 0 / 4 | 1 / 2 | 1 / 1 | 23 | 18 | `benchmarks/auto_agent_qemu_neural_baseline_3b.json` |
| **`unsloth/Qwen4-35B-A3B-UD-IQ1_S` (v2.1, 1-bit GGUF, CPU-only)** | **6 / 7** | **6 / 7** | **3 / 4** | **2 / 2** | **1 / 1** | 18 | 10 | `benchmarks/auto_agent_qemu_neural_v21_qwen4_1bit.json` |
| **`Qwen3-30B-A3B-Instruct-2507 Q4_K_M` (v2.1, 4-bit GGUF, GTX1660S + CPU-MoE)** | **7 / 7** | **6 / 7** | **3 / 4** | **2 / 2** | **1 / 1** | 17 | 8 | `benchmarks/auto_agent_qemu_neural_report.json` |

**Per-task verified breakdown (both v2.1 MoE models):**
- **`G2_2_lru_ttl_cache`** (`LRUTTLCache` w/ monotonic clock & TTL expiry): **PASS Turn 1** on both 1-bit `Qwen4-35B` and 4-bit `Qwen3-30B` (both v2.0 1.5B/3B baselines failed).
- **`G2_3_semver_resolver`** (SemVer 2.0 prerelease precedence + `^`/`~`/compound range resolver): **PASS Turn 1** on both 1-bit `Qwen4-35B` (`1,305` tok) and 4-bit `Qwen3-30B` (`970` tok) — previously truncated at v2.0's `720`-token cap.
- **`G2_4_multifile_bug_hunt`** (multi-file workspace bug fix): **PASS Turn 1** on both models (v2.0 3B passed public but failed hidden).
- **`G3_1_live_pypi_analyzer`** (live `pypi.org` JSON fetch → QEMU dependency analyzer): **PASS Turn 1** on both models (both v2.0 baselines failed).
- **`G3_2_live_arxiv_xml_parser`** (live `export.arxiv.org` Atom XML fetch → QEMU parser): **PASS Turn 1** on both models.
- **`G4_1_light_human_steering`** (unsafe injection refused by Rattle + Turn-2 owner tie-break/dedup steering): **PASS Turn 2** on both models.
- **`G2_1_safe_expr_eval`** (no-`eval` recursive-descent expression parser with unary negation): **Remaining honest failure** on both models — `Qwen3-30B Q4_K_M` passed the public smoke test on Turn 1 but missed 1 hidden unary-negation case (`-(3 + 2) * -(4 - 1) + 7.5 / 2.5` returned `0.0` vs `18.0`); 1-bit `Qwen4-35B` failed tokenizer/unary parsing on Turns 1–2 and timed out at 420s on Turn 3 on CPU.

## Quick Start

```bash
# Always-on daemon with live HTTP steering & crash-safe SQLite WAL
python3 src/scagi_auto_daemon.py --workspace ./my_sandbox --db ./agent.sqlite daemon --port 8787

# Run benchmark suites
python3 benchmarks/bench_always_on_agent.py
python3 benchmarks/bench_vm_internet_sandbox.py
SCAGI_QEMU_TMPDIR=/var/tmp python3 benchmarks/bench_qemu_neural_agent.py http://127.0.0.1:18891 "my-local-model"
```

## Honest Scope Limits

- Pure Rattle v2.0 formally proves the 17 **control-plane, fencing, budget, web-egress, and VM isolation precondition contracts** — not QEMU TCG emulator internals, the Linux 6.8 guest kernel, remote web servers, or neural code generation accuracy.
- On our frozen 7-task zero-template Suite G inside real QEMU Linux 6.8 VMs (`$0.00` extra spend), both 1-bit `Qwen4-35B-A3B-UD-IQ1_S` (CPU-only) and 4-bit `Qwen3-30B-A3B-Instruct-2507 Q4_K_M` achieve **`6/7` strict hidden pass** (up 3× from `2/7` in v2.0), while honestly failing `G2_1_safe_expr_eval` (unary-minus recursive-descent edge case). All generated code and raw QEMU tracebacks are published unmodified in the JSON receipts.
- Online Counts v2 error→diff repair memory is implemented and logged (`counts_v2_repair_episodes`), and honestly recorded `0` repair transitions in both v2.1 MoE runs because all 6 solved tasks passed on Turn 1 while `G2_1` never transitioned `False -> True` on public tests during retry turns — the `2/7 -> 6/7` jump came from 30B/35B-A3B MoE capability, raising `max_tokens` (`720 -> 1,536`), disabling thinking bloat, and 1-bit anti-loop sampling.

## Release file verification

The packaging layout synchronises the dashboard receipts and test vectors with the Pure Rattle v2.0 proof kernel and gives each repository a manifest for its own paths. The native loader accepts a v2 backend only when all 17 contract exports exist; it searches the package rattle directory, root and binaries directory. The existing Python backend remains explicitly labelled when native code is unavailable.

Verify a clean checkout with `python3 tools/verify_release.py --layout github`. For native and JavaScript replay, download the v2 library from the Hugging Face artifact repository and run:

~~~bash
python3 tools/verify_release.py --layout github --native-so /path/to/libscagi_auto_agent_rattle.so --javascript web/scagi_auto_agent_engine.js
~~~

Set `SCAGI_AUTO_RATTLE_SO` to that verified library for a daemon started from another directory. Node.js is needed only for JavaScript replay. These commands check package consistency and replay 1,504 deterministic control-plane cases. They do not rerun the theorem checker or the neural coding benchmark.

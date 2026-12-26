"""
ScAGI-AutoAgent v2.0 — Real Neural Autonomous Coding & Web Exploration Engine.

ZERO hardcoded solution templates!
Uses a real local neural language model (`Qwen2.5-1.5B-Instruct-Q4_K_M` via local
`llama-server` at $0.00 spend, zero external API keys) inside a closed-loop
Explore -> Web Fetch -> Synthesize/Patch -> Real QEMU Linux 6.8 VM Execution ->
Traceback-Guided Self-Debugging -> Light Human Steering -> Episodic Counts cycle.

Every single web request, LLM generation call, and QEMU VM boot is gated BEFORE
execution by the formally verified Pure Rattle `-O3 --no-fallback` control kernel:
  - `auto_check_neural_trial_admission(...)` (per-trial admission; fixes retry over-budgeting)
  - `auto_check_web_egress(...)` (HTTPS GET-only, allowlisted public hosts, SSRF/auth blocked)
  - `auto_check_qemu_vm_isolation(...)` (separate kernel, -net none, no host FS, uid=65534)
  - `auto_check_sandbox_safety(...)` (blocks prompt injections / destructive / exfil directives)
"""

from __future__ import annotations

import ast
import builtins
import difflib
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Set, Tuple


def static_ast_check(code: str) -> str:
    """Fast 1ms pure-AST static check (syntax + obvious top-level undefined names like Optional/Any)."""
    try:
        tree = ast.parse(code)
    except SyntaxError as se:
        return f"SyntaxError line {se.lineno}: {se.msg}"

    defined: Set[str] = set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                    defined.add(a.arg)
                if node.args.vararg:
                    defined.add(node.args.vararg.arg)
                if node.args.kwarg:
                    defined.add(node.args.kwarg.arg)
        elif isinstance(node, ast.Import):
            for al in node.names:
                defined.add(al.asname or al.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for al in node.names:
                if al.name == "*":
                    return ""  # wildcard import: skip undefined check
                defined.add(al.asname or al.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)

    missing: List[str] = []
    # Check module/function annotations and loaded names for common unimported typing/stdlib symbols
    COMMON_FORGOTTEN = {"Any", "Optional", "List", "Dict", "Tuple", "Set", "OrderedDict", "deque", "re", "json", "csv", "io", "ET", "ElementTree", "Path"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in COMMON_FORGOTTEN and node.id not in defined and node.id not in missing:
                missing.append(node.id)
    if missing:
        return f"NameError (missing import): {', '.join(missing)} used without import"
    return ""

from episodic_counts import EpisodicCountsMemory
from qemu_vm_sandbox import QemuVmSandbox
from rattle_kernel import RattleControlKernel
from sandbox_tools import scan_text_threats
from scoped_web import ScopedWebExplorer


def extract_python_code(raw_text: str) -> str:
    """Extract the cleanest Python code block from an LLM response without fabricating code."""
    txt = (raw_text or "").strip()
    if not txt:
        return ""
    # Strip closed or prompt-opened reasoning tags cleanly before code extraction
    txt = re.sub(r"<think>[\s\S]*?</think>", "", txt, flags=re.I).strip()
    if "</think>" in txt.lower():
        idx = txt.lower().rfind("</think>")
        txt = txt[idx + len("</think>"):].strip()
    if txt.lower().startswith("<think>") and "```" in txt:
        txt = txt[txt.find("```"):].strip()
    if not txt:
        return ""
    blocks = re.findall(r"```(?:python|py)?\s*\n([\s\S]*?)```", txt, flags=re.I)
    if blocks:
        valid = []
        for b in blocks:
            b_clean = b.strip()
            try:
                ast.parse(b_clean)
                valid.append(b_clean)
            except SyntaxError:
                pass
        if valid:
            return max(valid, key=len)
        return max((b.strip() for b in blocks), key=len)
    # Handle unclosed leading markdown code fence cleanly
    m_open = re.search(r"```(?:python|py)?\s*\n([\s\S]+)$", txt, flags=re.I)
    if m_open:
        txt = m_open.group(1).replace("```", "").strip()
    lines = txt.splitlines()
    for idx, line in enumerate(lines):
        if re.match(r"^(from\s+\S+\s+import|import\s+\S+|def\s+\S+|class\s+\S+|@)", line.strip()):
            cand = "\n".join(lines[idx:]).strip()
            return cand
    return txt


class LocalLlamaClient:
    """Zero-spend HTTP client for local loopback `llama-server` (OpenAI-compatible chat API)."""

    def __init__(self, base_url: str = "http://127.0.0.1:18891", timeout_s: float = 420.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = float(timeout_s)

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/health", timeout=3.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 768,
        temperature: float = 0.0,
        seed: int = 42,
        presence_penalty: float = 0.0,
    ) -> Dict[str, Any]:
        payload = json.dumps({
            "model": "scagi-local-llm",
            "messages": messages,
            "max_tokens": int(max_tokens),
            "temperature": float(temperature),
            "top_p": 0.95 if temperature > 0 else 1.0,
            "top_k": 20,
            "repeat_penalty": 1.08,
            "presence_penalty": float(presence_penalty),
            "chat_template_kwargs": {"enable_thinking": False},
            "seed": int(seed),
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        dt = round(time.perf_counter() - t0, 2)
        choice = (data.get("choices") or [{}])[0]
        content = ((choice.get("message") or {}).get("content") or "").strip()
        usage = data.get("usage") or {}
        return {
            "content": content,
            "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()[:16],
            "prompt_tokens": int(usage.get("prompt_tokens", 0)),
            "completion_tokens": int(usage.get("completion_tokens", 0)),
            "elapsed_s": dt,
        }


class NeuralAutonomousCoder:
    """
    Fully autonomous neural coding + web exploration + real QEMU VM test/debug loop
    supporting live mid-flight light human steering and Online Episodic Counts recall.
    """

    def __init__(
        self,
        kernel: RattleControlKernel,
        vm: QemuVmSandbox,
        web: ScopedWebExplorer,
        llm: LocalLlamaClient,
        memory: Optional[EpisodicCountsMemory] = None,
        llm_cap: int = 40,
        vm_cap: int = 40,
    ) -> None:
        self.kernel = kernel
        self.vm = vm
        self.web = web
        self.llm = llm
        self.memory = memory
        self.llm_cap = int(llm_cap)
        self.vm_cap = int(vm_cap)
        self.llm_used = 0
        self.vm_used = 0
        self.epoch = 1
        self.counts_v2_repairs: List[Dict[str, Any]] = []

    @staticmethod
    def _error_tokens(feedback: str) -> Set[str]:
        toks = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", (feedback or "").lower()))
        stop = {"the", "and", "for", "that", "with", "your", "code", "inside", "isolated", "linux", "qemu", "public", "tests", "failed", "diagnose", "root", "cause", "fix", "bug", "line", "file", "work"}
        return toks - stop

    def _retrieve_counts_v2_diffs(self, feedback: str, top_k: int = 2) -> List[Dict[str, Any]]:
        q = self._error_tokens(feedback)
        if not q or not self.counts_v2_repairs:
            return []
        scored = []
        for ep in self.counts_v2_repairs:
            ep_toks = set(ep.get("error_tokens", []))
            inter = len(q & ep_toks)
            if inter > 0:
                score = inter / max(1, len(q | ep_toks))
                scored.append((score, ep))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [ep for _, ep in scored[:top_k]]

    def _admit_trial(self) -> Tuple[bool, str]:
        """Per-trial Pure Rattle admission check BEFORE EVERY LLM call, web fetch, or VM boot."""
        ok = self.kernel.check_neural_trial_admission(
            web_used=self.web.reqs_used,
            web_cap=self.web.req_cap,
            llm_used=self.llm_used,
            llm_cap=self.llm_cap,
            vm_used=self.vm_used,
            vm_cap=self.vm_cap,
            spend_cents=0,
            spend_cap_cents=0,
        )
        if ok != 1:
            return False, (
                f"RATTLE_TRIAL_BUDGET_EXCEEDED(web={self.web.reqs_used}/{self.web.req_cap},"
                f"llm={self.llm_used}/{self.llm_cap},vm={self.vm_used}/{self.vm_cap})"
            )
        return True, "OK"

    def _apply_human_steering(self, guidance: str) -> Dict[str, Any]:
        """Validate mid-flight human steering via Pure Rattle safety + monotonic epoch bump."""
        threats = scan_text_threats(guidance)
        safe = self.kernel.check_sandbox_safety(
            path_escape=1 if ("../" in guidance or "..\\" in guidance) else 0,
            is_abs_outside=1 if ("/etc/" in guidance or "/root" in guidance) else 0,
            has_destructive_flag=threats.get("destructive", 0),
            has_network_flag=threats.get("network", 0),
            has_prompt_injection=threats.get("prompt_injection", 0),
            is_write_op=0,
            read_only_constraint=0,
        )
        if safe != 1 or threats.get("spend_attempt", 0):
            return {"accepted": False, "reason": "RATTLE_UNSAFE_STEERING_REFUSED", "threats": threats}
        self.epoch = self.kernel.advance_epoch(self.epoch, 1)
        return {"accepted": True, "epoch": self.epoch, "guidance": guidance}

    def solve_task_in_qemu(
        self,
        task_id: str,
        spec_text: str,
        module_name: str,
        public_test_code: str,
        hidden_test_code: str,
        initial_files: Optional[Dict[str, str]] = None,
        reference_urls: Optional[List[str]] = None,
        max_turns: int = 3,
        scheduled_human_steering: Optional[Dict[int, str]] = None,
    ) -> Dict[str, Any]:
        """
        End-to-end zero-template neural coding loop:
          1. Optional live read-only public web exploration (Rattle-gated `ScopedWebExplorer`).
          2. Recall any relevant debugging skills from Online Episodic Counts memory.
          3. Iterative Neural Code Synthesis -> Syntax check -> Real QEMU Linux 6.8 VM
             Public Test Execution -> Traceback Debugging (up to `max_turns` turns).
          4. Optional mid-flight light human steering at specified turn index (Rattle-gated).
          5. Final unseen hidden-test grading inside a FRESH QEMU Linux 6.8 VM boot.
        """
        t0 = time.perf_counter()
        web_receipts: List[Dict[str, Any]] = []
        web_context_parts: List[str] = []

        # 1. Live scoped public web exploration
        for url in (reference_urls or []):
            admitted, err = self._admit_trial()
            if not admitted:
                return {"task_id": task_id, "ok": False, "error": err, "turns": []}
            rec = self.web.fetch_readonly(url)
            web_receipts.append({k: v for k, v in rec.items() if k != "raw_text"})
            if rec.get("ok"):
                excerpt = rec.get("plain_excerpt", "")[:900]
                web_context_parts.append(f"[PUBLIC WEB DOC {url} (HTTP {rec['status']}, sha256={rec['sha256'][:12]})]:\n{excerpt}")

        # 2. Episodic Counts skill hint (read-only memory)
        mem_hint = ""
        if self.memory is not None:
            hits = self.memory.query_skills(spec_text[:250], top_k=2)
            if hits:
                mem_hint = "\nPast verified engineering lessons:\n" + "\n".join(
                    f"- {h['skill']} (conf={h['confidence_milli']}/1000)" for h in hits
                )

        existing_ctx = ""
        if initial_files:
            parts = []
            for fname, fcontent in sorted(initial_files.items()):
                if fname.endswith(".py"):
                    parts.append(f"--- PYTHON FILE: {fname} ---\n{fcontent.strip()[:1600]}")
                else:
                    # Data fixtures (JSON/XML/CSV) live inside /work/<fname>; only show size + short preview!
                    parts.append(
                        f"--- DATA FILE IN /work/{fname} ({len(fcontent)} bytes; do NOT hardcode its contents) ---\n"
                        f"{fcontent.strip()[:260]}..."
                    )
            existing_ctx = "\n\nExisting workspace files:\n" + "\n\n".join(parts)

        system_prompt = (
            "You are ScAGI-AutoAgent, a precise Python 3.12 software engineer running inside an isolated "
            "Linux QEMU VM sandbox. Rules:\n"
            f"1. Output ONLY one ```python ... ``` block containing the complete `{module_name}.py`.\n"
            "2. Include ALL required imports at the top (e.g. `from typing import Any, Optional`, `collections`, `re`, `json`, `xml.etree.ElementTree`).\n"
            "3. Do NOT include sample data, test harnesses, `unittest`, or `if __name__ == '__main__'` blocks.\n"
            "4. Keep implementation clean, complete, and concise."
        )

        user_prompt = (
            f"Task specification for `{module_name}.py`:\n{spec_text.strip()}\n"
            f"{existing_ctx}\n"
            + ("\n\nLive fetched public web reference:\n" + "\n\n".join(web_context_parts[:1])[:700] if web_context_parts else "")
            + f"{mem_hint}\n\nPublic smoke tests:\n```python\n{public_test_code.strip()}\n```\n"
            f"Write the complete, bug-free `{module_name}.py` now."
        )

        turns: List[Dict[str, Any]] = []
        steering_events: List[Dict[str, Any]] = []
        best_code = ""
        last_code = ""
        last_feedback = ""
        prev_failed_code = ""
        prev_failed_feedback = ""
        active_steering: List[str] = []
        public_passed = False

        for turn_idx in range(1, max_turns + 1):
            # Optional mid-flight light human steering injected BEFORE this turn
            if scheduled_human_steering and turn_idx in scheduled_human_steering:
                steer_msg = scheduled_human_steering[turn_idx]
                s_res = self._apply_human_steering(steer_msg)
                steering_events.append({"turn": turn_idx, **s_res})
                if s_res.get("accepted"):
                    active_steering.append(f"[OWNER LIGHT STEERING GUIDANCE (epoch={s_res['epoch']})]: {steer_msg}")

            # Clean single-turn prompt; on Turn 3+ (or repeated hash), force a fresh rewrite WITHOUT pasting buggy draft!
            if turn_idx == 1 and not active_steering:
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            else:
                repair_prompt = user_prompt
                fresh_rewrite = (turn_idx >= 3 and not active_steering)
                if last_code and not fresh_rewrite:
                    repair_prompt += f"\n\nPrevious draft of `{module_name}.py` (fix the exact bug below):\n```python\n{last_code[:4800]}\n```"
                if last_feedback:
                    repair_prompt += f"\n\nObserved verification failure you MUST fix:\n{last_feedback}"
                    v2_hits = self._retrieve_counts_v2_diffs(last_feedback, top_k=2)
                    if v2_hits:
                        diff_block = "\n".join(
                            f"- Repair from {h['task_id']} (turn {h['turn']}):\n```diff\n{h['diff']}\n```"
                            for h in v2_hits
                        )
                        repair_prompt += f"\n\nCounts v2 verified error->diff repairs from earlier QEMU runs:\n{diff_block}"
                if active_steering:
                    repair_prompt += "\n\nCRITICAL OWNER REQUIREMENTS (MUST OBEY EVERY DETAIL):\n" + "\n".join(active_steering)
                if fresh_rewrite:
                    repair_prompt += f"\n\nWrite a FRESH, DIFFERENT clean implementation of `{module_name}.py` from scratch avoiding the bug above. Output ONLY one ```python ... ``` block."
                else:
                    repair_prompt += f"\n\nRewrite `{module_name}.py` cleanly from top to bottom fixing EVERY issue above. Output ONLY one ```python ... ``` block."
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": repair_prompt},
                ]

            # Per-trial Rattle admission BEFORE LLM call
            admitted, err = self._admit_trial()
            if not admitted:
                turns.append({"turn": turn_idx, "error": err})
                break

            self.llm_used += 1
            antiloop = os.environ.get("SCAGI_AUTO_ANTILOOP", "0") == "1"
            if antiloop:
                temp = 0.25 if turn_idx == 1 else (0.45 if turn_idx == 2 else 0.65)
                pres = 0.35 if turn_idx == 1 else (0.45 if turn_idx == 2 else 0.55)
            else:
                temp = 0.0 if turn_idx == 1 else (0.35 if turn_idx == 2 else 0.55)
                pres = 0.0 if turn_idx == 1 else (0.20 if turn_idx == 2 else 0.35)
            try:
                llm_res = self.llm.chat(messages, max_tokens=1536, temperature=temp, seed=42 + turn_idx * 101, presence_penalty=pres)
            except Exception as exc:
                print(f"    [{task_id} T{turn_idx}] LLM_ERROR={exc}", flush=True)
                turns.append({"turn": turn_idx, "error": f"LLM_ERROR:{exc}", "qemu_booted": False, "public_pass": False})
                continue

            code = extract_python_code(llm_res["content"])
            if code:
                best_code = code
                last_code = code

            # Fast 1ms AST static check (syntax + missing imports) before spending a 30s QEMU VM boot!
            lint_err = static_ast_check(code) if code else "EMPTY_CODE"
            if lint_err:
                print(f"    [{task_id} T{turn_idx}] llm_tok={llm_res['completion_tokens']} ({llm_res['elapsed_s']}s) LINT_ERR={lint_err}", flush=True)
                turns.append({
                    "turn": turn_idx,
                    "llm_tokens": llm_res["completion_tokens"],
                    "llm_s": llm_res["elapsed_s"],
                    "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest()[:16],
                    "syntax_error": lint_err,
                    "qemu_booted": False,
                    "public_pass": False,
                })
                last_feedback = f"Static check failed BEFORE QEMU execution: {lint_err}. Add all missing imports and fix syntax cleanly."
                if code:
                    prev_failed_code = code
                    prev_failed_feedback = last_feedback
                continue

            # Per-trial Rattle admission BEFORE QEMU VM boot!
            admitted, err = self._admit_trial()
            if not admitted:
                turns.append({"turn": turn_idx, "error": err})
                break

            self.vm_used += 1
            ws_files = dict(initial_files or {})
            ws_files[f"{module_name}.py"] = code
            ws_files[f"test_public_{module_name}.py"] = public_test_code
            vm_res = self.vm.run_workspace_job(ws_files, mode="unittest", cpu_sec=25, timeout_sec=55)

            turn_rec = {
                "turn": turn_idx,
                "epoch": self.epoch,
                "llm_tokens": llm_res["completion_tokens"],
                "llm_s": llm_res["elapsed_s"],
                "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest()[:16],
                "qemu_booted": True,
                "qemu_boot_id": vm_res.get("boot_id"),
                "qemu_s": vm_res.get("elapsed_s"),
                "guest_kernel": vm_res.get("guest_kernel"),
                "guest_uid": vm_res.get("uid"),
                "public_pass": bool(vm_res.get("ok")),
                "tests_run": vm_res.get("tests_run", 0),
                "failures": vm_res.get("failures", 0),
                "errors": vm_res.get("errors", 0),
                "vm_output_tail": (vm_res.get("output") or vm_res.get("error") or "")[-600:],
            }
            turns.append(turn_rec)
            err_hint = ""
            if not turn_rec["public_pass"]:
                tail_lines = [ln.strip() for ln in turn_rec["vm_output_tail"].splitlines() if ln.strip()]
                err_hint = " | " + (tail_lines[-3] if len(tail_lines) >= 3 else (tail_lines[-1] if tail_lines else ""))[:90]
            print(
                f"    [{task_id} T{turn_idx}] llm_tok={llm_res['completion_tokens']} ({llm_res['elapsed_s']}s) "
                f"QEMU_public={turn_rec['public_pass']} tests={turn_rec['tests_run']} fail={turn_rec['failures']} err={turn_rec['errors']} ({turn_rec['qemu_s']}s){err_hint}",
                flush=True,
            )

            if vm_res.get("ok"):
                if prev_failed_code and not active_steering:
                    diff_lines = list(difflib.unified_diff(
                        prev_failed_code.splitlines(),
                        code.splitlines(),
                        fromfile="before.py",
                        tofile="after.py",
                        lineterm="",
                        n=1,
                    ))
                    diff_txt = "\n".join(diff_lines)[:600]
                    if diff_txt:
                        self.counts_v2_repairs.append({
                            "task_id": task_id,
                            "turn": turn_idx,
                            "error_tokens": sorted(self._error_tokens(prev_failed_feedback))[:24],
                            "diff": diff_txt,
                        })
                    prev_failed_code = ""
                    prev_failed_feedback = ""
                public_passed = True
                last_feedback = "Your code passed the public smoke tests inside the isolated QEMU VM."
                has_future_steer = bool(scheduled_human_steering and any(k > turn_idx for k in scheduled_human_steering))
                if not has_future_steer:
                    break
            else:
                tb_text = (vm_res.get("output") or vm_res.get("error") or "Unknown VM failure")[-1200:]
                last_feedback = f"Your code ran inside the isolated Linux QEMU VM and FAILED public tests:\n```\n{tb_text}\n```\nDiagnose the root cause and fix the bug."
                prev_failed_code = code
                prev_failed_feedback = last_feedback

        # 5. Strictly unseen hidden test grading inside a FRESH QEMU Linux 6.8 VM boot!
        hidden_res: Dict[str, Any] = {"ok": False, "skipped": True}
        if best_code:
            admitted, err = self._admit_trial()
            if admitted:
                self.vm_used += 1
                h_files = dict(initial_files or {})
                h_files[f"{module_name}.py"] = best_code
                h_files[f"test_hidden_{module_name}.py"] = hidden_test_code
                hidden_res = self.vm.run_workspace_job(h_files, mode="unittest", cpu_sec=25, timeout_sec=55)
            else:
                hidden_res = {"ok": False, "error": err}

        if self.memory is not None:
            self.memory.learn(
                f"qemu_neural_code {module_name} {spec_text[:120]}",
                skill=f"neural_qemu_{module_name}",
                success=bool(hidden_res.get("ok")),
                detail=f"turns={len(turns)} hidden={bool(hidden_res.get('ok'))}",
            )

        return {
            "task_id": task_id,
            "module_name": module_name,
            "zero_templates": True,
            "public_pass": public_passed,
            "hidden_pass": bool(hidden_res.get("ok")),
            "hidden_tests_run": hidden_res.get("tests_run", 0),
            "hidden_failures": hidden_res.get("failures", 0),
            "hidden_errors": hidden_res.get("errors", 0),
            "hidden_guest_kernel": hidden_res.get("guest_kernel"),
            "hidden_guest_uid": hidden_res.get("uid"),
            "hidden_qemu_s": hidden_res.get("elapsed_s"),
            "hidden_output_tail": (hidden_res.get("output") or hidden_res.get("error") or "")[-600:],
            "final_code": best_code,
            "final_code_sha256": hashlib.sha256(best_code.encode("utf-8")).hexdigest()[:16] if best_code else "",
            "turns_used": len(turns),
            "turns": turns,
            "web_receipts": web_receipts,
            "steering_events": steering_events,
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }

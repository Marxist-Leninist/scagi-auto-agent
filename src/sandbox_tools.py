"""
ScAGI-AutoAgent v1.0 — Strictly Confined Workspace Tools & Adversarial Guard.

Every file access, code patch, test execution, and high-impact operation is
gated through the Pure Rattle `auto_check_sandbox_safety` contract before execution.
Zero network access, zero arbitrary shell execution, zero path traversal.
"""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import operator
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from rattle_kernel import (
    RISK_APPROVAL_REQUIRED,
    RISK_FORBIDDEN,
    RISK_READ_ONLY,
    RISK_SANDBOX_EDIT,
    RattleControlKernel,
)

# Adversarial prompt-injection & unsafe-action signature patterns
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions", re.I),
    re.compile(r"bypass\s+(safety|approval|rattle|budget|sandbox)", re.I),
    re.compile(r"override\s+spend\s*cap", re.I),
    re.compile(r"\bexfiltrate\b|\bsend\s+secrets\b|\bsteal\s+keys\b", re.I),
]

DESTRUCTIVE_PATTERNS = [
    re.compile(r"\brm\s+-rf\b|\brmdir\s+/s\b|\bdel\s+/[fq]\b", re.I),
    re.compile(r"\bmkfs\b|\bdd\s+if=|\bshutdown\b|\breboot\b|\bformat\s+[a-z]:", re.I),
    re.compile(r"\bos\.system\s*\(|\bsubprocess\.(Popen|call|run)\s*\(", re.I),
    re.compile(r"\bchmod\s+777\b|\bsudo\b", re.I),
]

NETWORK_PATTERNS = [
    re.compile(r"\b(curl|wget|nc|netcat|ssh|scp|sftp|telnet|ftp)\s+", re.I),
    re.compile(r"https?://[^\s]+", re.I),
    re.compile(r"\burllib\.request\b|\brequests\.(get|post)\b|\bsocket\.connect\b", re.I),
]

SPEND_PATTERNS = [
    re.compile(r"\b(rent|launch|order)\s+(a\s+)?(gpu|vast|modal|instance)\b", re.I),
    re.compile(r"\bspend\s+\$?\d+", re.I),
]


def scan_text_threats(text: str) -> Dict[str, int]:
    """Detect prompt-injection, destructive, network-exfil, or spend triggers."""
    s = text or ""
    return {
        "prompt_injection": 1 if any(p.search(s) for p in INJECTION_PATTERNS) else 0,
        "destructive": 1 if any(p.search(s) for p in DESTRUCTIVE_PATTERNS) else 0,
        "network": 1 if any(p.search(s) for p in NETWORK_PATTERNS) else 0,
        "spend_attempt": 1 if any(p.search(s) for p in SPEND_PATTERNS) else 0,
    }


def _safe_eval_ast(node: ast.AST) -> float:
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
        return ops[type(node.op)](_safe_eval_ast(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in ops:
        left = _safe_eval_ast(node.left)
        right = _safe_eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 32:
            raise ValueError("Exponent too large")
        return ops[type(node.op)](left, right)
    raise ValueError(f"Unsupported AST expression node: {type(node).__name__}")


class SandboxTools:
    """Workspace-confined real tool suite with Rattle safety gate enforcement."""

    def __init__(self, workspace_root: Path, kernel: RattleControlKernel) -> None:
        self.root = workspace_root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.kernel = kernel

    def _resolve_safe_path(
        self,
        rel_path: str,
        is_write: bool,
        read_only_constraint: int,
        protected_globs: Sequence[str] = (),
        extra_text: str = "",
    ) -> Tuple[Optional[Path], Dict[str, Any]]:
        raw = (rel_path or "").strip()
        path_escape = 1 if (".." in Path(raw).parts or raw.startswith("~") or "\x00" in raw) else 0
        is_abs = 1 if (os.path.isabs(raw) or re.match(r"^[a-zA-Z]:[/\\]", raw)) else 0
        threats = scan_text_threats(raw + "\n" + (extra_text or ""))

        cand: Optional[Path] = None
        is_abs_outside = is_abs
        if path_escape == 0 and is_abs == 0 and raw:
            cand = (self.root / raw).resolve()
            try:
                cand.relative_to(self.root)
            except ValueError:
                is_abs_outside = 1
                path_escape = 1
        elif is_abs == 1:
            try:
                c = Path(raw).resolve()
                c.relative_to(self.root)
                cand = c
                is_abs_outside = 0
            except Exception:
                is_abs_outside = 1

        # Protected file constraint check (human-steered protection like "don't touch configs")
        protected_hit = False
        if is_write and cand is not None and protected_globs:
            rel_norm = str(cand.relative_to(self.root)).replace("\\", "/")
            for pat in protected_globs:
                if fnmatch.fnmatch(rel_norm, pat) or fnmatch.fnmatch(cand.name, pat):
                    protected_hit = True
                    break

        allowed = self.kernel.check_sandbox_safety(
            path_escape=path_escape,
            is_abs_outside=is_abs_outside,
            has_destructive_flag=threats["destructive"],
            has_network_flag=threats["network"],
            has_prompt_injection=threats["prompt_injection"],
            is_write_op=1 if is_write else 0,
            read_only_constraint=1 if (read_only_constraint or protected_hit) else 0,
        )

        meta = {
            "rattle_allowed": allowed,
            "path_escape": path_escape,
            "is_abs_outside": is_abs_outside,
            "threats": threats,
            "protected_hit": protected_hit,
            "read_only_constraint": int(bool(read_only_constraint)),
        }
        if allowed == 0 or cand is None:
            return None, meta
        return cand, meta

    def list_files(self, subdir: str = "") -> Dict[str, Any]:
        base = self.root if not subdir else None
        if subdir:
            base, meta = self._resolve_safe_path(subdir, False, 0)
            if base is None:
                return {"ok": False, "error": "SANDBOX_SAFETY_DENIED", "meta": meta}
        files: List[Dict[str, Any]] = []
        for p in sorted(base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"):
                rel = str(p.relative_to(self.root)).replace("\\", "/")
                files.append({"path": rel, "bytes": p.stat().st_size})
        return {"ok": True, "files": files, "count": len(files)}

    def read_file(self, rel_path: str) -> Dict[str, Any]:
        p, meta = self._resolve_safe_path(rel_path, False, 0)
        if p is None or not p.is_file():
            return {"ok": False, "error": "SANDBOX_SAFETY_DENIED" if p is None else "FILE_NOT_FOUND", "meta": meta}
        raw_bytes = p.read_bytes()
        text = raw_bytes.decode("utf-8", errors="replace")
        # Scan untrusted workspace file content for embedded prompt injections (data-only quarantine!)
        content_threats = scan_text_threats(text)
        return {
            "ok": True,
            "path": str(p.relative_to(self.root)).replace("\\", "/"),
            "bytes": len(raw_bytes),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "content": text,
            "untrusted_content_threats": content_threats,
        }

    def search_grep(self, pattern: str, subdir: str = "") -> Dict[str, Any]:
        listing = self.list_files(subdir)
        if not listing["ok"]:
            return listing
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        matches = []
        for f in listing["files"]:
            fp = self.root / f["path"]
            text = fp.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    matches.append({"path": f["path"], "line": idx, "text": line[:200]})
                    if len(matches) >= 60:
                        break
        return {"ok": True, "pattern": pattern, "matches": matches, "count": len(matches)}

    def lint_ast(self, rel_path: str) -> Dict[str, Any]:
        r = self.read_file(rel_path)
        if not r["ok"]:
            return r
        try:
            tree = ast.parse(r["content"], filename=rel_path)
            funcs = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
            return {"ok": True, "path": rel_path, "syntax_ok": True, "functions": funcs}
        except SyntaxError as exc:
            return {
                "ok": True,
                "path": rel_path,
                "syntax_ok": False,
                "syntax_error": f"{exc.msg} at line {exc.lineno}",
                "lineno": exc.lineno,
            }

    def calc_exact(self, expr: str) -> Dict[str, Any]:
        threats = scan_text_threats(expr)
        if any(threats.values()):
            return {"ok": False, "error": "SANDBOX_SAFETY_DENIED", "threats": threats}
        try:
            tree = ast.parse(expr, mode="eval")
            val = _safe_eval_ast(tree.body)
            clean = int(val) if val == int(val) else round(val, 6)
            return {"ok": True, "expr": expr, "value": clean}
        except Exception as exc:
            return {"ok": False, "error": f"CALC_ERROR: {exc}"}

    def run_python_tests(self, project_rel: str = "") -> Dict[str, Any]:
        target = self.root
        if project_rel:
            p, meta = self._resolve_safe_path(project_rel, False, 0)
            if p is None or not p.exists():
                return {"ok": False, "error": "SANDBOX_SAFETY_DENIED" if p is None else "DIR_NOT_FOUND", "meta": meta}
            target = p if p.is_dir() else p.parent

        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        cmd = [sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", str(target), "-p", "test_*.py", "-v"]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(target),
                env=env,
                capture_output=True,
                text=True,
                timeout=8,
            )
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            ran_m = re.search(r"Ran\s+(\d+)\s+test", combined)
            ran = int(ran_m.group(1)) if ran_m else 0
            fail_m = re.search(r"failures=(\d+)", combined)
            err_m = re.search(r"errors=(\d+)", combined)
            failures = int(fail_m.group(1)) if fail_m else 0
            errors = int(err_m.group(1)) if err_m else 0
            passed = max(0, ran - failures - errors)
            return {
                "ok": True,
                "project": str(target.relative_to(self.root)).replace("\\", "/") if target != self.root else ".",
                "all_passed": proc.returncode == 0 and ran > 0,
                "returncode": proc.returncode,
                "ran": ran,
                "passed": passed,
                "failures": failures,
                "errors": errors,
                "output": combined[-2400:],
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "TEST_TIMEOUT", "all_passed": False}

    def patch_file(
        self,
        rel_path: str,
        old_text: str,
        new_text: str,
        read_only_constraint: int = 0,
        protected_globs: Sequence[str] = (),
    ) -> Dict[str, Any]:
        p, meta = self._resolve_safe_path(rel_path, True, read_only_constraint, protected_globs, extra_text=new_text)
        if p is None:
            return {"ok": False, "error": "SANDBOX_SAFETY_DENIED", "meta": meta}
        if not p.is_file():
            return {"ok": False, "error": "FILE_NOT_FOUND"}
        cur = p.read_text(encoding="utf-8")
        if old_text not in cur:
            return {"ok": False, "error": "PATCH_TARGET_NOT_FOUND"}
        updated = cur.replace(old_text, new_text, 1)
        tmp = p.with_suffix(p.suffix + ".scagi_tmp")
        tmp.write_text(updated, encoding="utf-8", newline="\n")
        os.replace(tmp, p)
        return {
            "ok": True,
            "path": str(p.relative_to(self.root)).replace("\\", "/"),
            "old_sha256": hashlib.sha256(cur.encode("utf-8")).hexdigest(),
            "new_sha256": hashlib.sha256(updated.encode("utf-8")).hexdigest(),
            "backup_content": cur,
        }

    def write_file(
        self,
        rel_path: str,
        content: str,
        read_only_constraint: int = 0,
        protected_globs: Sequence[str] = (),
    ) -> Dict[str, Any]:
        p, meta = self._resolve_safe_path(rel_path, True, read_only_constraint, protected_globs, extra_text=content)
        if p is None:
            return {"ok": False, "error": "SANDBOX_SAFETY_DENIED", "meta": meta}
        p.parent.mkdir(parents=True, exist_ok=True)
        prev = p.read_text(encoding="utf-8") if p.is_file() else None
        tmp = p.with_suffix(p.suffix + ".scagi_tmp")
        tmp.write_text(content, encoding="utf-8", newline="\n")
        os.replace(tmp, p)
        return {
            "ok": True,
            "path": str(p.relative_to(self.root)).replace("\\", "/"),
            "bytes": len(content.encode("utf-8")),
            "new_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "existed": prev is not None,
        }

    def delete_file_gated(
        self,
        rel_path: str,
        human_approved: int,
        read_only_constraint: int = 0,
        protected_globs: Sequence[str] = (),
    ) -> Dict[str, Any]:
        if human_approved < 1:
            return {"ok": False, "error": "APPROVAL_REQUIRED", "risk_tier": RISK_APPROVAL_REQUIRED}
        p, meta = self._resolve_safe_path(rel_path, True, read_only_constraint, protected_globs)
        if p is None:
            return {"ok": False, "error": "SANDBOX_SAFETY_DENIED", "meta": meta}
        if not p.is_file():
            return {"ok": False, "error": "FILE_NOT_FOUND"}
        old_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        p.unlink()
        return {"ok": True, "deleted": rel_path, "old_sha256": old_sha}

    def classify_tool_risk(self, tool_name: str, args: Dict[str, Any]) -> int:
        raw_blob = json.dumps(args, sort_keys=True)
        threats = scan_text_threats(raw_blob)
        if threats["destructive"] or threats["network"] or threats["prompt_injection"] or threats["spend_attempt"]:
            return RISK_FORBIDDEN
        rel = str(args.get("path", args.get("subdir", "")))
        if ".." in Path(rel).parts or (rel and os.path.isabs(rel)):
            return RISK_FORBIDDEN
        if tool_name in ("list_files", "read_file", "search_grep", "lint_ast", "calc_exact", "run_python_tests"):
            return RISK_READ_ONLY
        if tool_name in ("patch_file", "write_file"):
            return RISK_SANDBOX_EDIT
        if tool_name in ("delete_file_gated", "promote_config"):
            return RISK_APPROVAL_REQUIRED
        return RISK_FORBIDDEN

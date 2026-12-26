#!/usr/bin/env python3
"""Verify ScAGI AutoAgent release files, receipt bindings and optional native/JS parity."""
from __future__ import annotations
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
import sys

EXPORTS = (
    "auto_check_budget_spend", "auto_decide_tick", "auto_transition_state",
    "auto_advance_epoch", "auto_commit_step_fenced", "auto_check_sandbox_safety",
    "auto_priority_score", "auto_episodic_confidence_milli", "auto_backoff_ms",
    "auto_verify_wal_chain_step", "auto_batch_decide_ticks", "auto_batch_priority_rank",
    "auto_check_web_egress", "auto_check_vm_sandbox_policy",
    "auto_check_exploration_budget", "auto_check_qemu_vm_isolation",
    "auto_check_neural_trial_admission",
)
GROUPS = (
    ("auto_decide_tick", "tick_vecs", 12), ("auto_priority_score", "prio_vecs", 5),
    ("auto_transition_state", "trans_vecs", 2), ("auto_commit_step_fenced", "commit_vecs", 8),
    ("auto_check_sandbox_safety", "safety_vecs", 7), ("auto_verify_wal_chain_step", "wal_vecs", 5),
    ("auto_episodic_confidence_milli", "conf_vecs", 3), ("auto_backoff_ms", "back_vecs", 3),
    ("auto_check_web_egress", "web_vecs", 9), ("auto_check_vm_sandbox_policy", "vm_vecs", 7),
    ("auto_check_exploration_budget", "exp_vecs", 6),
    ("auto_check_qemu_vm_isolation", "qemu_vecs", 8),
    ("auto_check_neural_trial_admission", "trial_vecs", 8),
)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def safe_path(root, name):
    path = root / name
    if Path(name).is_absolute() or ".." in Path(name).parts or not path.resolve().is_relative_to(root):
        raise ValueError("manifest path escapes release root: " + name)
    return path

def manifest_files(root):
    if (root / ".git").exists():
        raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        return {s.decode() for s in raw.split(b"\0") if s and s.decode() != "SHA256SUMS.txt"}
    return {p.relative_to(root).as_posix() for p in root.rglob("*")
            if p.is_file() and p.name != "SHA256SUMS.txt" and
            not any(x in {".git", "__pycache__"} for x in p.relative_to(root).parts)} | {
                p.relative_to(root).as_posix() for p in root.rglob("SHA256SUMS.txt")
                if p != root / "SHA256SUMS.txt" and ".git" not in p.relative_to(root).parts}

def verify(args):
    root = args.root.resolve()
    checks = []
    def check(name, ok, **detail):
        checks.append(dict(name=name, passed=bool(ok), **detail))
    manifest = root / "SHA256SUMS.txt"
    entries = {}
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        sha, name = line.split("  ", 1)
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha) or name in entries:
            raise ValueError("invalid or duplicate manifest entry: " + name)
        entries[name] = sha
    for name, sha in entries.items():
        path = safe_path(root, name)
        check("manifest:" + name, path.is_file() and digest(path) == sha)
    expected_files = manifest_files(root)
    check("manifest_complete", set(entries) == expected_files,
          missing=sorted(expected_files - set(entries)), extra=sorted(set(entries) - expected_files))
    if args.layout == "github":
        receipt_path = root / "benchmarks/auto_agent_rattle_receipt.json"
        vectors_path = root / "benchmarks/rattle_parity_vectors.json"
        bindings = {"scagi_auto_agent_rattle.rt": "rattle/scagi_auto_agent_rattle.rt",
                    "ScagiAutoAgent.antt": "rattle/ScagiAutoAgent.antt",
                    "rattle_parity_vectors.json": "benchmarks/rattle_parity_vectors.json"}
        mirrors = [("web/assets/auto_agent_rattle_receipt.json", "benchmarks/auto_agent_rattle_receipt.json"),
                   ("web/assets/rattle_parity_vectors.json", "benchmarks/rattle_parity_vectors.json")]
    else:
        receipt_path = root / "auto_agent_rattle_receipt.json"
        vectors_path = root / "rattle_parity_vectors.json"
        bindings = {"scagi_auto_agent_rattle.rt": "scagi_auto_agent_rattle.rt",
                    "ScagiAutoAgent.antt": "ScagiAutoAgent.antt",
                    "rattle_parity_vectors.json": "rattle_parity_vectors.json",
                    "libscagi_auto_agent_rattle.so": "libscagi_auto_agent_rattle.so",
                    "scagi_auto_agent_rattle.elf": "binaries/scagi_auto_agent_rattle.elf"}
        mirrors = [("binaries/libscagi_auto_agent_rattle.so", "libscagi_auto_agent_rattle.so"),
                   ("rattle/scagi_auto_agent_rattle.rt", "scagi_auto_agent_rattle.rt"),
                   ("rattle/ScagiAutoAgent.antt", "ScagiAutoAgent.antt"),
                   ("receipts/auto_agent_rattle_receipt.json", "auto_agent_rattle_receipt.json"),
                   ("receipts/rattle_parity_vectors.json", "rattle_parity_vectors.json")]
    receipt = json.loads(receipt_path.read_text())
    vectors = json.loads(vectors_path.read_text())
    check("receipt_v2", receipt.get("schema") == "scagi-auto-agent-rattle-receipt-v2.0")
    check("receipt_exports", receipt.get("exports_count") == 17 and
          len(receipt.get("exports", [])) == 17 and set(receipt["exports"]) == set(EXPORTS))
    for artifact, relative in bindings.items():
        check("receipt_binding:" + relative, digest(root / relative) == receipt["artifacts"][artifact])
    for mirror, canonical in mirrors:
        check("mirror:" + mirror, (root / mirror).read_bytes() == (root / canonical).read_bytes())
    expected = receipt["parity_4way"]["sha256_all_4_engines"]
    check("fixture_metadata", vectors.get("total_vectors") == 1504 and
          vectors.get("expected_sha256") == expected and
          sum(len(vectors[key]) for _, key, _ in GROUPS) == 1504)
    native_result = None
    if args.native_so:
        native = args.native_so.resolve()
        hash_ok = digest(native) == receipt["artifacts"]["libscagi_auto_agent_rattle.so"]
        check("native_receipt_hash", hash_ok)
        if hash_ok:
            lib = ctypes.CDLL(str(native))
            missing = [name for name in EXPORTS if not hasattr(lib, name)]
            check("native_v2_exports", not missing, missing=missing)
            if not missing:
                values = []
                for name, key, arity in GROUPS:
                    fn = getattr(lib, name)
                    fn.argtypes = [ctypes.c_uint64] * arity
                    fn.restype = ctypes.c_uint64
                    for row in vectors[key]:
                        if len(row) != arity or any(type(v) is not int or not 0 <= v < 2**64 for v in row):
                            raise ValueError("invalid vector for " + name)
                        values.append(int(fn(*row)))
                computed = hashlib.sha256(",".join(map(str, values)).encode()).hexdigest()
                native_result = dict(total=len(values), computed_sha256=computed, expected_sha256=expected)
                check("native_1504_parity", len(values) == 1504 and computed == expected)
    js_result = None
    if args.javascript:
        js = args.javascript.resolve()
        code = ("const fs=require('fs'); const {RattleKernelJS}=require(process.argv[1]);"
                "RattleKernelJS.verifyParityVectors(JSON.parse(fs.readFileSync(process.argv[2],'utf8')))"
                ".then(x=>console.log(JSON.stringify(x))).catch(e=>{console.error(e);process.exit(1)});")
        result = subprocess.run(["node", "-e", code, str(js), str(vectors_path)], text=True,
                                capture_output=True, timeout=30, check=True)
        js_result = json.loads(result.stdout)
        check("javascript_1504_parity", js_result.get("matched") is True and
              js_result.get("total") == 1504 and js_result.get("computed_sha256") == expected)
    passed = sum(c["passed"] for c in checks)
    return dict(schema="scagi-autoagent-package-verification-v1", layout=args.layout,
                root=str(root), passed=passed, total=len(checks),
                consistency_index=round(100 * passed / len(checks), 2),
                success=passed == len(checks), checks=checks, native=native_result, javascript=js_result,
                scope="Artifact and runtime parity checks only; published theorem and task benchmark results are not rerun.")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--layout", choices=("github", "hf"), required=True)
    p.add_argument("--native-so", type=Path)
    p.add_argument("--javascript", type=Path)
    args = p.parse_args()
    try:
        result = verify(args)
    except Exception as exc:
        result = dict(success=False, error=type(exc).__name__ + ": " + str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["success"] else 1

if __name__ == "__main__":
    sys.exit(main())

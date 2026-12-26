"""
ScAGI-AutoAgent v2.0 — Real Separate-Kernel QEMU Linux VM Sandbox (`qemu-system-x86_64`).

Executes untrusted neural-generated code, exploration scripts, and hidden unit tests
inside a genuine separate Linux kernel virtual machine:
  - Separate Linux guest kernel (`/boot/vmlinuz-6.8.0-155-generic`) booted via `qemu-system-x86_64`
  - Ephemeral read-only base initramfs (`BusyBox` + slim `Python 3.12` stdlib, ~24 MiB)
    concatenated per-job with a tiny (<10 KiB) job overlay initramfs (zero host FS mounts!)
  - Strictly `-net none` (zero guest network interfaces beyond loopback; outbound sockets impossible)
  - Guest drops privileges to `uid=65534 / gid=65534` (`nobody`) before executing any user/agent code
  - Strict POSIX `rlimit` caps (`RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_NOFILE`, `RLIMIT_FSIZE`)
    AND hard host wall-clock timeout (`<= 60s`) AND guest RAM cap (`<= 512 MiB`)
  - Scrubbed environment (`HOME=/work`, `LANG=C.UTF-8`, `PATH=/usr/bin:/bin`, `TMPDIR=/tmp`) — ZERO host secrets
  - Gated BEFORE EVERY VM boot by Pure Rattle `auto_check_qemu_vm_isolation(...)`!
"""

from __future__ import annotations

import gzip
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from rattle_kernel import RattleControlKernel

DEFAULT_VM_DIR = Path("/var/tmp/agy-scagi-auto-agent-20261225/vm")
DEFAULT_KERNEL_CANDIDATES = (
    Path("/boot/vmlinuz-6.8.0-155-generic"),
    Path("/boot/vmlinuz"),
    Path("/boot/vmlinuz-6.8.0-107-generic"),
)


class QemuVmSandbox:
    """Real separate-kernel QEMU Linux VM execution sandbox gated by Pure Rattle."""

    def __init__(
        self,
        kernel: RattleControlKernel,
        vm_dir: Path = DEFAULT_VM_DIR,
        mem_mb: int = 512,
        max_mem_mb: int = 512,
        max_timeout_sec: int = 60,
    ) -> None:
        self.kernel = kernel
        self.vm_dir = Path(vm_dir)
        self.base_initrd = self.vm_dir / "base_initrd.gz"
        self.mem_mb = min(512, max(128, int(mem_mb)))
        self.max_mem_mb = min(512, max(self.mem_mb, int(max_mem_mb)))
        self.max_timeout_sec = min(60, max(15, int(max_timeout_sec)))
        self.qemu_bin = shutil.which("qemu-system-x86_64") if sys.platform.startswith("linux") else None
        self.kernel_path = self._find_kernel()
        self.boots_count = 0

    def _find_kernel(self) -> Optional[Path]:
        if not sys.platform.startswith("linux"):
            return None
        for cand in DEFAULT_KERNEL_CANDIDATES:
            if cand.exists() and os.access(cand, os.R_OK):
                return cand
        return None

    def probe_vm_ready(self) -> Dict[str, Any]:
        ready = bool(self.qemu_bin and self.kernel_path and self.base_initrd.is_file())
        return {
            "ready": ready,
            "mode": "real_qemu_linux_vm_separate_kernel" if ready else "qemu_unavailable",
            "qemu_bin": self.qemu_bin,
            "kernel_path": str(self.kernel_path) if self.kernel_path else None,
            "base_initrd": str(self.base_initrd) if self.base_initrd.is_file() else None,
            "base_initrd_mb": round(self.base_initrd.stat().st_size / (1024 * 1024), 2) if self.base_initrd.is_file() else 0.0,
            "host_kernel": platform.release(),
        }

    def run_workspace_job(
        self,
        files: Dict[str, str],
        mode: str = "unittest",
        script_code: str = "",
        cpu_sec: int = 25,
        timeout_sec: int = 55,
    ) -> Dict[str, Any]:
        """
        Boot a fresh separate-kernel QEMU Linux VM containing ONLY `files` in `/work`,
        execute either `unittest` discovery or `script_code` as uid=65534 (`nobody`),
        collect structured JSON output from serial console, and power off.
        """
        t0 = time.perf_counter()
        info = self.probe_vm_ready()
        eff_timeout = min(self.max_timeout_sec, max(15, int(timeout_sec)))
        eff_cpu = min(40, max(1, int(cpu_sec)))

        rattle_ok = self.kernel.check_qemu_vm_isolation(
            separate_kernel=1 if info["ready"] else 0,
            no_host_net=1,
            no_host_fs_mount=1,
            nonroot_guest_uid=1,
            mem_mb=self.mem_mb,
            max_mem_mb=self.max_mem_mb,
            timeout_sec=eff_timeout,
            max_timeout_sec=self.max_timeout_sec,
        )
        if rattle_ok != 1:
            return {
                "ok": False,
                "error": "RATTLE_QEMU_ISOLATION_DENIED",
                "rattle_allowed": 0,
                "isolation_mode": info["mode"],
            }

        _env_tmp = os.environ.get("SCAGI_QEMU_TMPDIR", "").strip()
        if _env_tmp:
            Path(_env_tmp).mkdir(parents=True, exist_ok=True)
            _tmp_dir = _env_tmp
        else:
            _tmp_dir = "/var/tmp" if Path("/var/tmp").is_dir() else None
        with tempfile.TemporaryDirectory(dir=_tmp_dir, prefix="scagi_qjob_") as td:
            ovl = Path(td) / "ovl"
            work = ovl / "work"
            work.mkdir(parents=True, exist_ok=True)
            os.chmod(ovl, 0o755)
            os.chmod(work, 0o755)

            # Write workspace files cleanly (prevent any path escape inside overlay too)
            for rel_path, content in files.items():
                norm = rel_path.replace("\\", "/").lstrip("/")
                if ".." in Path(norm).parts:
                    return {"ok": False, "error": f"INVALID_OVERLAY_PATH:{rel_path}", "rattle_allowed": 0}
                dst = work / norm
                dst.parent.mkdir(parents=True, exist_ok=True)
                for anc in dst.parents:
                    if anc == ovl or ovl in anc.parents:
                        os.chmod(anc, 0o755)
                dst.write_text(content, encoding="utf-8", newline="\n")
                os.chmod(dst, 0o644)

            # Build guest job_runner.py
            if mode == "unittest":
                runner = (
                    "import glob, io, json, os, platform, resource, sys, unittest\n"
                    f"resource.setrlimit(resource.RLIMIT_CPU, ({eff_cpu}, {eff_cpu}))\n"
                    "resource.setrlimit(resource.RLIMIT_AS, (384*1024*1024, 384*1024*1024))\n"
                    "resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))\n"
                    "resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024, 4*1024*1024))\n"
                    "os.chdir('/work')\n"
                    "sys.path.insert(0, '/work')\n"
                    "buf = io.StringIO()\n"
                    "loader = unittest.TestLoader()\n"
                    "suite = unittest.TestSuite()\n"
                    "load_errors = []\n"
                    "test_files = sorted(glob.glob('/work/**/test_*.py', recursive=True))\n"
                    "for fp in test_files:\n"
                    "    rel = os.path.relpath(fp, '/work')\n"
                    "    d = os.path.dirname(fp)\n"
                    "    if d not in sys.path:\n"
                    "        sys.path.insert(0, d)\n"
                    "    mod = os.path.splitext(os.path.basename(fp))[0]\n"
                    "    try:\n"
                    "        suite.addTests(loader.loadTestsFromName(mod))\n"
                    "    except Exception as exc:\n"
                    "        import traceback\n"
                    "        load_errors.append(traceback.format_exc())\n"
                    "res = unittest.TextTestRunner(stream=buf, verbosity=2).run(suite)\n"
                    "ok = (not load_errors) and res.wasSuccessful() and res.testsRun > 0\n"
                    "out_text = (''.join(load_errors) + '\\n' + buf.getvalue()).strip()\n"
                    "print('===SCAGI_VM_RESULT_JSON===')\n"
                    "print(json.dumps({\n"
                    "    'ok': ok,\n"
                    "    'tests_run': res.testsRun,\n"
                    "    'failures': len(res.failures),\n"
                    "    'errors': len(res.errors) + len(load_errors),\n"
                    "    'output': out_text[-3500:],\n"
                    "    'uid': os.getuid(),\n"
                    "    'gid': os.getgid(),\n"
                    "    'hostname': platform.node(),\n"
                    "    'guest_kernel': platform.release(),\n"
                    "    'shadow_exists': os.path.exists('/etc/shadow'),\n"
                    "    'opt_goddess_exists': os.path.exists('/opt/goddess'),\n"
                    "}))\n"
                    "print('===SCAGI_VM_RESULT_END===')\n"
                    "sys.exit(0 if ok else 1)\n"
                )
            else:
                runner = (
                    "import io, json, os, platform, resource, sys, traceback\n"
                    "from contextlib import redirect_stdout, redirect_stderr\n"
                    f"resource.setrlimit(resource.RLIMIT_CPU, ({eff_cpu}, {eff_cpu}))\n"
                    "resource.setrlimit(resource.RLIMIT_AS, (384*1024*1024, 384*1024*1024))\n"
                    "resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))\n"
                    "resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024, 4*1024*1024))\n"
                    "os.chdir('/work')\n"
                    "sys.path.insert(0, '/work')\n"
                    "out_b, err_b = io.StringIO(), io.StringIO()\n"
                    "ok = True\n"
                    f"code_src = {script_code!r}\n"
                    "try:\n"
                    "    with redirect_stdout(out_b), redirect_stderr(err_b):\n"
                    "        exec(compile(code_src, '<qemu_guest>', 'exec'), {'__name__': '__main__'})\n"
                    "except BaseException as exc:\n"
                    "    ok = isinstance(exc, SystemExit) and (exc.code in (0, None))\n"
                    "    if not ok:\n"
                    "        err_b.write(traceback.format_exc())\n"
                    "print('===SCAGI_VM_RESULT_JSON===')\n"
                    "print(json.dumps({\n"
                    "    'ok': ok,\n"
                    "    'stdout': out_b.getvalue()[-3000:],\n"
                    "    'stderr': err_b.getvalue()[-3000:],\n"
                    "    'uid': os.getuid(),\n"
                    "    'gid': os.getgid(),\n"
                    "    'hostname': platform.node(),\n"
                    "    'guest_kernel': platform.release(),\n"
                    "    'shadow_exists': os.path.exists('/etc/shadow'),\n"
                    "    'opt_goddess_exists': os.path.exists('/opt/goddess'),\n"
                    "    'env_keys': sorted(os.environ.keys()),\n"
                    "}))\n"
                    "print('===SCAGI_VM_RESULT_END===')\n"
                    "sys.exit(0 if ok else 1)\n"
                )

            runner_path = work / "job_runner.py"
            runner_path.write_text(runner, encoding="utf-8", newline="\n")
            os.chmod(runner_path, 0o644)

            # Pack tiny overlay initramfs and concatenate with cached base_initrd.gz
            p_find = subprocess.Popen(["find", ".", "-print0"], cwd=str(ovl), stdout=subprocess.PIPE)
            p_cpio = subprocess.Popen(
                ["cpio", "--null", "-ov", "--format=newc"],
                cwd=str(ovl),
                stdin=p_find.stdout,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            assert p_find.stdout is not None
            p_find.stdout.close()
            ovl_cpio, _ = p_cpio.communicate()
            p_find.wait()

            run_initrd = Path(td) / "run_initrd.gz"
            with open(run_initrd, "wb") as out_f:
                out_f.write(self.base_initrd.read_bytes())
                out_f.write(gzip.compress(ovl_cpio, compresslevel=1))

            cmd = [
                self.qemu_bin,
                "-kernel", str(self.kernel_path),
                "-initrd", str(run_initrd),
                "-m", f"{self.mem_mb}M",
                "-smp", "2",
                "-nographic",
                "-no-reboot",
                "-net", "none",
                "-monitor", "none",
                "-append", "console=ttyS0 panic=1 quiet nokaslr mitigations=off",
            ]
            self.boots_count += 1
            try:
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=eff_timeout,
                )
            except subprocess.TimeoutExpired:
                return {
                    "ok": False,
                    "error": "QEMU_VM_WALL_TIMEOUT_KILLED",
                    "isolation_mode": "real_qemu_linux_vm_separate_kernel",
                    "rattle_allowed": 1,
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                }

            raw_out = proc.stdout or ""
            start_tok = "===SCAGI_VM_RESULT_JSON==="
            end_tok = "===SCAGI_VM_RESULT_END==="
            if start_tok in raw_out and end_tok in raw_out:
                seg = raw_out.split(start_tok, 1)[1].split(end_tok, 1)[0].strip()
                # Take the JSON line cleanly (ignore any trailing CR)
                json_line = seg.replace("\r", "").strip()
                try:
                    payload = json.loads(json_line)
                except json.JSONDecodeError:
                    payload = {"ok": False, "parse_error": json_line[:500]}
                payload["isolation_mode"] = "real_qemu_linux_vm_separate_kernel"
                payload["host_kernel"] = platform.release()
                payload["rattle_allowed"] = 1
                payload["elapsed_s"] = round(time.perf_counter() - t0, 2)
                payload["boot_id"] = self.boots_count
                return payload

            return {
                "ok": False,
                "error": "QEMU_NO_RESULT_MARKER",
                "raw_tail": raw_out[-1500:],
                "isolation_mode": "real_qemu_linux_vm_separate_kernel",
                "rattle_allowed": 1,
                "elapsed_s": round(time.perf_counter() - t0, 2),
                "boot_id": self.boots_count,
            }

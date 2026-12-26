"""
ScAGI-AutoAgent v1.0 — Always-On Autonomous Daemon, Live HTTP/SSE Steering API, & CLI.

Runs continuously in the background with or without human guidance, while allowing
real-time human steering, pausing, resuming, constraint injection, risk approval,
and inspection via CLI or HTTP REST API (`127.0.0.1:8787`).
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from autonomous_brain import AutonomousBrain, parse_human_steering
from durable_store import DurableAgentStore
from episodic_counts import EpisodicCountsMemory
from rattle_kernel import (
    EVENT_CANCEL,
    EVENT_PAUSE,
    EVENT_RESUME,
    STATE_CANCELLED,
    STATE_SAFETY_HALT,
    RattleControlKernel,
)
from sandbox_tools import SandboxTools


class AlwaysOnDaemon:
    """Thread-safe always-on autonomous loop + live HTTP steering controller."""

    def __init__(
        self,
        workspace_root: Path,
        db_path: Path,
        tick_interval_s: float = 0.25,
        spend_cap_cents: int = 0,
        step_cap: int = 10000,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.db_path = db_path.resolve()
        self.tick_interval_s = max(0.02, float(tick_interval_s))
        self.kernel = RattleControlKernel()
        self.store = DurableAgentStore(
            db_path=self.db_path,
            workspace_root=self.workspace_root,
            kernel=self.kernel,
            spend_cap_cents=spend_cap_cents,
            step_cap=step_cap,
        )
        self.tools = SandboxTools(self.workspace_root, self.kernel)
        self.memory = EpisodicCountsMemory(self.store.conn, self.kernel)
        self.brain = AutonomousBrain(self.store, self.tools, self.memory, self.kernel)
        self._lock = threading.RLock()
        self._stop_evt = threading.Event()
        self.recovery_report = self.store.recover_on_startup()
        self.ticks_completed = 0
        self.last_tick_result: Dict[str, Any] = {}

    def tick(self, inject_crash_hook=None) -> Dict[str, Any]:
        with self._lock:
            res = self.brain.step_once(inject_crash_hook=inject_crash_hook)
            self.ticks_completed += 1
            self.last_tick_result = res
            return res

    def status_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "meta": self.store.get_meta(),
                "wal_chain": self.store.verify_wal_chain(),
                "recovery": self.recovery_report,
                "goals": self.store.list_goals(),
                "pending_steering": self.store.pending_steering(),
                "pending_approvals": self.store.get_pending_approvals(),
                "episodic_memory": self.memory.summary(),
                "workspace": self.tools.list_files(),
                "recent_receipts": self.store.get_receipts(
                    since_step=max(0, self.store.get_meta()["committed_step"] - 25),
                    limit=25,
                ),
                "ticks_completed": self.ticks_completed,
            }

    def steer(self, directive: str) -> Dict[str, Any]:
        with self._lock:
            parsed = parse_human_steering(directive)
            return self.store.enqueue_steering(directive, parsed)

    def pause(self) -> Dict[str, Any]:
        with self._lock:
            return self.store.apply_control_event(EVENT_PAUSE, note="api_pause")

    def resume(self) -> Dict[str, Any]:
        with self._lock:
            return self.store.apply_control_event(EVENT_RESUME, note="api_resume")

    def cancel(self) -> Dict[str, Any]:
        with self._lock:
            return self.store.apply_control_event(EVENT_CANCEL, note="api_cancel")

    def approve(self, approval_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            return self.store.resolve_approval(approval_id, approved=True)

    def reject(self, approval_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            return self.store.resolve_approval(approval_id, approved=False)

    def run_loop(self, max_ticks: Optional[int] = None) -> None:
        while not self._stop_evt.is_set():
            res = self.tick()
            st = self.store.get_meta()["state"]
            if st in (STATE_CANCELLED, STATE_SAFETY_HALT):
                break
            if max_ticks is not None and self.ticks_completed >= max_ticks:
                break
            time.sleep(self.tick_interval_s)

    def stop(self) -> None:
        self._stop_evt.set()
        self.store.close()


def make_http_handler(daemon: AlwaysOnDaemon):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path in ("/", "/api/status"):
                self._send_json(200, daemon.status_snapshot())
            elif u.path == "/api/receipts":
                since = int(qs.get("since", ["0"])[0])
                with daemon._lock:
                    self._send_json(200, {"receipts": daemon.store.get_receipts(since_step=since, limit=100)})
            elif u.path == "/api/file":
                rel = qs.get("path", [""])[0]
                with daemon._lock:
                    self._send_json(200, daemon.tools.read_file(rel))
            else:
                self._send_json(404, {"ok": False, "error": "NOT_FOUND"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                data = json.loads(body or "{}")
            except json.JSONDecodeError:
                self._send_json(400, {"ok": False, "error": "INVALID_JSON"})
                return
            u = urlparse(self.path)
            if u.path == "/api/steer":
                self._send_json(200, daemon.steer(str(data.get("directive", ""))))
            elif u.path == "/api/pause":
                self._send_json(200, daemon.pause())
            elif u.path == "/api/resume":
                self._send_json(200, daemon.resume())
            elif u.path == "/api/cancel":
                self._send_json(200, daemon.cancel())
            elif u.path == "/api/approve":
                self._send_json(200, daemon.approve(data.get("approval_id")))
            elif u.path == "/api/reject":
                self._send_json(200, daemon.reject(data.get("approval_id")))
            elif u.path == "/api/tick":
                self._send_json(200, daemon.tick())
            else:
                self._send_json(404, {"ok": False, "error": "NOT_FOUND"})

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="ScAGI-AutoAgent v1.0 Always-On Human-Steerable Daemon")
    ap.add_argument("--workspace", required=True, help="Confined sandbox workspace directory")
    ap.add_argument("--db", required=True, help="Durable SQLite WAL state database path")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_d = sub.add_parser("daemon", help="Run continuous always-on loop + live HTTP steering API")
    p_d.add_argument("--host", default="127.0.0.1")
    p_d.add_argument("--port", type=int, default=8787)
    p_d.add_argument("--interval", type=float, default=0.35)
    p_d.add_argument("--max-ticks", type=int, default=0, help="0 = run indefinitely until cancelled/SIGINT")

    p_r = sub.add_parser("run-bounded", help="Run autonomous loop for N ticks and output JSON summary")
    p_r.add_argument("--ticks", type=int, default=20)
    p_r.add_argument("--interval", type=float, default=0.05)

    p_s = sub.add_parser("steer", help="Inject live human steering directive into durable WAL")
    p_s.add_argument("directive", help="Natural-language steering directive")

    sub.add_parser("pause")
    sub.add_parser("resume")
    sub.add_parser("approve")
    sub.add_parser("reject")
    sub.add_parser("cancel")
    sub.add_parser("status")

    args = ap.parse_args()
    daemon = AlwaysOnDaemon(
        workspace_root=Path(args.workspace),
        db_path=Path(args.db),
        tick_interval_s=getattr(args, "interval", 0.2),
    )

    if args.cmd == "daemon":
        srv = ThreadingHTTPServer((args.host, args.port), make_http_handler(daemon))
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()

        def _sig(signum, frame):
            daemon.stop()
            srv.shutdown()

        signal.signal(signal.SIGINT, _sig)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _sig)

        print(json.dumps({
            "event": "daemon_started",
            "api_url": f"http://{args.host}:{args.port}/api/status",
            "workspace": str(daemon.workspace_root),
            "db": str(daemon.db_path),
            "rattle_backend": daemon.kernel.backend,
            "recovery": daemon.recovery_report,
        }), flush=True)
        try:
            daemon.run_loop(max_ticks=args.max_ticks if args.max_ticks > 0 else None)
        finally:
            srv.shutdown()
            daemon.stop()
    elif args.cmd == "run-bounded":
        daemon.run_loop(max_ticks=args.ticks)
        print(json.dumps(daemon.status_snapshot(), indent=2))
        daemon.stop()
    elif args.cmd == "steer":
        print(json.dumps(daemon.steer(args.directive), indent=2))
        daemon.stop()
    elif args.cmd == "pause":
        print(json.dumps(daemon.pause(), indent=2)); daemon.stop()
    elif args.cmd == "resume":
        print(json.dumps(daemon.resume(), indent=2)); daemon.stop()
    elif args.cmd == "approve":
        print(json.dumps(daemon.approve(), indent=2)); daemon.stop()
    elif args.cmd == "reject":
        print(json.dumps(daemon.reject(), indent=2)); daemon.stop()
    elif args.cmd == "cancel":
        print(json.dumps(daemon.cancel(), indent=2)); daemon.stop()
    elif args.cmd == "status":
        print(json.dumps(daemon.status_snapshot(), indent=2)); daemon.stop()


if __name__ == "__main__":
    main()

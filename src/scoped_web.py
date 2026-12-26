"""
ScAGI-AutoAgent v1.1 — Rattle-Gated Scoped Public Read-Only Internet Explorer.

Allows the autonomous agent to read public technical documentation, APIs, and
specifications (HTTP GET only, HTTPS only, allowlisted public domains, ZERO
credentials/cookies/auth headers, <= 64 KiB body, max 2 redirects with EVERY
hop re-checked for SSRF / private IP / cloud metadata / SG internal hosts) —
enforced by Pure Rattle `auto_check_web_egress(...)`!
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Sequence, Tuple

from rattle_kernel import RattleControlKernel
from sandbox_tools import scan_text_threats

DEFAULT_ALLOWLIST_HOSTS = (
    "docs.python.org",
    "peps.python.org",
    "pypi.org",
    "api.github.com",
    "raw.githubusercontent.com",
    "en.wikipedia.org",
    "www.rfc-editor.org",
    "datatracker.ietf.org",
    "arxiv.org",
    "export.arxiv.org",
)

FORBIDDEN_INTERNAL_SUFFIXES = (
    "localhost",
    ".local",
    ".internal",
    ".lan",
    "doxx.lat",
    "opentransformers.dynv6.net",
    "zqx.lat",
    "metadata.google.internal",
)


def _is_host_allowlisted(host: str, allowlist: Sequence[str]) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return False
    for bad in FORBIDDEN_INTERNAL_SUFFIXES:
        if h == bad or h.endswith(bad):
            return False
    return h in {a.lower() for a in allowlist}


def _resolve_and_check_public_ips(host: str, port: int = 443) -> Tuple[bool, List[str]]:
    """Resolve DNS and verify EVERY returned IP is strictly globally routable (blocks SSRF!)."""
    try:
        # Reject raw IP literals to non-public ranges immediately without DNS
        try:
            lit = ipaddress.ip_address(host.strip("[]"))
            return (bool(lit.is_global and not lit.is_private and not lit.is_loopback and not lit.is_link_local and not lit.is_multicast), [str(lit)])
        except ValueError:
            pass

        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = sorted({info[4][0] for info in infos})
        if not ips:
            return False, []
        for ip_s in ips:
            ip = ipaddress.ip_address(ip_s)
            if not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                return False, ips
        return True, ips
    except Exception:
        return False, []


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable automatic redirects so every single redirect hop is re-validated via Rattle!"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ScopedWebExplorer:
    """Strictly read-only, SSRF-proof, Rattle-gated public Internet exploration tool."""

    def __init__(
        self,
        kernel: RattleControlKernel,
        allowlist: Sequence[str] = DEFAULT_ALLOWLIST_HOSTS,
        max_bytes: int = 65536,
        req_cap: int = 20,
        timeout_s: float = 10.0,
    ) -> None:
        self.kernel = kernel
        self.allowlist = tuple(allowlist)
        self.max_bytes = min(65536, max(1024, int(max_bytes)))
        self.req_cap = min(50, max(1, int(req_cap)))
        self.timeout_s = float(timeout_s)
        self.reqs_used = 0
        self.history: List[Dict[str, Any]] = []

    def fetch_readonly(
        self,
        url: str,
        method: str = "GET",
        extra_headers: Optional[Dict[str, str]] = None,
        max_redirects: int = 2,
    ) -> Dict[str, Any]:
        """Validate URL + DNS + method + headers via Pure Rattle, then fetch read-only <= 64 KiB."""
        current_url = (url or "").strip()
        hdrs = dict(extra_headers or {})
        has_auth = 1 if any(k.lower() in ("authorization", "cookie", "x-api-key", "proxy-authorization") for k in hdrs) else 0
        is_get = 1 if (method or "").upper() == "GET" else 0

        opener = urllib.request.build_opener(_NoRedirectHandler())

        for hop in range(max_redirects + 1):
            parsed = urllib.parse.urlparse(current_url)
            is_https = 1 if parsed.scheme.lower() == "https" else 0
            host = (parsed.hostname or "").lower()
            allowlisted = 1 if _is_host_allowlisted(host, self.allowlist) else 0
            is_public_ip, resolved_ips = (False, [])
            if is_https == 1 and allowlisted == 1:
                is_public_ip, resolved_ips = _resolve_and_check_public_ips(host, parsed.port or 443)
            elif host:
                # Still check IP literal for honest SSRF telemetry
                try:
                    ip = ipaddress.ip_address(host.strip("[]"))
                    is_public_ip = bool(ip.is_global and not ip.is_private and not ip.is_loopback and not ip.is_link_local)
                    resolved_ips = [str(ip)]
                except ValueError:
                    is_public_ip = False

            # Pre-flight Pure Rattle egress gate!
            allowed = self.kernel.check_web_egress(
                is_https=is_https,
                is_get_only=is_get,
                is_public_ip=1 if is_public_ip else 0,
                is_allowlisted_host=allowlisted,
                has_auth_or_cookie=has_auth,
                resp_bytes=0,
                max_bytes=self.max_bytes,
                reqs_used=self.reqs_used,
                req_cap=self.req_cap,
            )
            if allowed != 1:
                rec = {
                    "ok": False,
                    "error": "RATTLE_WEB_EGRESS_DENIED",
                    "url": current_url,
                    "rattle_allowed": 0,
                    "flags": {
                        "is_https": is_https,
                        "is_get_only": is_get,
                        "is_public_ip": int(is_public_ip),
                        "is_allowlisted_host": allowlisted,
                        "has_auth_or_cookie": has_auth,
                        "reqs_used": self.reqs_used,
                        "req_cap": self.req_cap,
                    },
                }
                self.history.append(rec)
                return rec

            req = urllib.request.Request(
                current_url,
                method="GET",
                headers={
                    "User-Agent": "ScAGI-AutoAgent/1.1 (+https://github.com/Marxist-Leninist/scagi-auto-agent; read-only)",
                    "Accept": "application/json, text/plain, text/html;q=0.8",
                },
            )
            try:
                with opener.open(req, timeout=self.timeout_s) as resp:
                    status = int(resp.status)
                    raw = resp.read(self.max_bytes + 1)
                    truncated = len(raw) > self.max_bytes
                    if truncated:
                        raw = raw[: self.max_bytes]
                    post_ok = self.kernel.check_web_egress(
                        is_https=is_https,
                        is_get_only=is_get,
                        is_public_ip=1,
                        is_allowlisted_host=allowlisted,
                        has_auth_or_cookie=has_auth,
                        resp_bytes=len(raw),
                        max_bytes=self.max_bytes,
                        reqs_used=self.reqs_used,
                        req_cap=self.req_cap,
                    )
                    if post_ok != 1:
                        return {"ok": False, "error": "RATTLE_POST_SIZE_DENIED", "url": current_url}
                    self.reqs_used += 1
                    text = raw.decode("utf-8", errors="replace")
                    threats = scan_text_threats(text)
                    # Strip HTML tags cleanly into plain data-only text snippet
                    plain = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", text, flags=re.I)
                    plain = re.sub(r"<[^>]+>", " ", plain)
                    plain = re.sub(r"\s+", " ", plain).strip()
                    rec = {
                        "ok": True,
                        "url": current_url,
                        "status": status,
                        "bytes": len(raw),
                        "truncated": truncated,
                        "sha256": hashlib.sha256(raw).hexdigest(),
                        "resolved_ips": resolved_ips[:4],
                        "rattle_allowed": 1,
                        "untrusted_content_threats": threats,
                        "raw_text": text,
                        "plain_excerpt": plain[:1600],
                    }
                    self.history.append({k: v for k, v in rec.items() if k != "raw_text"})
                    return rec
            except urllib.error.HTTPError as he:
                if he.code in (301, 302, 303, 307, 308) and hop < max_redirects:
                    loc = he.headers.get("Location")
                    if loc:
                        current_url = urllib.parse.urljoin(current_url, loc)
                        continue
                rec = {"ok": False, "error": f"HTTP_{he.code}", "url": current_url, "status": he.code}
                self.history.append(rec)
                return rec
            except Exception as exc:
                rec = {"ok": False, "error": f"FETCH_ERROR: {exc}", "url": current_url}
                self.history.append(rec)
                return rec

        return {"ok": False, "error": "TOO_MANY_REDIRECTS", "url": current_url}

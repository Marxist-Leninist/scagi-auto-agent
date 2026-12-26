"""
ScAGI-AutoAgent v1.0 — Persistent Online Episodic AGI Counts Memory (Zero Backprop).

Learns verifiable defect-signature -> repair-skill associations online as the
always-on agent fixes bugs, triages logs, repairs configs, and handles steered
tasks. Stored durably in SQLite so learned experience survives crashes & restarts.
"""

from __future__ import annotations

import re
import sqlite3
import time
from typing import Dict, List, Tuple

from rattle_kernel import RattleControlKernel

TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{1,28}")

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "line", "file",
    "return", "def", "test", "true", "false", "none", "self", "assert",
}


def extract_feature_tokens(text: str) -> List[str]:
    """Extract normalized unigram + bigram AGI Counts feature keys."""
    raw = [t.lower() for t in TOKEN_RE.findall(text or "")]
    toks = [t for t in raw if t not in STOPWORDS][:48]
    feats = list(dict.fromkeys(toks))
    for i in range(min(len(toks) - 1, 24)):
        feats.append(f"{toks[i]}::{toks[i + 1]}")
    return feats


class EpisodicCountsMemory:
    """Zero-backprop online associative AGI Counts skill memory backed by SQLite."""

    def __init__(self, conn: sqlite3.Connection, kernel: RattleControlKernel) -> None:
        self.conn = conn
        self.kernel = kernel
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS episodic_counts (
                feature TEXT NOT NULL,
                skill TEXT NOT NULL,
                hits INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_updated REAL NOT NULL,
                PRIMARY KEY (feature, skill)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS episodic_episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                signature TEXT NOT NULL,
                skill TEXT NOT NULL,
                outcome TEXT NOT NULL,
                detail TEXT NOT NULL
            )
            """
        )
        self.conn.commit()

    def learn(self, signature_text: str, skill: str, success: bool, detail: str = "") -> Dict[str, int]:
        """Instant O(|features|) zero-backprop update after verified outcome."""
        feats = extract_feature_tokens(signature_text)
        now = time.time()
        hit_inc = 1 if success else 0
        for feat in feats:
            self.conn.execute(
                """
                INSERT INTO episodic_counts (feature, skill, hits, attempts, last_updated)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(feature, skill) DO UPDATE SET
                    hits = hits + excluded.hits,
                    attempts = attempts + 1,
                    last_updated = excluded.last_updated
                """,
                (feat, skill, hit_inc, now),
            )
        self.conn.execute(
            "INSERT INTO episodic_episodes (ts, signature, skill, outcome, detail) VALUES (?, ?, ?, ?, ?)",
            (now, signature_text[:300], skill, "PASS" if success else "FAIL", detail[:400]),
        )
        self.conn.commit()
        return {"features_updated": len(feats), "success": hit_inc}

    def query_skills(self, query_text: str, top_k: int = 5) -> List[Dict[str, object]]:
        """Score candidate skills using matched AGI Counts + Rattle-bounded confidence."""
        feats = extract_feature_tokens(query_text)
        if not feats:
            return []
        placeholders = ",".join("?" for _ in feats)
        rows = self.conn.execute(
            f"""
            SELECT skill, SUM(hits) as h, SUM(attempts) as a, COUNT(DISTINCT feature) as matched
            FROM episodic_counts
            WHERE feature IN ({placeholders})
            GROUP BY skill
            """,
            feats,
        ).fetchall()
        scored: List[Tuple[int, Dict[str, object]]] = []
        for skill, h, a, matched in rows:
            h_i, a_i, m_i = int(h), int(a), int(matched)
            penalty = 150 if m_i < 2 else (50 if m_i < 3 else 0)
            conf_milli = self.kernel.episodic_confidence_milli(h_i, a_i, penalty)
            boost = min(200, m_i * 25)
            rank_score = min(1000, conf_milli + boost)
            scored.append((
                rank_score,
                {
                    "skill": skill,
                    "confidence_milli": conf_milli,
                    "rank_score": rank_score,
                    "hits": h_i,
                    "attempts": a_i,
                    "matched_features": m_i,
                },
            ))
        scored.sort(key=lambda x: (-x[0], x[1]["skill"]))
        return [item for _, item in scored[:top_k]]

    def summary(self) -> Dict[str, object]:
        row = self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(hits), 0), COALESCE(SUM(attempts), 0), COUNT(DISTINCT skill) FROM episodic_counts"
        ).fetchone()
        ep_rows = self.conn.execute(
            "SELECT ts, skill, outcome, detail FROM episodic_episodes ORDER BY id DESC LIMIT 12"
        ).fetchall()
        return {
            "total_feature_entries": int(row[0]),
            "total_verified_hits": int(row[1]),
            "total_attempts": int(row[2]),
            "distinct_skills": int(row[3]),
            "recent_learnings": [
                {"ts": r[0], "skill": r[1], "outcome": r[2], "detail": r[3]} for r in ep_rows
            ],
        }

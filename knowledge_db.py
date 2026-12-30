"""
Lightweight SQLite Knowledge Base for the Villager Idea Bot.
Stores:
  - arabic_vocab (word -> meaning + source)
  - idea_history (last published ideas for TF-IDF semantic deduplication)
  - concept_memory (self-awareness relations learned from Minecraft Wiki)
Also includes an optional, zero-secret GitHub Contents API backup helper
that activates ONLY when GITHUB_TOKEN is set in the environment.
"""

import base64
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request

DB_PATH = os.environ.get("VILLAGER_DB_PATH", "villager_memory.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS arabic_vocab (
            word TEXT PRIMARY KEY,
            meaning TEXT NOT NULL,
            source TEXT DEFAULT 'curated',
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS idea_history (
            idea_id TEXT PRIMARY KEY,
            item_key TEXT NOT NULL,
            action_key TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS concept_memory (
            concept_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            relation TEXT NOT NULL,
            thought_ar TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    return conn


def init_db() -> None:
    try:
        with _connect() as conn:
            conn.commit()
    except Exception:
        pass


def sync_vocab_from_dict(vocab: dict[str, str], source: str = "curated") -> int:
    if not isinstance(vocab, dict) or not vocab:
        return 0
    now = time.time()
    rows = [
        (str(w).strip(), str(m).strip(), source, now)
        for w, m in vocab.items()
        if w and m and str(w).strip() != str(m).strip()
    ]
    if not rows:
        return 0
    try:
        with _connect() as conn:
            conn.executemany(
                """
                INSERT INTO arabic_vocab (word, meaning, source, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(word) DO UPDATE SET
                    meaning = excluded.meaning,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            conn.commit()
        return len(rows)
    except Exception:
        return 0


def sync_concepts_from_dict(concepts: dict[str, dict]) -> int:
    if not isinstance(concepts, dict) or not concepts:
        return 0
    now = time.time()
    rows = []
    for k, v in concepts.items():
        if not isinstance(v, dict):
            continue
        rows.append(
            (
                str(k),
                str(v.get("title") or k),
                str(v.get("relation") or "tool"),
                str(v.get("thought_ar") or ""),
                now,
            )
        )
    if not rows:
        return 0
    try:
        with _connect() as conn:
            conn.executemany(
                """
                INSERT INTO concept_memory (concept_key, title, relation, thought_ar, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(concept_key) DO UPDATE SET
                    title = excluded.title,
                    relation = excluded.relation,
                    thought_ar = excluded.thought_ar,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            conn.commit()
        return len(rows)
    except Exception:
        return 0


def record_idea(idea_id: str, item_key: str, action_key: str, text: str, max_rows: int = 200) -> None:
    if not idea_id or not text:
        return
    try:
        with _connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO idea_history (idea_id, item_key, action_key, text, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(idea_id), str(item_key), str(action_key), str(text), time.time()),
            )
            # Keep DB compact: retain only the newest `max_rows` ideas
            conn.execute(
                """
                DELETE FROM idea_history
                WHERE idea_id NOT IN (
                    SELECT idea_id FROM idea_history ORDER BY created_at DESC LIMIT ?
                )
                """,
                (int(max_rows),),
            )
            conn.commit()
    except Exception:
        pass


def get_recent_idea_texts(limit: int = 50) -> list[str]:
    try:
        with _connect() as conn:
            cur = conn.execute(
                "SELECT text FROM idea_history ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            )
            return [str(r[0]) for r in cur.fetchall() if r and r[0]]
    except Exception:
        return []


def get_stats() -> dict[str, int]:
    try:
        with _connect() as conn:
            v_cnt = conn.execute("SELECT COUNT(*) FROM arabic_vocab").fetchone()[0]
            i_cnt = conn.execute("SELECT COUNT(*) FROM idea_history").fetchone()[0]
            c_cnt = conn.execute("SELECT COUNT(*) FROM concept_memory").fetchone()[0]
            return {"vocab": int(v_cnt), "ideas": int(i_cnt), "concepts": int(c_cnt)}
    except Exception:
        return {"vocab": 0, "ideas": 0, "concepts": 0}


def backup_json_to_github(
    local_path: str,
    repo_path: str,
    commit_message: str = "chore: auto-backup villager memory",
) -> bool:
    """Optional persistent state backup to GitHub Contents API.
    Safely does nothing unless GITHUB_TOKEN and GITHUB_REPO env vars are configured.
    """
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPO", "").strip()
    branch = os.environ.get("GITHUB_BRANCH", "main").strip()
    if not token or not repo or not os.path.exists(local_path):
        return False

    try:
        with open(local_path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("ascii")

        api_url = f"https://api.github.com/repos/{repo}/contents/{repo_path}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "villager-idea-bot",
            "Content-Type": "application/json",
        }

        sha = ""
        try:
            get_req = urllib.request.Request(f"{api_url}?ref={branch}", headers=headers)
            with urllib.request.urlopen(get_req, timeout=12) as resp:
                existing = json.loads(resp.read().decode("utf-8"))
                sha = str(existing.get("sha") or "")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                return False

        payload = {"message": commit_message, "content": encoded, "branch": branch}
        if sha:
            payload["sha"] = sha

        put_req = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="PUT",
        )
        with urllib.request.urlopen(put_req, timeout=15) as resp:
            return resp.status in (200, 201)
    except Exception:
        return False

"""Chỉ mục ngữ cảnh của các dự án, theo cách làm của context-mode: nội dung đầy đủ nằm trong SQLite trên máy,
agent chỉ nhận phần khớp với điều nó hỏi.

Mỗi tệp ngữ cảnh, phiên chat hay kết quả lệnh là một nguồn. Nguồn được cắt thành đoạn tối đa 4.096 byte, không
cắt ngang một mục Markdown hay một khối mã vừa đoạn. Mỗi đoạn vào hai bảng FTS5: bảng từ (tìm theo từ, không
phân biệt dấu tiếng Việt) và bảng trigram (tìm theo một phần của tên, đường dẫn). Kết quả của hai bảng được xếp
hạng bằng BM25 rồi gộp bằng Reciprocal Rank Fusion.
"""
import hashlib
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
import unicodedata
from contextlib import closing
from pathlib import Path

from .backup import mask_secrets

MAX_CHUNK_BYTES = 4096
SNIPPET_MAX_BYTES = 800
OUTPUT_CAP = 16384
STATE_BUDGET = 2048
RRF_K = 60
EXEC_TIMEOUT = 600
SYNCED = ("context", "chat", "shared", "global")  # kinds that mirror the backup; the others are added by tools
PRELOAD = ("NODE_OPTIONS", "PYTHONSTARTUP", "PYTHONINSPECT", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "BASH_ENV", "ENV")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, project TEXT NOT NULL, label TEXT NOT NULL,
    kind TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', bytes INTEGER NOT NULL, hash TEXT NOT NULL,
    indexed_at INTEGER NOT NULL, UNIQUE(project, label));
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, seq INTEGER NOT NULL,
    heading TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_source ON chunks(source_id);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(folded, tokenize='porter unicode61');
CREATE VIRTUAL TABLE IF NOT EXISTS grams USING fts5(folded, tokenize='trigram');
CREATE TABLE IF NOT EXISTS usage(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


def fold(text):
    """Lower-case text without Vietnamese marks, one character per character, so offsets match the original."""
    return "".join("d" if char in "đĐ" else unicodedata.normalize("NFD", char)[0] for char in text).lower()


def size(text):
    return len(text.encode("utf-8"))


def clip(text, limit):
    """The text cut to at most limit bytes, on a character boundary."""
    data = text.encode("utf-8")
    return text if len(data) <= limit else data[:limit].decode("utf-8", errors="ignore")


def chunk(text):
    """Split Markdown into (heading, body) pieces of at most MAX_CHUNK_BYTES.
    A piece stays inside one heading section, and a code block that fits stays whole."""
    sections, heading, lines, fenced = [], "", [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"#{1,6} ", line):
            if any(part.strip() for part in lines):
                sections.append((heading, lines))
            heading, lines = line.lstrip("# ").strip(), []
        lines.append(line)
    if any(part.strip() for part in lines):
        sections.append((heading, lines))

    pieces = []
    for heading, lines in sections:
        blocks, block, fenced = [], [], False
        for line in lines:  # A block is a paragraph or a whole fenced code block.
            if line.lstrip().startswith("```"):
                fenced = not fenced
            block.append(line)
            if not fenced and not line.strip():
                blocks.append("\n".join(block))
                block = []
        if block:
            blocks.append("\n".join(block))
        current = ""
        for block in blocks:
            while size(block) > MAX_CHUNK_BYTES:  # One block larger than a chunk is cut by size.
                head = clip(block, MAX_CHUNK_BYTES)
                if current.strip():
                    pieces.append((heading, current))
                pieces.append((heading, head))
                current, block = "", block[len(head):]
            if current and size(current) + size(block) + 1 > MAX_CHUNK_BYTES:
                pieces.append((heading, current))
                current = ""
            current = current + "\n" + block if current else block
        if current.strip():
            pieces.append((heading, current))
    return [(heading, body.strip("\n")) for heading, body in pieces]


class Index:
    def __init__(self, data_dir):
        self.file = Path(data_dir) / "context.db"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.open()) as db, db:
            db.executescript(SCHEMA)

    def open(self):
        db = sqlite3.connect(self.file, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def count(self, db, **amounts):
        for key, value in amounts.items():
            db.execute("INSERT INTO usage VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = value + ?", (key, value, value))

    def remove(self, db, source_ids):
        for source_id in source_ids:
            rows = [row["id"] for row in db.execute("SELECT id FROM chunks WHERE source_id = ?", (source_id,))]
            marks = ",".join("?" * len(rows))
            db.execute(f"DELETE FROM words WHERE rowid IN ({marks})", rows)
            db.execute(f"DELETE FROM grams WHERE rowid IN ({marks})", rows)
            db.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
            db.execute("DELETE FROM sources WHERE id = ?", (source_id,))

    def add(self, db, project, label, kind, text, title=""):
        """Index one source, replacing an older copy. Returns the number of chunks, or None when it did not change."""
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
        old = db.execute("SELECT id, hash FROM sources WHERE project = ? AND label = ?", (project, label)).fetchone()
        if old and old["hash"] == digest:
            return None
        if old:
            self.remove(db, [old["id"]])
        source_id = db.execute(
            "INSERT INTO sources(project, label, kind, title, bytes, hash, indexed_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (project, label, kind, title, size(text), digest, int(time.time() * 1000))).lastrowid
        pieces = chunk(text)
        for seq, (heading, body) in enumerate(pieces):
            row = db.execute("INSERT INTO chunks(source_id, seq, heading, body) VALUES(?, ?, ?, ?)",
                             (source_id, seq, heading, body)).lastrowid
            folded = fold(heading + "\n" + body)
            db.execute("INSERT INTO words(rowid, folded) VALUES(?, ?)", (row, folded))
            db.execute("INSERT INTO grams(rowid, folded) VALUES(?, ?)", (row, folded))
        return len(pieces)

    def index_text(self, project, label, text, kind="manual", title=""):
        with closing(self.open()) as db, db:
            return self.add(db, project, label, kind, text, title) or 0

    def sync(self, files):
        """Make the index mirror the backed-up files: [(project, label, kind, title, path)]. Returns (indexed, removed)."""
        with closing(self.open()) as db, db:
            marks = ",".join("?" * len(SYNCED))
            known = {(row["project"], row["label"]): row["id"]
                     for row in db.execute(f"SELECT id, project, label FROM sources WHERE kind IN ({marks})", SYNCED)}
            indexed = 0
            for project, label, kind, title, path in files:
                known.pop((project, label), None)
                try:
                    text = Path(path).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                indexed += self.add(db, project, label, kind, text, title) is not None
            self.remove(db, known.values())
            return indexed, len(known)

    def search(self, queries, project=None, limit=5, count=True):
        """The best-matching chunks for each query: [{query, hits: [{project, label, kind, title, heading, seq, snippet}]}].
        count adds the search to the usage figures; the web page's own searches are left out of them."""
        results, raw, returned = [], 0, 0
        with closing(self.open()) as db, db:
            for query in [query.strip() for query in queries if isinstance(query, str) and query.strip()][:8]:
                folded = fold(query)
                terms = re.findall(r"\w+", folded)
                scores = {}
                # Every word must be in the chunk. The trigram table adds matches inside longer names
                # (OtpTok in verifyOtpToken) and exact phrases.
                searches = [("words", " ".join(f'"{term}"' for term in terms))] if terms else []
                phrase = folded.replace('"', " ").strip()
                if len(phrase) >= 3:
                    searches.append(("grams", f'"{phrase}"'))
                # When no chunk holds every word of a longer question, one word may be missing.
                loose = [("words", " ".join(f'"{term}"' for term in terms[:skip] + terms[skip + 1:]))
                         for skip in range(len(terms))] if len(terms) >= 3 else []
                scope = (" AND rowid IN (SELECT c.id FROM chunks c JOIN sources s ON s.id = c.source_id "
                         "WHERE s.project = ?)") if project else ""
                for table, match in searches:
                    try:
                        rows = db.execute(f"SELECT rowid FROM {table} WHERE {table} MATCH ?{scope} "
                                          f"ORDER BY bm25({table}) LIMIT 40", (match, project) if project else (match,)).fetchall()
                    except sqlite3.OperationalError:
                        continue
                    for rank, row in enumerate(rows):
                        scores[row["rowid"]] = scores.get(row["rowid"], 0) + 1 / (RRF_K + rank + 1)
                    if table == "grams" and not scores:
                        searches += loose
                hits, seen = [], set()
                for row_id in sorted(scores, key=scores.get, reverse=True):
                    row = db.execute(
                        "SELECT c.seq, c.heading, c.body, s.project, s.label, s.kind, s.title, s.bytes FROM chunks c "
                        "JOIN sources s ON s.id = c.source_id WHERE c.id = ?", (row_id,)).fetchone()
                    if not row:
                        continue
                    hits.append({"project": row["project"], "label": row["label"], "kind": row["kind"],
                                 "title": row["title"], "heading": row["heading"], "seq": row["seq"],
                                 "snippet": snippet(row["body"], [folded, *terms])})
                    if (row["project"], row["label"]) not in seen:  # The agent would have read the whole source once.
                        seen.add((row["project"], row["label"]))
                        raw += row["bytes"]
                    if len(hits) >= limit:
                        break
                results.append({"query": query, "hits": hits})
                returned += sum(size(hit["snippet"]) for hit in hits)
            if count:
                self.count(db, searches=len(results), raw=raw, returned=returned)
        return results

    def sources(self, project=None):
        with closing(self.open()) as db:
            rows = db.execute("SELECT s.project, s.label, s.kind, s.title, s.bytes, s.indexed_at, COUNT(c.id) AS chunks "
                              "FROM sources s LEFT JOIN chunks c ON c.source_id = s.id "
                              + ("WHERE s.project = ? " if project else "") + "GROUP BY s.id ORDER BY s.indexed_at DESC",
                              (project,) if project else ()).fetchall()
        return [dict(row) for row in rows]

    def chunks_of(self, project, label):
        with closing(self.open()) as db:
            rows = db.execute("SELECT c.heading, c.body FROM chunks c JOIN sources s ON s.id = c.source_id "
                              "WHERE s.project = ? AND s.label = ? ORDER BY c.seq", (project, label)).fetchall()
        return [(row["heading"], row["body"]) for row in rows]

    def stats(self):
        with closing(self.open()) as db:
            usage = {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM usage")}
            projects = [dict(row) for row in db.execute(
                "SELECT s.project, COUNT(DISTINCT s.id) AS sources, COUNT(c.id) AS chunks, "
                "(SELECT SUM(bytes) FROM sources WHERE project = s.project) AS bytes "
                "FROM sources s LEFT JOIN chunks c ON c.source_id = s.id GROUP BY s.project ORDER BY s.project")]
        raw, returned = usage.get("raw", 0), usage.get("returned", 0)
        return {"sources": sum(row["sources"] for row in projects), "chunks": sum(row["chunks"] for row in projects),
                "bytes": sum(row["bytes"] or 0 for row in projects), "projects": projects,
                "searches": usage.get("searches", 0), "runs": usage.get("runs", 0), "raw": raw, "returned": returned,
                "keptOut": round(100 * (1 - returned / raw), 1) if raw else 0, "file": str(self.file)}

    def purge(self, project=None, label=None, kinds=()):
        """Delete indexed data for one source, one project, some kinds, or everything. Returns how many sources went."""
        with closing(self.open()) as db, db:
            where, values = [], list(kinds)
            if kinds:
                where.append("kind IN (" + ",".join("?" * len(kinds)) + ")")
            for column, value in (("project", project), ("label", label)):
                if value:
                    where.append(f"{column} = ?")
                    values.append(value)
            ids = [row["id"] for row in db.execute(
                "SELECT id FROM sources" + (" WHERE " + " AND ".join(where) if where else ""), values)]
            self.remove(db, ids)
            return len(ids)

    def run(self, cwd, language, code, intent="", timeout=120, project=""):
        """Run a shell command or a Python script in a project folder. Only what it prints comes back, capped at
        OUTPUT_CAP; larger output is indexed whole and the reply holds the parts that match the intent."""
        programs = {"shell": ["/bin/sh", "-c", code], "python": [sys.executable, "-c", code]}
        if language not in programs or not isinstance(code, str) or not code.strip():
            raise ValueError("Cần language là shell hoặc python, và code không rỗng.")
        env = {key: value for key, value in os.environ.items() if key not in PRELOAD}
        started = time.time()
        limit = max(1, min(timeout if isinstance(timeout, int) else 120, EXEC_TIMEOUT))
        child = subprocess.Popen(programs[language], cwd=str(cwd), env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace",
                                 start_new_session=True)
        try:
            output, code_text = child.communicate(timeout=limit)[0], ""
        except subprocess.TimeoutExpired:
            try:  # The command runs in its own process group, so whatever it started stops with it.
                os.killpg(child.pid, signal.SIGKILL)
            except OSError:
                pass
            output, code_text = child.communicate()[0], f"dừng sau {limit} giây"
        code_text = code_text or f"exit {child.returncode}"
        output = mask_secrets(output or "")[0]  # Keys printed by a command stay out of the index and the reply.
        total = size(output)
        if total <= OUTPUT_CAP:
            reply = output
        else:
            label = f"output/{time.strftime('%Y%m%d-%H%M%S')}-{hashlib.sha1(code.encode()).hexdigest()[:6]}"
            self.index_text(project, label, output, "output", clip(" ".join(code.split()), 80))
            hits = self.search([intent], project, 4, count=False)[0]["hits"] if intent.strip() else []
            hits = [hit for hit in hits if hit["label"] == label]
            parts = [hit["snippet"] for hit in hits] or [clip(output, 2000), "…", output[-1500:]]
            reply = "\n---\n".join(parts) + f'\n\n[Đầu ra đầy đủ ({total} B) đã vào chỉ mục: {label}. Tìm thêm bằng ctx_search.]'
        with closing(self.open()) as db, db:
            self.count(db, runs=1, raw=total, returned=size(reply))
        return f"{code_text} · {total} B · {round(time.time() - started, 1)} giây\n{reply}"


def snippet(body, terms):
    """The part of the chunk around the first matching term, at most SNIPPET_MAX_BYTES."""
    folded = fold(body)
    places = [folded.find(term) for term in terms if term and folded.find(term) >= 0]
    start = max(0, min(places) - 200) if places else 0
    if start:
        start = body.rfind("\n", 0, start + 120) + 1 or start
    text = clip(body[start:], SNIPPET_MAX_BYTES)
    return ("… " if start else "") + text.strip() + (" …" if start + len(text) < len(body) else "")

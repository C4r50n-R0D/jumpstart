"""The graph: things (nodes), how they connect (edges) and searchable text (chunks).

Everything lives in one SQLite file inside the workspace. Rows imported from
files are rebuilt on every sync (origin 'import', or 'notes' for the person's
notes, see notes.py). Rows a person asked for (engagements, tasks,
opportunities) have origin 'user' and survive it.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import deque
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
  date TEXT, props TEXT NOT NULL DEFAULT '{}', source TEXT, origin TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS nodes_type_date ON nodes(type, date);
CREATE TABLE IF NOT EXISTS edges (
  src TEXT NOT NULL, rel TEXT NOT NULL, dst TEXT NOT NULL,
  origin TEXT NOT NULL, PRIMARY KEY (src, rel, dst));
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
  text, node_id UNINDEXED, origin UNINDEXED, tokenize = 'porter unicode61');
"""

STOP = set(
    "a an and are as at be been by can do does for from has have how i in into is it its "
    "me my of on or our please shall should must that the their them then there these they "
    "this to was we were what when where which who will with you your not any all each "
    "provide provided required include including proposer proposers applicant applicants "
    "contractor respondent organization agency service services".split()
)


def words(text: str) -> list[str]:
    """Meaningful words of a text, in order, without repeats."""
    found = re.findall(r"\w+", text.lower())
    return list(dict.fromkeys(w for w in found if len(w) > 1 and w not in STOP))


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, failed, *_):
        if failed:
            self.db.rollback()
        else:
            self.db.commit()
        self.db.close()

    # -- writing -----------------------------------------------------------

    def clear(self, origin: str) -> None:
        for table in ("nodes", "edges", "chunks"):
            self.db.execute(f"DELETE FROM {table} WHERE origin = ?", (origin,))

    def put(self, id, type, name, date=None, source=None, origin="import", **props) -> str:
        self.db.execute(
            "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?,?)",
            (id, type, name, date, json.dumps(props), source, origin),
        )
        return id

    def link(self, src, rel, dst, origin="import") -> None:
        if src != dst:
            self.db.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?,?)", (src, rel, dst, origin))

    def add_text(self, node_id, text, origin="import") -> None:
        if text.strip():
            self.db.execute("INSERT INTO chunks VALUES (?,?,?)", (text.strip(), node_id, origin))

    def set_meta(self, key, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    # -- reading -----------------------------------------------------------

    def meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def _node(row) -> dict:
        out = {"id": row["id"], "type": row["type"], "name": row["name"]}
        if row["date"]:
            out["date"] = row["date"]
        if row["source"]:
            out["source"] = row["source"]
        out.update(json.loads(row["props"]))
        return out

    def get(self, id) -> dict | None:
        row = self.db.execute("SELECT * FROM nodes WHERE id = ?", (id,)).fetchone()
        return self._node(row) if row else None

    def of_type(self, type, start=None, end=None) -> list[dict]:
        sql, args = "SELECT * FROM nodes WHERE type = ?", [type]
        if start:
            sql, args = sql + " AND substr(date,1,10) >= ?", args + [start]
        if end:
            sql, args = sql + " AND substr(date,1,10) <= ?", args + [end]
        return [self._node(r) for r in self.db.execute(sql + " ORDER BY date, name", args)]

    def names(self) -> dict[str, str]:
        """Lowercase name -> id of every person and organization. A name two share goes to the organization."""
        rows = self.db.execute("SELECT name, id FROM nodes WHERE type IN ('person','organization') ORDER BY type DESC, rowid DESC")
        return {r["name"].lower(): r["id"] for r in rows}

    def counts(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT type, count(*) FROM nodes GROUP BY type ORDER BY type").fetchall())

    def find(self, name: str, type: str | None = None) -> list[dict]:
        """Nodes a person could mean by this name: exact id, email or name first, then partial."""
        wanted = name.strip().lower()
        if not wanted:
            return []
        rows = self.db.execute(
            "SELECT * FROM nodes WHERE (lower(id) = ? OR lower(name) = ? OR lower(id) = 'person:' || ?) "
            "AND type = coalesce(?, type)",
            (wanted, wanted, wanted, type),
        ).fetchall()
        if not rows:
            rows = self.db.execute(
                "SELECT * FROM nodes WHERE instr(lower(name), ?) > 0 AND type = coalesce(?, type) "
                "ORDER BY type NOT IN ('person','organization'), length(name)",
                (wanted, type),
            ).fetchall()
            start = re.compile(r"(?<!\w)" + re.escape(wanted))  # "ana" must not find Diana
            rows = [r for r in rows if start.search(r["name"].lower())][:10]
        return [self._node(r) for r in rows]

    def text(self, id) -> str:
        """Everything a node says, without the title repeated at the top of each passage."""
        rows = self.db.execute("SELECT text FROM chunks WHERE node_id = ? ORDER BY rowid", (id,)).fetchall()
        return "\n".join(r[0].partition("\n")[2] for r in rows)

    def neighbors(self, id, rels: tuple[str, ...] = ()) -> list[tuple[str, dict]]:
        rows = self.db.execute(
            "SELECT e.rel AS rel, n.* FROM edges e JOIN nodes n ON n.id = e.dst WHERE e.src = ? "
            "UNION SELECT e.rel AS rel, n.* FROM edges e JOIN nodes n ON n.id = e.src WHERE e.dst = ? "
            "ORDER BY n.date DESC, n.name",
            (id, id),
        )
        return [(r["rel"], self._node(r)) for r in rows if not rels or r["rel"] in rels]

    def search(self, query, types=(), limit=10, exclude_kind=None) -> list[dict]:
        terms = words(query)
        if not terms:
            return []
        match = " OR ".join(f'"{t}"' for t in terms)
        sql = (
            "SELECT c.text AS text, bm25(chunks) AS rank, n.* FROM chunks c JOIN nodes n ON n.id = c.node_id "
            "WHERE chunks MATCH ?"
        )
        args: list = [match]
        if types:
            sql += f" AND n.type IN ({','.join('?' * len(types))})"
            args += list(types)
        if exclude_kind:
            sql += " AND coalesce(json_extract(n.props, '$.kind'), '') != ?"
            args.append(exclude_kind)
        rows = self.db.execute(sql + " ORDER BY rank LIMIT ?", (*args, limit)).fetchall()
        return [{**self._node(r), "text": r["text"]} for r in rows]

    def path(self, a, b, max_steps=5) -> list[dict] | None:
        """Shortest chain of links between two nodes.

        The organization's own node is never used as a step, because it touches
        nearly everything and would make every answer 'you both know us'. Slack
        channels are skipped for the same reason.
        """
        own = self.meta("own_org")
        came: dict[str, tuple[str, str] | None] = {a: None}
        queue = deque([(a, 0)])
        while queue:
            here, steps = queue.popleft()
            if here == b:
                chain, step = [], b
                while step:
                    prev = came[step]
                    chain.append({**self.get(step), "link": prev[1] if prev else None})
                    step = prev[0] if prev else None
                return chain[::-1]
            if steps == max_steps or (here != a and (here == own or here.startswith("channel:"))):
                continue
            for rel, node in self.neighbors(here):
                if node["id"] not in came:
                    came[node["id"]] = (here, rel)
                    queue.append((node["id"], steps + 1))
        return None

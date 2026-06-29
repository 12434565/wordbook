#!/usr/bin/env python3
from __future__ import annotations

import random
import re
import csv
import json
import sqlite3
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
import tkinter.font as tkfont


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_XLSX = PROJECT_ROOT / "托福乱序.xlsx"
DB_PATH = PROJECT_ROOT / "data" / "vocab.db"
WIDGET_GROUP_ID = "group.local.vocabbook"
WIDGET_SNAPSHOT_NAME = "widget.json"
LOGO_PNG = PROJECT_ROOT / "assets" / "logo.png"

BG = "#EEF7F4"
CARD = "#FFFFFF"
SIDEBAR = "#E2F1ED"
SIDEBAR_DARK = "#C6E6DF"
INK = "#10201C"
MUTED = "#6A7E78"
PALE = "#E7F6F1"
LINE = "#BDDCD4"
TEAL = "#0F766E"
CYAN = "#0B7894"
SOFT_BLUE = "#E5F5FA"
HOVER = "#D7EFE8"
WRONG = "#B42318"
RIGHT = "#047857"
GHOST = "#A8B6B0"

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


@dataclass(frozen=True)
class WordRow:
    id: int
    word: str
    phonetic: str
    definition: str
    added_at: str | None = None
    practice_count: int = 0
    error_count: int = 0
    search_count: int = 0
    last_searched_at: str | None = None


def col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    total = 0
    for ch in letters:
        total = total * 26 + ord(ch.upper()) - ord("A") + 1
    return max(total - 1, 0)


def read_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    values: list[str] = []
    for item in root.findall("m:si", NS):
        values.append("".join(text.text or "" for text in item.findall(".//m:t", NS)))
    return values


def workbook_sheet_paths(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {
        rel.attrib["Id"]: rel.attrib["Target"]
        for rel in rels.findall(f"{{{REL_NS}}}Relationship")
    }
    sheets: list[tuple[str, str]] = []
    for sheet in workbook.findall("m:sheets/m:sheet", NS):
        name = sheet.attrib["name"]
        rel_id = sheet.attrib[f"{{{NS['r']}}}id"]
        target = rel_map[rel_id].lstrip("/")
        path = target if target.startswith("xl/") else f"xl/{target}"
        sheets.append((name, path))
    return sheets


def cell_text(cell: ET.Element, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(text.text or "" for text in cell.findall(".//m:t", NS)).strip()

    value = cell.find("m:v", NS)
    if value is None or value.text is None:
        return ""

    raw = value.text.strip()
    if cell_type == "s":
        try:
            return shared_strings[int(raw)].strip()
        except (ValueError, IndexError):
            return ""
    if raw.endswith(".0") and raw[:-2].isdigit():
        return raw[:-2]
    return raw


def read_xlsx_rows(path: Path) -> list[list[str]]:
    if not path.exists():
        raise FileNotFoundError(f"找不到词库文件：{path}")
    rows: list[list[str]] = []
    with zipfile.ZipFile(path) as zf:
        shared_strings = read_shared_strings(zf)
        sheets = workbook_sheet_paths(zf)
        if not sheets:
            return rows
        _, sheet_path = sheets[0]
        worksheet = ET.fromstring(zf.read(sheet_path))
        for row in worksheet.findall("m:sheetData/m:row", NS):
            values: list[str] = []
            for cell in row.findall("m:c", NS):
                index = col_index(cell.attrib.get("r", ""))
                while len(values) <= index:
                    values.append("")
                values[index] = cell_text(cell, shared_strings)
            rows.append(values)
    return rows


def read_delimited_rows(path: Path) -> list[list[str]]:
    raw: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            raw = path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    if raw is None:
        raise ValueError("无法识别文本编码")

    sample = raw[:4096]
    if path.suffix.lower() == ".tsv":
        delimiter = "\t"
    else:
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
        except csv.Error:
            delimiter = ","
    return [[cell.strip() for cell in row] for row in csv.reader(raw.splitlines(), delimiter=delimiter)]


def read_vocab_file_rows(path: Path) -> list[list[str]]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return read_xlsx_rows(path)
    if suffix in {".csv", ".tsv"}:
        return read_delimited_rows(path)
    raise ValueError("目前支持 .xlsx、.csv、.tsv 词库文件")


def compact_label(text: str) -> str:
    return re.sub(r"[\s_（）()\[\]【】:：/\.-]+", "", text.strip().lower())


def looks_like_word(text: str) -> bool:
    text = text.strip()
    if not text or len(text) > 140:
        return False
    if not re.search(r"[A-Za-z]", text):
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9 '&/\-.]*", text))


def is_phrase_text(text: str) -> bool:
    return bool(re.search(r"\s+", text.strip()))


def chinese_score(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def phonetic_score(text: str) -> int:
    text = text.strip()
    if not text:
        return 0
    score = 0
    if "[" in text and "]" in text:
        score += 3
    if "/" in text:
        score += 2
    if re.search(r"[ˈˌəɪʊɔæɑɜθðʃʒŋ]", text):
        score += 4
    return score


def locate_vocab_columns(rows: list[list[str]]) -> tuple[int, int | None, int, int]:
    if not rows:
        raise ValueError("词库文件为空")

    header = rows[0]
    labels = [compact_label(cell) for cell in header]
    word_labels = {
        "单词",
        "词组",
        "短语",
        "词条",
        "英文",
        "英语",
        "word",
        "words",
        "phrase",
        "phrases",
        "expression",
        "english",
        "vocab",
        "vocabulary",
    }
    phonetic_labels = {"音标", "发音", "phonetic", "pronunciation", "pronounce", "ipa"}
    definition_labels = {
        "解释",
        "释义",
        "中文",
        "中文释义",
        "意思",
        "含义",
        "翻译",
        "meaning",
        "definition",
        "translation",
        "chinese",
    }

    word_idx = next((idx for idx, label in enumerate(labels) if label in word_labels), None)
    phonetic_idx = next((idx for idx, label in enumerate(labels) if label in phonetic_labels), None)
    definition_idx = next((idx for idx, label in enumerate(labels) if label in definition_labels), None)
    if word_idx is not None and definition_idx is not None:
        return word_idx, phonetic_idx, definition_idx, 1

    max_cols = max((len(row) for row in rows[:60]), default=0)
    if max_cols == 0:
        raise ValueError("词库文件没有可读内容")

    samples = rows[:60]
    word_scores: list[int] = []
    definition_scores: list[int] = []
    sound_scores: list[int] = []
    for col in range(max_cols):
        values = [row[col].strip() for row in samples if col < len(row)]
        word_scores.append(sum(1 for value in values if looks_like_word(value)))
        definition_scores.append(sum(chinese_score(value) for value in values) + sum(1 for value in values if len(value) > 12))
        sound_scores.append(sum(phonetic_score(value) for value in values))

    inferred_word = max(range(max_cols), key=lambda idx: word_scores[idx])
    inferred_definition = max(
        (idx for idx in range(max_cols) if idx != inferred_word),
        key=lambda idx: definition_scores[idx],
        default=-1,
    )
    if word_scores[inferred_word] == 0 or inferred_definition < 0 or definition_scores[inferred_definition] == 0:
        raise ValueError("无法识别单词列和释义列，请使用表头：单词、音标、解释")

    inferred_phonetic: int | None = None
    possible_sound = max(
        (idx for idx in range(max_cols) if idx not in {inferred_word, inferred_definition}),
        key=lambda idx: sound_scores[idx],
        default=-1,
    )
    if possible_sound >= 0 and sound_scores[possible_sound] > 0:
        inferred_phonetic = possible_sound
    return inferred_word, inferred_phonetic, inferred_definition, 0


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def widget_group_snapshot_path() -> Path:
    home = Path.home()
    return home / "Library" / "Group Containers" / WIDGET_GROUP_ID / WIDGET_SNAPSHOT_NAME


def widget_local_snapshot_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "WordBookWidget" / WIDGET_SNAPSHOT_NAME


def widget_snapshot_paths(include_group_container: bool = False) -> list[Path]:
    paths = [widget_local_snapshot_path()]
    if include_group_container:
        paths.insert(0, widget_group_snapshot_path())
    return paths


def normalize_english(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def normalize_chinese(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9fff]", "", text)


def chinese_tokens(definition: str) -> list[str]:
    cleaned = re.sub(
        r"\b(?:n|v|vt|vi|adj|adv|a|prep|conj|pron|num|pl|int|interj)\.?",
        " ",
        definition,
        flags=re.IGNORECASE,
    )
    tokens = re.findall(r"[\u4e00-\u9fff]+", cleaned)
    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        norm = normalize_chinese(token)
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def answer_matches(row: WordRow, mode: str, answer: str) -> bool:
    answer = answer.strip()
    if not answer:
        return False
    if mode == "zh_to_en":
        return normalize_english(answer) == normalize_english(row.word)

    given = normalize_chinese(answer)
    definition = normalize_chinese(row.definition)
    if not given:
        return False
    if len(given) >= 2 and given in definition:
        return True
    return any(given == token or (len(given) >= 2 and token in given) for token in chinese_tokens(row.definition))


def draw_round_rect(canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, radius: int, **kwargs) -> None:
    points = [
        x1 + radius,
        y1,
        x2 - radius,
        y1,
        x2,
        y1,
        x2,
        y1 + radius,
        x2,
        y2 - radius,
        x2,
        y2,
        x2 - radius,
        y2,
        x1 + radius,
        y2,
        x1,
        y2,
        x1,
        y2 - radius,
        x1,
        y1 + radius,
        x1,
        y1,
    ]
    canvas.create_polygon(points, smooth=True, splinesteps=18, **kwargs)


class VocabularyStore:
    def __init__(self, db_path: Path = DB_PATH, source_path: Path = SOURCE_XLSX) -> None:
        self.db_path = db_path
        self.source_path = source_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.setup()

    def setup(self) -> None:
        self.conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS source_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL UNIQUE COLLATE NOCASE,
                phonetic TEXT NOT NULL DEFAULT '',
                definition TEXT NOT NULL DEFAULT '',
                source_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS notebook (
                word_id INTEGER PRIMARY KEY REFERENCES source_words(id) ON DELETE CASCADE,
                added_at TEXT NOT NULL,
                practice_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                last_practiced_at TEXT
            );

            CREATE TABLE IF NOT EXISTS word_searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL REFERENCES source_words(id) ON DELETE CASCADE,
                searched_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_word_searches_word_time
            ON word_searches(word_id, searched_at);

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def source_signature(self) -> str:
        stat = self.source_path.stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}"

    def meta_get(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def source_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS c FROM source_words").fetchone()["c"])

    def notebook_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS c FROM notebook").fetchone()["c"])

    def ensure_source_loaded(self, force: bool = False) -> int:
        signature = self.source_signature()
        if not force and self.source_count() > 0 and self.meta_get("source_signature") == signature:
            return 0

        rows = read_xlsx_rows(self.source_path)
        if not rows:
            raise ValueError("Excel 中没有读到任何行")

        header = [item.strip() for item in rows[0]]
        try:
            word_idx = header.index("单词")
            phonetic_idx = header.index("音标")
            definition_idx = header.index("解释")
        except ValueError as exc:
            raise ValueError("Excel 表头需要包含：单词、音标、解释") from exc

        payload: list[tuple[str, str, str, int]] = []
        seen: set[str] = set()
        for order, row in enumerate(rows[1:], start=1):
            if len(row) <= max(word_idx, phonetic_idx, definition_idx):
                continue
            word = row[word_idx].strip()
            if not word:
                continue
            key = word.lower()
            if key in seen:
                continue
            seen.add(key)
            payload.append((word, row[phonetic_idx].strip(), row[definition_idx].strip(), order))

        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO source_words(word, phonetic, definition, source_order)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(word) DO UPDATE SET
                    phonetic = excluded.phonetic,
                    definition = excluded.definition,
                    source_order = excluded.source_order
                """,
                payload,
            )
            self.meta_set("source_signature", signature)
        return len(payload)

    def all_words(self) -> list[str]:
        rows = self.conn.execute("SELECT word FROM source_words ORDER BY word COLLATE NOCASE").fetchall()
        return [row["word"] for row in rows]

    def row_from_sql(self, row: sqlite3.Row) -> WordRow:
        return WordRow(
            id=row["id"],
            word=row["word"],
            phonetic=row["phonetic"] or "",
            definition=row["definition"] or "",
            added_at=row["added_at"] if "added_at" in row.keys() else None,
            practice_count=row["practice_count"] if "practice_count" in row.keys() else 0,
            error_count=row["error_count"] if "error_count" in row.keys() else 0,
            search_count=row["search_count"] if "search_count" in row.keys() else 0,
            last_searched_at=row["last_searched_at"] if "last_searched_at" in row.keys() else None,
        )

    def lookup_exact(self, word: str) -> WordRow | None:
        row = self.conn.execute(
            "SELECT id, word, phonetic, definition FROM source_words WHERE word = ? COLLATE NOCASE",
            (word.strip(),),
        ).fetchone()
        return self.row_from_sql(row) if row else None

    def lookup_prefix(self, prefix: str, limit: int = 8) -> list[WordRow]:
        prefix = prefix.strip()
        if not prefix:
            return []
        rows = self.conn.execute(
            """
            SELECT id, word, phonetic, definition
            FROM source_words
            WHERE word LIKE ? COLLATE NOCASE
            ORDER BY source_order
            LIMIT ?
            """,
            (f"{prefix}%", limit),
        ).fetchall()
        return [self.row_from_sql(row) for row in rows]

    def add_to_notebook(self, word: str) -> tuple[WordRow | None, bool]:
        row = self.lookup_exact(word)
        if row is None:
            return None, False
        with self.conn:
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO notebook(word_id, added_at) VALUES(?, ?)",
                (row.id, now_text()),
            )
        return row, cursor.rowcount > 0

    def record_search(self, word_id: int) -> tuple[int, str]:
        stamp = now_text()
        with self.conn:
            self.conn.execute(
                "INSERT INTO word_searches(word_id, searched_at) VALUES(?, ?)",
                (word_id, stamp),
            )
        return self.search_stats(word_id)

    def search_stats(self, word_id: int) -> tuple[int, str]:
        row = self.conn.execute(
            """
            SELECT COUNT(*) AS search_count, MAX(searched_at) AS last_searched_at
            FROM word_searches
            WHERE word_id = ?
            """,
            (word_id,),
        ).fetchone()
        return int(row["search_count"]), row["last_searched_at"] or ""

    def search_history(self, word_id: int) -> list[str]:
        rows = self.conn.execute(
            """
            SELECT searched_at
            FROM word_searches
            WHERE word_id = ?
            ORDER BY searched_at DESC, id DESC
            """,
            (word_id,),
        ).fetchall()
        return [row["searched_at"] for row in rows]

    def notebook_search_stats(self, word_id: int) -> tuple[int, str]:
        search_count, last_searched_at = self.search_stats(word_id)
        if search_count:
            return search_count, last_searched_at
        row = self.conn.execute("SELECT added_at FROM notebook WHERE word_id = ?", (word_id,)).fetchone()
        if row is None:
            return 0, ""
        return 1, row["added_at"] or ""

    def notebook_search_history(self, word_id: int) -> list[str]:
        history = self.search_history(word_id)
        if history:
            return history
        row = self.conn.execute("SELECT added_at FROM notebook WHERE word_id = ?", (word_id,)).fetchone()
        return [row["added_at"]] if row and row["added_at"] else []

    def add_custom_word(self, word: str, phonetic: str, definition: str) -> tuple[WordRow, bool, bool]:
        word = word.strip()
        phonetic = phonetic.strip()
        definition = definition.strip()
        if not word:
            raise ValueError("请输入单词或词组")

        existing = self.lookup_exact(word)
        if existing is not None:
            row, added = self.add_to_notebook(existing.word)
            if row is None:
                raise ValueError("加入单词本失败")
            return row, False, added

        if not definition:
            raise ValueError("请输入释义")

        with self.conn:
            next_order = int(
                self.conn.execute("SELECT COALESCE(MAX(source_order), 0) + 1 AS n FROM source_words").fetchone()["n"]
            )
            cursor = self.conn.execute(
                """
                INSERT INTO source_words(word, phonetic, definition, source_order)
                VALUES(?, ?, ?, ?)
                """,
                (word, phonetic, definition, next_order),
            )
            word_id = int(cursor.lastrowid)
            notebook_cursor = self.conn.execute(
                "INSERT OR IGNORE INTO notebook(word_id, added_at) VALUES(?, ?)",
                (word_id, now_text()),
            )

        row = self.lookup_exact(word)
        if row is None:
            raise ValueError("保存新词失败")
        return row, True, notebook_cursor.rowcount > 0

    def import_vocab_rows(self, rows: list[list[str]]) -> dict[str, int]:
        word_idx, phonetic_idx, definition_idx, start_row = locate_vocab_columns(rows)
        max_order = int(self.conn.execute("SELECT COALESCE(MAX(source_order), 0) AS n FROM source_words").fetchone()["n"])
        inserted = 0
        skipped = 0
        invalid = 0
        seen: set[str] = set()

        with self.conn:
            for row_number, row in enumerate(rows[start_row:], start=1):
                if len(row) <= max(word_idx, definition_idx):
                    invalid += 1
                    continue
                word = row[word_idx].strip()
                definition = row[definition_idx].strip()
                phonetic = row[phonetic_idx].strip() if phonetic_idx is not None and phonetic_idx < len(row) else ""
                key = word.lower()
                if not looks_like_word(word) or not definition:
                    invalid += 1
                    continue
                if key in seen:
                    skipped += 1
                    continue
                seen.add(key)
                cursor = self.conn.execute(
                    """
                    INSERT OR IGNORE INTO source_words(word, phonetic, definition, source_order)
                    VALUES(?, ?, ?, ?)
                    """,
                    (word, phonetic, definition, max_order + row_number),
                )
                if cursor.rowcount:
                    inserted += 1
                else:
                    skipped += 1

        return {"inserted": inserted, "skipped": skipped, "invalid": invalid}

    def import_vocab_file(self, path: Path) -> dict[str, int]:
        return self.import_vocab_rows(read_vocab_file_rows(path))

    def notebook_rows(self, filter_text: str = "") -> list[WordRow]:
        params: tuple[object, ...]
        where = ""
        if filter_text.strip():
            where = "WHERE s.word LIKE ? COLLATE NOCASE OR s.definition LIKE ?"
            needle = f"%{filter_text.strip()}%"
            params = (needle, needle)
        else:
            params = ()
        rows = self.conn.execute(
            f"""
            SELECT
                s.id,
                s.word,
                s.phonetic,
                s.definition,
                n.added_at,
                n.practice_count,
                n.error_count,
                CASE
                    WHEN COALESCE(search_stats.search_count, 0) < 1 THEN 1
                    ELSE search_stats.search_count
                END AS search_count,
                COALESCE(search_stats.last_searched_at, n.added_at) AS last_searched_at
            FROM notebook n
            JOIN source_words s ON s.id = n.word_id
            LEFT JOIN (
                SELECT word_id, COUNT(*) AS search_count, MAX(searched_at) AS last_searched_at
                FROM word_searches
                GROUP BY word_id
            ) search_stats ON search_stats.word_id = s.id
            {where}
            ORDER BY n.added_at DESC
            """,
            params,
        ).fetchall()
        return [self.row_from_sql(row) for row in rows]

    def remove_from_notebook(self, word_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM notebook WHERE word_id = ?", (word_id,))

    def sample_notebook(self, limit: int = 40, scope: str = "words") -> list[WordRow]:
        where = ""
        if scope == "phrases":
            where = "WHERE INSTR(TRIM(s.word), ' ') > 0"
        elif scope == "words":
            where = "WHERE INSTR(TRIM(s.word), ' ') = 0"

        rows = self.conn.execute(
            f"""
            SELECT s.id, s.word, s.phonetic, s.definition, n.added_at, n.practice_count, n.error_count
            FROM notebook n
            JOIN source_words s ON s.id = n.word_id
            {where}
            ORDER BY n.error_count DESC, n.practice_count ASC, RANDOM()
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        picked = [self.row_from_sql(row) for row in rows]
        random.shuffle(picked)
        return picked

    def widget_row(self) -> WordRow | None:
        row = self.conn.execute(
            """
            SELECT
                s.id,
                s.word,
                s.phonetic,
                s.definition,
                n.added_at,
                n.practice_count,
                n.error_count,
                CASE
                    WHEN COALESCE(search_stats.search_count, 0) < 1 THEN 1
                    ELSE search_stats.search_count
                END AS search_count,
                COALESCE(search_stats.last_searched_at, n.added_at) AS last_searched_at
            FROM notebook n
            JOIN source_words s ON s.id = n.word_id
            LEFT JOIN (
                SELECT word_id, COUNT(*) AS search_count, MAX(searched_at) AS last_searched_at
                FROM word_searches
                GROUP BY word_id
            ) search_stats ON search_stats.word_id = s.id
            ORDER BY n.error_count DESC, n.practice_count ASC, RANDOM()
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            row = self.conn.execute(
                """
                SELECT id, word, phonetic, definition
                FROM source_words
                ORDER BY RANDOM()
                LIMIT 1
                """
            ).fetchone()
        return self.row_from_sql(row) if row else None

    def export_widget_snapshot(self, include_group_container: bool = False) -> list[Path]:
        row = self.widget_row()
        if row is None:
            return []
        payload = {
            "word": row.word,
            "phonetic": row.phonetic,
            "definition": row.definition,
            "searchCount": row.search_count,
            "lastSearchedAt": row.last_searched_at or "",
            "updatedAt": now_text(),
        }
        written: list[Path] = []
        for path in widget_snapshot_paths(include_group_container):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                written.append(path)
            except OSError:
                continue
        return written

    def record_practice(self, items: list[dict[str, object]]) -> None:
        stamp = now_text()
        with self.conn:
            for item in items:
                row = item["row"]
                if not isinstance(row, WordRow):
                    continue
                mistakes = int(item.get("mistakes", 0))
                self.conn.execute(
                    """
                    UPDATE notebook
                    SET practice_count = practice_count + 1,
                        error_count = error_count + ?,
                        last_practiced_at = ?
                    WHERE word_id = ?
                    """,
                    (mistakes, stamp, row.id),
                )


class InlineSuggestEntry(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        suggestion_provider,
        command,
        change_command=None,
        placeholder: str = "",
        **kwargs,
    ) -> None:
        super().__init__(master, bg=BG, **kwargs)
        self.suggestion_provider = suggestion_provider
        self.command = command
        self.change_command = change_command
        self.placeholder = placeholder
        self.text = ""
        self.suggestion = ""
        self.focused = False
        self.font = tkfont.Font(family="Helvetica Neue", size=18)

        self.canvas = tk.Canvas(
            self,
            height=54,
            bg=BG,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="xterm",
        )
        self.canvas.pack(fill="x", expand=True)
        self.canvas.bind("<Button-1>", self.focus)
        self.canvas.bind("<FocusIn>", self.on_focus_in)
        self.canvas.bind("<FocusOut>", self.on_focus_out)
        self.canvas.bind("<Command-e>", self.on_clear_shortcut)
        self.canvas.bind("<Command-E>", self.on_clear_shortcut)
        self.canvas.bind("<Meta-e>", self.on_clear_shortcut)
        self.canvas.bind("<Meta-E>", self.on_clear_shortcut)
        self.canvas.bind("<KeyPress>", self.on_key)
        self.canvas.bind("<<Paste>>", self.on_paste)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def focus(self, _event=None):
        self.canvas.focus_set()
        return "break"

    def get(self) -> str:
        return self.text

    def set(self, text: str) -> None:
        self.text = text
        self.update_suggestion()
        self.draw()
        self.notify_change()

    def clear(self) -> None:
        self.set("")

    def notify_change(self) -> None:
        if self.change_command:
            self.change_command(self.text)

    def on_focus_in(self, _event=None) -> None:
        self.focused = True
        self.draw()

    def on_focus_out(self, _event=None) -> None:
        self.focused = False
        self.draw()

    def update_suggestion(self) -> None:
        self.suggestion = ""
        if not self.text.strip():
            return
        suggestions = self.suggestion_provider(self.text.strip())
        for suggestion in suggestions:
            if suggestion.lower().startswith(self.text.lower()) and suggestion.lower() != self.text.lower():
                self.suggestion = suggestion
                break

    def accept_suggestion(self) -> bool:
        if self.suggestion:
            self.text = self.suggestion
            self.suggestion = ""
            self.draw()
            self.notify_change()
            return True
        return False

    def on_paste(self, _event=None):
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            return "break"
        self.text += clip.strip()
        self.update_suggestion()
        self.draw()
        self.notify_change()
        return "break"

    def on_clear_shortcut(self, event=None):
        app = self.winfo_toplevel()
        if hasattr(app, "handle_clear_shortcut"):
            return app.handle_clear_shortcut(event)
        return "break"

    def on_key(self, event):
        key = event.keysym
        if key in {"Shift_L", "Shift_R", "Control_L", "Control_R", "Option_L", "Option_R", "Command"}:
            return "break"
        if key in {"Return", "KP_Enter"}:
            self.accept_suggestion()
            self.command(self.text)
            return "break"
        if key in {"Tab", "Right"}:
            self.accept_suggestion()
            return "break"
        if key == "Escape":
            self.clear()
            return "break"
        if key == "BackSpace":
            self.text = self.text[:-1]
            self.update_suggestion()
            self.draw()
            self.notify_change()
            return "break"
        if key == "Delete":
            self.clear()
            return "break"
        if event.char and event.char.isprintable() and not (event.state & 0x4):
            self.text += event.char
            self.update_suggestion()
            self.draw()
            self.notify_change()
            return "break"
        return "break"

    def draw(self) -> None:
        self.canvas.delete("all")
        width = self.canvas.winfo_width() or 620
        height = self.canvas.winfo_height() or 54
        draw_round_rect(
            self.canvas,
            2,
            2,
            width - 2,
            height - 2,
            18,
            outline=TEAL if self.focused else LINE,
            fill=CARD,
            width=2 if self.focused else 1,
        )
        pad = 20
        y = height // 2
        if self.text:
            self.canvas.create_text(pad, y, text=self.text, fill=INK, font=self.font, anchor="w")
            if self.suggestion:
                tail = self.suggestion[len(self.text) :]
                x = pad + self.font.measure(self.text)
                self.canvas.create_text(x, y, text=tail, fill=GHOST, font=self.font, anchor="w")
            if self.focused:
                cursor_x = pad + self.font.measure(self.text)
                self.canvas.create_line(cursor_x + 1, 12, cursor_x + 1, height - 12, fill=TEAL, width=1)
        else:
            self.canvas.create_text(pad, y, text=self.placeholder, fill=GHOST, font=self.font, anchor="w")


class ScrollableFrame(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self.on_frame_configure)
        self.canvas.bind("<Configure>", self.on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self.on_mousewheel)

    def on_frame_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def on_mousewheel(self, event) -> None:
        if self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery()) is not None:
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def clear(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()


class NewWordDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, initial_word: str = "") -> None:
        super().__init__(master)
        self.title("添加单词/词组")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self.result: tuple[str, str, str] | None = None

        frame = tk.Frame(self, bg=CARD, padx=22, pady=20, highlightthickness=1, highlightbackground=LINE)
        frame.pack(fill="both", expand=True, padx=14, pady=14)
        frame.columnconfigure(1, weight=1)
        tk.Label(frame, text="添加到词库", bg=CARD, fg=INK, font=("Helvetica Neue", 21, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 16)
        )

        self.word_var = tk.StringVar(value=initial_word.strip())
        self.phonetic_var = tk.StringVar()

        tk.Label(frame, text="单词/词组", bg=CARD, fg=MUTED, font=("Helvetica Neue", 12, "bold")).grid(
            row=1, column=0, sticky="w", padx=(0, 12), pady=(0, 10)
        )
        self.word_entry = ttk.Entry(frame, textvariable=self.word_var, width=38, font=("Helvetica Neue", 13))
        self.word_entry.grid(row=1, column=1, sticky="ew", pady=(0, 10))

        tk.Label(frame, text="音标", bg=CARD, fg=MUTED, font=("Helvetica Neue", 12, "bold")).grid(
            row=2, column=0, sticky="w", padx=(0, 12), pady=(0, 10)
        )
        ttk.Entry(frame, textvariable=self.phonetic_var, width=38, font=("Helvetica Neue", 13)).grid(
            row=2, column=1, sticky="ew", pady=(0, 10)
        )

        tk.Label(frame, text="释义", bg=CARD, fg=MUTED, font=("Helvetica Neue", 12, "bold")).grid(
            row=3, column=0, sticky="nw", padx=(0, 12), pady=(2, 10)
        )
        self.definition_text = tk.Text(
            frame,
            width=42,
            height=5,
            wrap="word",
            font=("Helvetica Neue", 13),
            bg=CARD,
            fg=INK,
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=TEAL,
            relief="flat",
            padx=8,
            pady=8,
        )
        self.definition_text.grid(row=3, column=1, sticky="ew", pady=(0, 14))

        buttons = tk.Frame(frame, bg=CARD)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e")
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="保存", style="Accent.TButton", command=self.save).pack(side="left")

        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Command-Return>", lambda _event: self.save())
        self.bind("<Meta-Return>", lambda _event: self.save())
        self.after(80, self.focus_initial)
        self.center_over_parent(master)

    def center_over_parent(self, master: tk.Misc) -> None:
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + max((master.winfo_width() - width) // 2, 0)
        y = master.winfo_rooty() + max((master.winfo_height() - height) // 3, 0)
        self.geometry(f"+{x}+{y}")

    def focus_initial(self) -> None:
        if self.word_var.get():
            self.definition_text.focus_set()
        else:
            self.word_entry.focus_set()

    def save(self) -> None:
        word = self.word_var.get().strip()
        phonetic = self.phonetic_var.get().strip()
        definition = self.definition_text.get("1.0", "end").strip()
        if not word:
            messagebox.showerror("添加单词/词组", "请输入单词或词组。", parent=self)
            self.word_entry.focus_set()
            return
        if not definition:
            messagebox.showerror("添加单词/词组", "请输入释义。", parent=self)
            self.definition_text.focus_set()
            return
        self.result = (word, phonetic, definition)
        self.destroy()


class VocabApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("单词本")
        self.geometry("1120x760")
        self.minsize(940, 620)
        self.configure(bg=BG)
        self.apply_app_icon()

        self.store = VocabularyStore()
        imported = self.store.ensure_source_loaded()
        self.quitting = False
        self.words = self.store.all_words()
        self.current_candidates: list[WordRow] = []
        self.quiz_items: list[dict[str, object]] = []
        self.quiz_round = 1
        self.quiz_recorded = False
        self.awaiting_next_round = False
        self.quiz_mode = tk.StringVar(value="en_to_zh")
        self.quiz_scope = tk.StringVar(value="words")

        self.setup_style()
        self.build_shell(imported)
        self.bind_clear_shortcuts()
        self.install_mac_window_behaviour()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def apply_app_icon(self) -> None:
        if not LOGO_PNG.exists():
            return
        try:
            self.app_icon_image = tk.PhotoImage(file=str(LOGO_PNG))
            self.iconphoto(True, self.app_icon_image)
        except tk.TclError:
            pass

        try:
            from AppKit import NSApplication, NSImage

            image = NSImage.alloc().initWithContentsOfFile_(str(LOGO_PNG))
            if image is not None:
                NSApplication.sharedApplication().setApplicationIconImage_(image)
        except Exception:
            pass

    def install_mac_window_behaviour(self) -> None:
        try:
            self.createcommand("py_vocabbook_reopen", self.reopen_window)
            self.createcommand("py_vocabbook_quit", self.quit_app)
            self.tk.eval(
                """
                if {[tk windowingsystem] eq "aqua"} {
                    proc ::tk::mac::ReopenApplication {} { py_vocabbook_reopen }
                    proc ::tk::mac::Quit {} { py_vocabbook_quit }
                }
                """
            )
        except tk.TclError:
            pass

    def setup_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("Sidebar.TFrame", background=SIDEBAR)
        style.configure("TLabel", background=BG, foreground=INK, font=("Helvetica Neue", 13))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Helvetica Neue", 12))
        style.configure("Sidebar.TLabel", background=SIDEBAR, foreground=INK, font=("Helvetica Neue", 13))
        style.configure("Card.TLabel", background=CARD, foreground=INK, font=("Helvetica Neue", 13))
        style.configure("Title.TLabel", background=BG, foreground=INK, font=("Helvetica Neue", 28, "bold"))
        style.configure("PageTitle.TLabel", background=BG, foreground=INK, font=("Helvetica Neue", 23, "bold"))
        style.configure("Small.TLabel", background=BG, foreground=MUTED, font=("Helvetica Neue", 11))
        style.configure("Good.TLabel", background=BG, foreground=RIGHT, font=("Helvetica Neue", 12, "bold"))
        style.configure("Bad.TLabel", background=BG, foreground=WRONG, font=("Helvetica Neue", 12, "bold"))
        style.configure(
            "Accent.TButton",
            font=("Helvetica Neue", 13, "bold"),
            foreground="white",
            background=TEAL,
            borderwidth=0,
            focusthickness=0,
            padding=(16, 10),
        )
        style.map("Accent.TButton", background=[("active", CYAN), ("pressed", "#0B5F59")])
        style.configure(
            "Soft.TButton",
            font=("Helvetica Neue", 12, "bold"),
            foreground=TEAL,
            background=PALE,
            borderwidth=0,
            padding=(14, 10),
        )
        style.map("Soft.TButton", background=[("active", SOFT_BLUE)])
        style.configure("TButton", font=("Helvetica Neue", 12), padding=(14, 10), borderwidth=0, background="#F7FBFA")
        style.map("TButton", background=[("active", HOVER), ("pressed", SIDEBAR_DARK)])
        style.configure("TRadiobutton", background=BG, foreground=INK, font=("Helvetica Neue", 12))
        style.configure(
            "TEntry",
            fieldbackground=CARD,
            foreground=INK,
            bordercolor=LINE,
            lightcolor=LINE,
            darkcolor=LINE,
            insertcolor=TEAL,
            padding=8,
        )
        style.configure(
            "Treeview",
            rowheight=36,
            font=("Helvetica Neue", 12),
            fieldbackground=CARD,
            background=CARD,
            borderwidth=0,
            relief="flat",
        )
        style.configure(
            "Treeview.Heading",
            font=("Helvetica Neue", 12, "bold"),
            background="#DFF1EC",
            foreground=INK,
            borderwidth=0,
            padding=(8, 8),
        )
        style.map("Treeview", background=[("selected", TEAL)], foreground=[("selected", "white")])

    def build_shell(self, imported: int) -> None:
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill="both", expand=True)

        sidebar = tk.Frame(shell, bg=SIDEBAR, width=218)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=22, pady=(26, 18))
        tk.Label(brand, text="单词本", bg=SIDEBAR, fg=INK, font=("Helvetica Neue", 27, "bold")).pack(anchor="w")
        tk.Label(brand, text="TOEFL", bg=SIDEBAR, fg=CYAN, font=("Helvetica Neue", 12, "bold")).pack(anchor="w", pady=(4, 0))

        self.stats_var = tk.StringVar()
        tk.Label(
            sidebar,
            textvariable=self.stats_var,
            bg=SIDEBAR,
            fg=MUTED,
            justify="left",
            wraplength=170,
            font=("Helvetica Neue", 11),
        ).pack(fill="x", padx=22, pady=(0, 20))
        self.refresh_stats(imported)

        self.active_page = "search"
        self.nav_buttons: dict[str, tk.Button] = {}
        nav = tk.Frame(sidebar, bg=SIDEBAR)
        nav.pack(fill="x", padx=14, pady=(8, 0))
        self.add_nav_button(nav, "search", "搜索")
        self.add_nav_button(nav, "list", "我的单词")
        self.add_nav_button(nav, "practice", "背诵")

        footer = tk.Frame(sidebar, bg=SIDEBAR)
        footer.pack(side="bottom", fill="x", padx=22, pady=(0, 22))
        ttk.Button(footer, text="导入词库", style="Soft.TButton", command=self.import_vocab_library).pack(fill="x", pady=(0, 10))
        ttk.Button(footer, text="刷新小组件", command=self.refresh_widget_snapshot).pack(fill="x", pady=(0, 10))
        tk.Label(footer, text="本地保存", bg=SIDEBAR, fg=MUTED, font=("Helvetica Neue", 11)).pack(anchor="w")

        self.content = tk.Frame(shell, bg=BG)
        self.content.pack(side="left", fill="both", expand=True, padx=26, pady=24)
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

        self.search_tab = tk.Frame(self.content, bg=BG)
        self.list_tab = tk.Frame(self.content, bg=BG)
        self.practice_tab = tk.Frame(self.content, bg=BG)
        for page in (self.search_tab, self.list_tab, self.practice_tab):
            page.grid(row=0, column=0, sticky="nsew")

        self.build_search_tab()
        self.build_list_tab()
        self.build_practice_tab()
        self.show_page("search")
        self.store.export_widget_snapshot()

    def add_nav_button(self, parent: tk.Misc, key: str, text: str) -> None:
        button = tk.Button(
            parent,
            text=text,
            command=lambda page=key: self.show_page(page),
            anchor="w",
            relief="flat",
            bd=0,
            padx=16,
            pady=12,
            bg=SIDEBAR,
            fg=INK,
            activebackground=HOVER,
            activeforeground=INK,
            font=("Helvetica Neue", 14, "bold"),
            cursor="hand2",
        )
        button.pack(fill="x", pady=3)
        self.nav_buttons[key] = button

    def show_page(self, key: str) -> None:
        self.active_page = key
        page_map = {
            "search": self.search_tab,
            "list": self.list_tab,
            "practice": self.practice_tab,
        }
        page_map[key].tkraise()
        for page_key, button in self.nav_buttons.items():
            selected = page_key == key
            button.configure(
                bg=SIDEBAR_DARK if selected else SIDEBAR,
                fg=TEAL if selected else INK,
                activebackground=SIDEBAR_DARK if selected else HOVER,
            )

    def bind_clear_shortcuts(self) -> None:
        shortcut_map = {
            ("<Command-e>", "<Command-E>", "<Meta-e>", "<Meta-E>"): self.handle_clear_shortcut,
            ("<Command-Return>", "<Command-KP_Enter>", "<Meta-Return>", "<Meta-KP_Enter>"): self.handle_submit_shortcut,
            ("<Option-n>", "<Option-N>", "<Alt-n>", "<Alt-N>"): self.handle_next_round_shortcut,
            ("<Command-w>", "<Command-W>", "<Meta-w>", "<Meta-W>"): self.handle_hide_window,
            ("<Command-q>", "<Command-Q>", "<Meta-q>", "<Meta-Q>"): self.handle_quit_shortcut,
        }
        for sequences, handler in shortcut_map.items():
            for sequence in sequences:
                try:
                    self.bind_all(sequence, handler)
                except tk.TclError:
                    continue

    def handle_clear_shortcut(self, _event=None):
        if self.active_page == "search":
            self.clear_search()
        elif self.active_page == "practice":
            self.clear_quiz_answers()
        return "break"

    def handle_submit_shortcut(self, _event=None):
        if self.active_page == "practice" and hasattr(self, "submit_button"):
            if "disabled" not in self.submit_button.state():
                self.submit_quiz()
        return "break"

    def handle_next_round_shortcut(self, _event=None):
        if self.active_page == "practice" and self.awaiting_next_round:
            self.next_quiz_round()
        return "break"

    def handle_hide_window(self, _event=None):
        self.hide_window()
        return "break"

    def handle_quit_shortcut(self, _event=None):
        self.quit_app()
        return "break"

    def refresh_stats(self, imported: int = 0) -> None:
        import_note = f" · 已更新 {imported} 条词库" if imported else ""
        self.stats_var.set(f"词库 {self.store.source_count()} · 我的 {self.store.notebook_count()}{import_note}")

    def refresh_widget_snapshot(self) -> None:
        paths = self.store.export_widget_snapshot(include_group_container=True)
        group_path = widget_group_snapshot_path()
        if group_path in paths:
            messagebox.showinfo("小组件", "小组件数据已刷新。", parent=self)
        elif paths:
            messagebox.showinfo(
                "小组件",
                "已刷新本地数据，但 macOS 没有允许写入系统小组件共享目录。\n如果弹出权限提示，请点 Allow。",
                parent=self,
            )
        else:
            messagebox.showinfo("小组件", "还没有可显示的单词。", parent=self)

    def import_vocab_library(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self,
            title="导入词库",
            filetypes=[
                ("词库文件", "*.xlsx *.csv *.tsv"),
                ("Excel", "*.xlsx"),
                ("CSV", "*.csv"),
                ("TSV", "*.tsv"),
                ("所有文件", "*.*"),
            ],
        )
        if not filename:
            return

        path = Path(filename)
        try:
            result = self.store.import_vocab_file(path)
        except Exception as exc:
            messagebox.showerror("导入失败", str(exc), parent=self)
            return

        self.words = self.store.all_words()
        self.refresh_stats(result["inserted"])
        self.update_candidates(self.search_entry.get() if hasattr(self, "search_entry") else "")
        self.store.export_widget_snapshot()
        messagebox.showinfo(
            "导入完成",
            f"新增 {result['inserted']} 个词条\n跳过 {result['skipped']} 个已有或重复词条\n忽略 {result['invalid']} 行无效数据",
            parent=self,
        )

    def build_search_tab(self) -> None:
        header = tk.Frame(self.search_tab, bg=BG)
        header.pack(fill="x", pady=(4, 18))
        tk.Label(header, text="搜索", bg=BG, fg=INK, font=("Helvetica Neue", 24, "bold")).pack(side="left")

        top = tk.Frame(self.search_tab, bg=BG)
        top.pack(fill="x")
        self.search_entry = InlineSuggestEntry(
            top,
            suggestion_provider=lambda prefix: [row.word for row in self.store.lookup_prefix(prefix, 10)],
            command=self.perform_search,
            change_command=self.update_candidates,
            placeholder="输入单词或词组",
        )
        self.search_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(top, text="添加", style="Accent.TButton", command=lambda: self.perform_search(self.search_entry.get())).pack(
            side="left", padx=(14, 0)
        )
        ttk.Button(top, text="新词/词组", command=self.open_new_word_dialog).pack(side="left", padx=(8, 0))
        ttk.Button(top, text="清空", style="Soft.TButton", command=self.clear_search).pack(side="left", padx=(8, 0))

        body = tk.Frame(self.search_tab, bg=BG)
        body.pack(fill="both", expand=True, pady=(22, 0))

        left = tk.Frame(body, bg=CARD, width=330, highlightthickness=1, highlightbackground=LINE)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="候选", bg=CARD, fg=MUTED, font=("Helvetica Neue", 12, "bold")).pack(
            anchor="w", padx=18, pady=(16, 10)
        )
        self.candidate_list = tk.Listbox(
            left,
            height=18,
            width=34,
            bd=0,
            highlightthickness=0,
            bg=CARD,
            fg=INK,
            selectbackground=SIDEBAR_DARK,
            selectforeground=INK,
            font=("Helvetica Neue", 13),
            activestyle="none",
            relief="flat",
        )
        self.candidate_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.candidate_list.bind("<Double-Button-1>", self.add_selected_candidate)
        self.candidate_list.bind("<Return>", self.add_selected_candidate)

        right = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        right.pack(side="left", fill="both", expand=True, padx=(18, 0))
        detail = tk.Frame(right, bg=CARD)
        detail.pack(fill="both", expand=True, padx=28, pady=26)
        self.result_word = tk.StringVar(value="准备搜索")
        self.result_phonetic = tk.StringVar(value="")
        self.result_definition = tk.StringVar(value="")
        self.result_status = tk.StringVar(value="")
        self.search_count_var = tk.StringVar(value="目前搜索次数：0 次")
        tk.Label(detail, textvariable=self.result_word, bg=CARD, fg=INK, font=("Helvetica Neue", 36, "bold")).pack(anchor="w")
        tk.Label(detail, textvariable=self.result_phonetic, bg=CARD, fg=CYAN, font=("Helvetica Neue", 16, "bold")).pack(
            anchor="w", pady=(5, 22)
        )
        tk.Label(
            detail,
            textvariable=self.result_definition,
            bg=CARD,
            fg=INK,
            wraplength=620,
            justify="left",
            font=("Helvetica Neue", 17),
        ).pack(anchor="w")
        tk.Label(detail, textvariable=self.result_status, bg=CARD, fg=TEAL, font=("Helvetica Neue", 13, "bold")).pack(
            anchor="w", pady=(28, 0)
        )
        tk.Label(detail, textvariable=self.search_count_var, bg=CARD, fg=INK, font=("Helvetica Neue", 13, "bold")).pack(
            anchor="w", pady=(16, 8)
        )

        history_frame = tk.Frame(detail, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        history_frame.pack(fill="both", expand=True, pady=(0, 0))
        history_frame.columnconfigure(0, weight=1)
        history_frame.rowconfigure(0, weight=1)
        self.search_history_table = ttk.Treeview(
            history_frame,
            columns=("searched_at",),
            show="headings",
            height=7,
            selectmode="browse",
        )
        self.search_history_table.heading("searched_at", text="搜索时间")
        self.search_history_table.column("searched_at", anchor="w", width=220, stretch=True)
        history_scroll = ttk.Scrollbar(history_frame, orient="vertical", command=self.search_history_table.yview)
        self.search_history_table.configure(yscrollcommand=history_scroll.set)
        self.search_history_table.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=10)
        history_scroll.grid(row=0, column=1, sticky="ns", padx=(0, 10), pady=10)

    def clear_search(self) -> None:
        self.search_entry.clear()
        self.candidate_list.delete(0, tk.END)
        self.result_word.set("准备搜索")
        self.result_phonetic.set("")
        self.result_definition.set("")
        self.result_status.set("")
        self.render_search_history(0, [])

    def render_search_history(self, search_count: int, history: list[str]) -> None:
        if not hasattr(self, "search_history_table"):
            return
        self.search_count_var.set(f"目前搜索次数：{search_count} 次")
        self.search_history_table.delete(*self.search_history_table.get_children())
        for searched_at in history:
            self.search_history_table.insert("", tk.END, values=(searched_at,))

    def update_candidates(self, text: str) -> None:
        self.current_candidates = self.store.lookup_prefix(text, 12) if text.strip() else []
        self.candidate_list.delete(0, tk.END)
        for row in self.current_candidates:
            definition = row.definition
            if len(definition) > 26:
                definition = f"{definition[:26]}..."
            self.candidate_list.insert(tk.END, f"{row.word}   {definition}")

    def add_selected_candidate(self, _event=None):
        selection = self.candidate_list.curselection()
        if not selection:
            return "break"
        row = self.current_candidates[selection[0]]
        self.search_entry.set(row.word)
        self.perform_search(row.word)
        return "break"

    def perform_search(self, text: str) -> None:
        query = text.strip()
        if not query:
            return
        row, added = self.store.add_to_notebook(query)
        if row is None:
            suggestions = self.store.lookup_prefix(query, 1)
            if suggestions:
                row, added = self.store.add_to_notebook(suggestions[0].word)
                self.search_entry.set(suggestions[0].word)
            else:
                self.result_word.set(query)
                self.result_phonetic.set("")
                self.result_definition.set("")
                self.result_status.set("没有在词库中找到，可以点“新词/词组”添加")
                self.render_search_history(0, [])
                return

        self.result_word.set(row.word)
        self.result_phonetic.set(row.phonetic)
        self.result_definition.set(row.definition)
        search_count, _last_searched_at = self.store.record_search(row.id)
        prefix = "已加入单词本" if added else "单词本里已经有它"
        self.result_status.set(prefix)
        self.render_search_history(search_count, self.store.search_history(row.id))
        self.refresh_stats()
        self.refresh_word_table()
        self.store.export_widget_snapshot()

    def open_new_word_dialog(self) -> None:
        dialog = NewWordDialog(self, self.search_entry.get())
        self.wait_window(dialog)
        if dialog.result is None:
            return

        word, phonetic, definition = dialog.result
        try:
            row, created, notebook_added = self.store.add_custom_word(word, phonetic, definition)
        except ValueError as exc:
            messagebox.showerror("添加单词/词组", str(exc), parent=self)
            return

        self.search_entry.set(row.word)
        self.result_word.set(row.word)
        self.result_phonetic.set(row.phonetic)
        self.result_definition.set(row.definition)
        if created:
            self.result_status.set("已添加到词库，并加入单词本")
        else:
            self.result_status.set("词库里已有这个词，已加入单词本" if notebook_added else "词库和单词本里已经有它")
        search_count, _last_searched_at = self.store.notebook_search_stats(row.id)
        self.render_search_history(search_count, self.store.notebook_search_history(row.id))
        self.update_candidates(row.word)
        self.refresh_stats()
        self.refresh_word_table()
        self.store.export_widget_snapshot()

    def build_list_tab(self) -> None:
        header = tk.Frame(self.list_tab, bg=BG)
        header.pack(fill="x", pady=(4, 18))
        tk.Label(header, text="我的单词", bg=BG, fg=INK, font=("Helvetica Neue", 24, "bold")).pack(side="left")
        toolbar = tk.Frame(header, bg=BG)
        toolbar.pack(side="right")
        ttk.Button(toolbar, text="刷新", style="Soft.TButton", command=self.refresh_word_table).pack(side="right")
        ttk.Button(toolbar, text="删除选中", command=self.remove_selected_words).pack(side="right", padx=(0, 8))

        table_frame = tk.Frame(self.list_tab, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        table_frame.pack(fill="both", expand=True)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = ("word", "phonetic", "definition", "search_count", "last_search", "practice", "errors", "added")
        self.word_table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")
        headings = {
            "word": "单词/词组",
            "phonetic": "音标",
            "definition": "解释",
            "search_count": "搜索次数",
            "last_search": "最近搜索",
            "practice": "背诵次数",
            "errors": "错次",
            "added": "加入时间",
        }
        widths = {
            "word": 120,
            "phonetic": 130,
            "definition": 330,
            "search_count": 80,
            "last_search": 150,
            "practice": 60,
            "errors": 60,
            "added": 145,
        }
        for column in columns:
            self.word_table.heading(column, text=headings[column])
            self.word_table.column(column, width=widths[column], anchor="w", stretch=column == "definition")
        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.word_table.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.word_table.xview)
        self.word_table.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.word_table.grid(row=0, column=0, sticky="nsew", padx=(12, 0), pady=12)
        y_scroll.grid(row=0, column=1, sticky="ns", padx=(0, 12), pady=12)
        x_scroll.grid(row=1, column=0, sticky="ew", padx=(12, 0), pady=(0, 12))
        self.refresh_word_table()

    def refresh_word_table(self) -> None:
        if not hasattr(self, "word_table"):
            return
        self.word_table.delete(*self.word_table.get_children())
        for row in self.store.notebook_rows():
            self.word_table.insert(
                "",
                tk.END,
                iid=str(row.id),
                values=(
                    row.word,
                    row.phonetic,
                    row.definition,
                    row.search_count,
                    row.last_searched_at or "",
                    row.practice_count,
                    row.error_count,
                    row.added_at or "",
                ),
            )
        self.refresh_stats()

    def remove_selected_words(self) -> None:
        selected = self.word_table.selection()
        if not selected:
            return
        for iid in selected:
            self.store.remove_from_notebook(int(iid))
        self.refresh_word_table()

    def build_practice_tab(self) -> None:
        header = tk.Frame(self.practice_tab, bg=BG)
        header.pack(fill="x", pady=(4, 18))
        tk.Label(header, text="背诵", bg=BG, fg=INK, font=("Helvetica Neue", 24, "bold")).pack(side="left")
        self.round_var = tk.StringVar(value="")
        tk.Label(header, textvariable=self.round_var, bg=BG, fg=MUTED, font=("Helvetica Neue", 12, "bold")).pack(
            side="right", pady=(6, 0)
        )

        toolbar = tk.Frame(self.practice_tab, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        toolbar.pack(fill="x", pady=(0, 16))
        inner = tk.Frame(toolbar, bg=CARD)
        inner.pack(fill="x", padx=16, pady=12)
        tk.Label(inner, text="题型", bg=CARD, fg=MUTED, font=("Helvetica Neue", 11, "bold")).pack(side="left", padx=(0, 10))
        for text, value in (("英译中", "en_to_zh"), ("中译英", "zh_to_en")):
            tk.Radiobutton(
                inner,
                text=text,
                variable=self.quiz_mode,
                value=value,
                bg=CARD,
                fg=INK,
                activebackground=CARD,
                activeforeground=TEAL,
                selectcolor=PALE,
                font=("Helvetica Neue", 12, "bold"),
                bd=0,
            ).pack(side="left", padx=(0, 16))

        tk.Frame(inner, bg=LINE, width=1, height=28).pack(side="left", padx=(0, 14))
        tk.Label(inner, text="范围", bg=CARD, fg=MUTED, font=("Helvetica Neue", 11, "bold")).pack(side="left", padx=(0, 10))
        for text, value in (("单词", "words"), ("词组", "phrases"), ("全部", "all")):
            tk.Radiobutton(
                inner,
                text=text,
                variable=self.quiz_scope,
                value=value,
                bg=CARD,
                fg=INK,
                activebackground=CARD,
                activeforeground=TEAL,
                selectcolor=PALE,
                font=("Helvetica Neue", 12, "bold"),
                bd=0,
            ).pack(side="left", padx=(0, 12))

        ttk.Button(inner, text="开始 40 个", style="Accent.TButton", command=self.start_quiz).pack(side="left", padx=(8, 0))
        self.submit_button = ttk.Button(inner, text="判断", command=self.submit_quiz)
        self.submit_button.pack(side="left", padx=(8, 0))
        self.submit_button.state(["disabled"])
        self.next_round_button = ttk.Button(inner, text="下一轮", style="Soft.TButton", command=self.next_quiz_round)
        self.next_round_button.pack(side="left", padx=(8, 0))
        self.next_round_button.state(["disabled"])

        self.practice_area = ScrollableFrame(self.practice_tab)
        self.practice_area.pack(fill="both", expand=True)
        self.render_empty_practice()

    def render_empty_practice(self) -> None:
        self.practice_area.clear()
        ttk.Label(
            self.practice_area.inner,
            text="先把单词或词组加入单词本，再开始背诵",
            style="Muted.TLabel",
            font=("Helvetica Neue", 18),
        ).pack(anchor="center", pady=90)

    def start_quiz(self) -> None:
        scope = self.quiz_scope.get()
        rows = self.store.sample_notebook(40, scope)
        if not rows:
            scope_name = {"words": "单词", "phrases": "词组", "all": "词条"}.get(scope, "词条")
            messagebox.showinfo("单词本", f"这个范围还没有可背诵的{scope_name}。")
            return
        self.quiz_round = 1
        self.quiz_recorded = False
        self.awaiting_next_round = False
        self.quiz_items = [{"row": row, "var": tk.StringVar(), "solved": False, "mistakes": 0, "status": ""} for row in rows]
        self.submit_button.state(["!disabled"])
        self.next_round_button.state(["disabled"])
        self.render_quiz()

    def prompt_for(self, row: WordRow) -> str:
        if self.quiz_mode.get() == "zh_to_en":
            return row.definition
        return f"{row.word}  {row.phonetic}".strip()

    def answer_for(self, row: WordRow) -> str:
        return row.word if self.quiz_mode.get() == "zh_to_en" else row.definition

    def render_quiz(self) -> None:
        self.practice_area.clear()
        total = len(self.quiz_items)
        solved = sum(1 for item in self.quiz_items if item["solved"])
        if total and solved == total:
            self.round_var.set(f"完成 · {solved}/{total}")
        else:
            self.round_var.set(f"第 {self.quiz_round} 轮 · {solved}/{total}")

        for idx, item in enumerate(self.quiz_items, start=1):
            row = item["row"]
            if not isinstance(row, WordRow):
                continue

            row_bg = "#EEF3F1" if item["solved"] else (CARD if idx % 2 else "#F8FCFA")
            prompt_fg = "#8A9A94" if item["solved"] else INK
            frame = tk.Frame(self.practice_area.inner, bg=row_bg, highlightthickness=1, highlightbackground=LINE)
            frame.pack(fill="x", pady=(0, 7), padx=(0, 2))
            frame.columnconfigure(1, weight=1)
            frame.columnconfigure(2, minsize=280)
            frame.columnconfigure(3, minsize=250)

            tk.Label(frame, text=f"{idx:02d}", bg=frame["bg"], fg=MUTED, width=4, font=("Helvetica Neue", 12, "bold")).grid(
                row=0, column=0, padx=(10, 6), pady=10, sticky="n"
            )
            tk.Label(
                frame,
                text=self.prompt_for(row),
                bg=frame["bg"],
                fg=prompt_fg,
                anchor="w",
                justify="left",
                wraplength=380,
                font=("Helvetica Neue", 13),
            ).grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=10)

            entry = tk.Entry(
                frame,
                textvariable=item["var"],
                font=("Helvetica Neue", 13),
                relief="flat",
                bd=4,
                fg=prompt_fg if item["solved"] else INK,
                bg="white",
                disabledbackground="#EEF2F0" if item["solved"] else "white",
                disabledforeground="#98A6A0" if item["solved"] else INK,
                width=28,
            )
            entry.grid(row=0, column=2, sticky="ew", padx=(0, 10), pady=10)
            if item["solved"] or self.awaiting_next_round:
                entry.configure(state="disabled")

            status_text = str(item.get("status", ""))
            status_color = RIGHT if item["solved"] else WRONG
            tk.Label(
                frame,
                text=status_text,
                bg=frame["bg"],
                fg=status_color,
                anchor="w",
                justify="left",
                wraplength=250,
                font=("Helvetica Neue", 12),
            ).grid(row=0, column=3, sticky="ew", padx=(0, 12), pady=10)

        first_open = next((item for item in self.quiz_items if not item["solved"]), None)
        if first_open:
            if not self.awaiting_next_round:
                self.after(80, self.focus_first_quiz_entry)

    def clear_quiz_answers(self) -> None:
        if not self.quiz_items:
            return
        if self.awaiting_next_round:
            self.next_quiz_round()
            return
        changed = False
        for item in self.quiz_items:
            if item["solved"]:
                continue
            var = item.get("var")
            if isinstance(var, tk.StringVar):
                var.set("")
                item["status"] = ""
                changed = True
        if changed:
            self.render_quiz()

    def focus_first_quiz_entry(self) -> None:
        for child in self.practice_area.inner.winfo_children():
            for grandchild in child.winfo_children():
                if isinstance(grandchild, tk.Entry) and str(grandchild.cget("state")) != "disabled":
                    grandchild.focus_set()
                    return

    def submit_quiz(self) -> None:
        if not self.quiz_items or self.awaiting_next_round:
            return
        for item in self.quiz_items:
            if item["solved"]:
                continue
            row = item["row"]
            if not isinstance(row, WordRow):
                continue
            var = item["var"]
            if not isinstance(var, tk.StringVar):
                continue
            if answer_matches(row, self.quiz_mode.get(), var.get()):
                item["solved"] = True
                item["status"] = "正确"
            else:
                item["mistakes"] = int(item.get("mistakes", 0)) + 1
                item["status"] = f"正确：{self.answer_for(row)}"

        if all(item["solved"] for item in self.quiz_items):
            if not self.quiz_recorded:
                self.store.record_practice(self.quiz_items)
                self.quiz_recorded = True
                self.refresh_word_table()
            self.round_var.set(f"完成 · {len(self.quiz_items)}/{len(self.quiz_items)}")
            self.submit_button.state(["disabled"])
            self.next_round_button.state(["disabled"])
            self.awaiting_next_round = False
            self.store.export_widget_snapshot()
            messagebox.showinfo("背诵完成", "这一组已经全部答对。")
        else:
            self.awaiting_next_round = True
            self.submit_button.state(["disabled"])
            self.next_round_button.state(["!disabled"])
        self.render_quiz()

    def next_quiz_round(self) -> None:
        if not self.quiz_items or not self.awaiting_next_round:
            return
        for item in self.quiz_items:
            if item["solved"]:
                continue
            var = item.get("var")
            if isinstance(var, tk.StringVar):
                var.set("")
            item["status"] = ""
        self.quiz_round += 1
        self.awaiting_next_round = False
        self.submit_button.state(["!disabled"])
        self.next_round_button.state(["disabled"])
        self.render_quiz()

    def hide_window(self) -> None:
        self.withdraw()

    def reopen_window(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()
        try:
            from AppKit import NSApplication

            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:
            pass

    def quit_app(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        try:
            self.store.close()
        finally:
            self.destroy()

    def on_close(self) -> None:
        self.hide_window()


def self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="vocab_app_self_test_") as tmpdir:
        test_db = Path(tmpdir) / "vocab.db"
        store = VocabularyStore(test_db, SOURCE_XLSX)
        imported = store.ensure_source_loaded(force=True)
        assert imported > 9000, imported
        assert store.source_count() > 9000
        row, added = store.add_to_notebook("call")
        assert row is not None and added
        baseline_row = next(item for item in store.notebook_rows() if item.word == "call")
        assert baseline_row.search_count == 1 and baseline_row.last_searched_at == baseline_row.added_at
        search_count, last_search = store.record_search(row.id)
        assert search_count == 1 and last_search
        search_count, last_search = store.record_search(row.id)
        assert search_count == 2 and last_search
        search_history = store.search_history(row.id)
        assert len(search_history) == 2 and search_history[0] >= search_history[1]
        call_row = next(item for item in store.notebook_rows() if item.word == "call")
        assert call_row.search_count == 2 and call_row.last_searched_at == last_search
        assert answer_matches(row, "zh_to_en", "CALL")
        assert answer_matches(row, "en_to_zh", "打电话")
        sample = store.sample_notebook(40)
        assert len(sample) == 1
        custom, created, custom_added = store.add_custom_word("neuroplasticity", "[ˌnʊroʊplæˈstɪsəti]", "n.神经可塑性")
        assert created and custom_added
        assert store.lookup_exact("neuroplasticity") is not None
        custom_row = next(item for item in store.notebook_rows() if item.word == "neuroplasticity")
        assert custom_row.search_count == 1
        assert answer_matches(custom, "zh_to_en", "neuroplasticity")
        assert answer_matches(custom, "en_to_zh", "神经可塑性")
        phrase, phrase_created, phrase_added = store.add_custom_word("break the ice", "", "打破僵局")
        assert phrase_created and phrase_added
        assert is_phrase_text(phrase.word)
        assert answer_matches(phrase, "zh_to_en", "break the ice")
        assert answer_matches(phrase, "en_to_zh", "僵局")
        word_sample = store.sample_notebook(40, "words")
        assert word_sample and all(not is_phrase_text(item.word) for item in word_sample)
        phrase_sample = store.sample_notebook(40, "phrases")
        assert len(phrase_sample) == 1 and phrase_sample[0].word == "break the ice"
        all_sample = store.sample_notebook(40, "all")
        assert any(item.word == "break the ice" for item in all_sample)
        existing, existing_created, existing_added = store.add_custom_word("call", "", "自定义释义不覆盖原词库")
        assert existing.word == "call" and not existing_created and not existing_added
        imported_result = store.import_vocab_rows(
            [
                ["word", "phonetic", "definition"],
                ["codexwordalpha", "[ˈkoʊdeks wɜːrd]", "n.测试导入词"],
                ["take into account", "", "考虑"],
                ["neuroplasticity", "", "重复词应跳过"],
                ["", "", "无效行"],
            ]
        )
        assert imported_result == {"inserted": 2, "skipped": 1, "invalid": 1}
        imported = store.lookup_exact("codexwordalpha")
        assert imported is not None and answer_matches(imported, "en_to_zh", "测试导入词")
        imported_phrase = store.lookup_exact("take into account")
        assert imported_phrase is not None and answer_matches(imported_phrase, "zh_to_en", "take into account")
        csv_path = Path(tmpdir) / "mini_vocab.csv"
        csv_path.write_text("单词,音标,解释\nmetacognition,,元认知\n", encoding="utf-8")
        csv_result = store.import_vocab_file(csv_path)
        assert csv_result["inserted"] == 1
        store.close()
    print("self-test ok")
    return 0


def tk_smoke_test() -> int:
    root = tk.Tk()
    root.withdraw()
    root.update_idletasks()
    root.destroy()
    print("tk-smoke-test ok")
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        return self_test()
    if len(sys.argv) > 1 and sys.argv[1] == "--tk-smoke-test":
        return tk_smoke_test()
    app = VocabApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Project Gutenberg's catalogue, kept as a local search index.

Project Gutenberg blocks programs that search its website, and asks them to use
its weekly catalogue file instead:
https://www.gutenberg.org/policy/robot_access
"""

import csv
import gzip
import io
import os
import re
import sqlite3
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
MAX_AGE = 7 * 86400
RETRY = 3600


def words_of(text):
    return re.findall(r"\w+", text)


class Catalog:
    def __init__(self, folder):
        self.path = Path(folder) / "gutenberg.db"

    def age(self):
        """Return the seconds since the last import, or None before the first."""
        try:
            return time.time() - self.path.stat().st_mtime
        except FileNotFoundError:
            return None

    def load(self, compressed):
        """Replace the index with the contents of pg_catalog.csv.gz."""
        new = self.path.with_suffix(".new")
        new.unlink(missing_ok=True)
        with gzip.open(io.BytesIO(compressed), "rt", encoding="utf-8", newline="") as text:
            books = (
                (int(row["Text#"]), " ".join(row["Title"].split()), row["Authors"], row["Language"])
                for row in csv.DictReader(text) if row["Type"] == "Text"
            )
            with closing(sqlite3.connect(new)) as db, db:
                db.execute(
                    "CREATE VIRTUAL TABLE books USING fts5(title, authors, language UNINDEXED,"
                    " tokenize = 'unicode61 remove_diacritics 2')"
                )
                db.executemany(
                    "INSERT INTO books (rowid, title, authors, language) VALUES (?, ?, ?, ?)", books
                )
                count = db.execute("SELECT count(*) FROM books").fetchone()[0]
        if not count:
            raise ValueError("The catalogue has no books.")
        # Searches that are running keep the old file.
        os.replace(new, self.path)
        return count

    def search(self, query, limit):
        """Return (id, title, authors, language) for books with every word."""
        match = " ".join(f'"{word}"' for word in words_of(query))
        if not match:
            return []
        with closing(sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            return db.execute(
                "SELECT rowid, title, authors, language FROM books WHERE books MATCH ?"
                " ORDER BY bm25(books, 2, 1), rowid LIMIT ?", (match, limit),
            ).fetchall()


def start_refreshing(catalog, fetch):
    """Import the catalogue in the background now, if needed, and every week."""
    def run():
        while True:
            age = catalog.age()
            wait = 0 if age is None else MAX_AGE - age
            if wait <= 0:
                try:
                    print(f"Imported {catalog.load(fetch(CATALOG_URL))} Gutenberg books.", flush=True)
                    wait = MAX_AGE
                except Exception as error:  # Keep the old index, and try again later.
                    print(f"Can't update the Gutenberg catalogue: {error!r}", file=sys.stderr, flush=True)
                    wait = RETRY
            time.sleep(min(wait, 86400))

    threading.Thread(target=run, daemon=True).start()

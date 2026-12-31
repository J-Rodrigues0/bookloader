"""The book sites. Each one only has books that are free to download legally."""

import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import quote, urlencode

from catalog import words_of

# Name in the URL and label of each format, in the order of the buttons.
FORMATS = {"epub": "EPUB", "pdf": "PDF", "mobi": "MOBI", "azw3": "AZW3", "txt": "TXT"}

# The sites ask programs to say what they are.
USER_AGENT = "bookloader/1.0 (personal book search)"
TIMEOUT = 12
LIMIT = 100  # books from each site


@dataclass
class Book:
    title: str
    author: str
    source: str
    page: str
    year: str = ""
    downloads: dict = field(default_factory=dict)  # format: address
    id: str = ""  # what file() of the site needs


class NotReady(Exception):
    """The site can't be searched yet. The message says why."""


def open_url(url, timeout=TIMEOUT):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    return urllib.request.urlopen(request, timeout=timeout)


def fetch(url, timeout=TIMEOUT):
    with open_url(url, timeout) as response:
        return response.read()


def fetch_json(url):
    return json.loads(fetch(url))


def first(value):
    """Return a value that can be missing, single or a list, as one text."""
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "")


def fold(text):
    """Return the text without accents and capitals, to compare words."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


class Gutenberg:
    name = "Project Gutenberg"
    # Gutenberg makes these from every text.
    files = {"epub": "epub3.images", "mobi": "kindle.images", "azw3": "kf8.images", "txt": "txt.utf-8"}
    # Its website is only for people. Programs get the same files from its mirror:
    # https://www.gutenberg.org/MIRRORS.ALL
    mirror = "https://gutenberg.pglaf.org/cache/epub"
    mirror_files = {"epub": "pg{}-images-3.epub", "mobi": "pg{}-images.mobi",
                    "azw3": "pg{}-images-kf8.mobi", "txt": "pg{}.txt"}

    def __init__(self, catalog):
        self.catalog = catalog

    def file(self, identifier, wanted):
        """Return the address of a book's file for a program, or None without that format."""
        if wanted not in self.mirror_files or not re.fullmatch(r"[1-9][0-9]{0,6}", identifier):
            return None
        return f"{self.mirror}/{identifier}/" + self.mirror_files[wanted].format(identifier)

    def search(self, query):
        if self.catalog.age() is None:
            raise NotReady("The list of books is still downloading. Try again in a minute.")
        return [
            Book(title, self.author(authors), self.name, f"https://www.gutenberg.org/ebooks/{number}",
                 downloads={
                     name: f"https://www.gutenberg.org/ebooks/{number}.{file}"
                     for name, file in self.files.items()
                 }, id=str(number))
            for number, title, authors, _ in self.catalog.search(query, LIMIT)
        ]

    @staticmethod
    def author(authors):
        """Turn "Stoker, Bram, 1847-1912; ..." into "Stoker, Bram"."""
        return re.sub(r",? (\d|active|-).*$", "", authors.split(";")[0]).strip()


class InternetArchive:
    name = "Internet Archive"
    # Scans made by libraries. Anyone can upload to the other collections, so
    # those also have books that are still in copyright.
    collections = ("americana", "toronto", "europeanlibraries", "library_of_congress", "cdl")
    formats = {
        "epub": ("EPUB",),
        "pdf": ("Text PDF", "Additional Text PDF", "Image Container PDF"),
        "txt": ("DjVuTXT",),
    }

    def search(self, query):
        words = " AND ".join(f'(title:"{word}" OR creator:"{word}")' for word in words_of(query))
        collections = " OR ".join(self.collections)
        # Copyright in the United States ends 95 years after the book came out.
        last_year = date.today().year - 96
        url = "https://archive.org/advancedsearch.php?" + urlencode({
            "q": f"{words} AND mediatype:texts AND collection:({collections})"
                 " AND NOT access-restricted-item:true"
                 f" AND (date:[1000-01-01 TO {last_year}-12-31]"
                 " OR possible-copyright-status:NOT_IN_COPYRIGHT)",
            "fl[]": ["identifier", "title", "creator", "year", "format"],
            "sort[]": "downloads desc", "rows": LIMIT, "output": "json",
        }, doseq=True)
        books = []
        for item in fetch_json(url)["response"]["docs"]:
            identifier = item["identifier"]
            available = item.get("format") or []
            books.append(Book(
                first(item.get("title")), first(item.get("creator")), self.name,
                f"https://archive.org/details/{quote(identifier)}", first(item.get("year")),
                {
                    name: "/download?" + urlencode({"id": identifier, "format": name})
                    for name, kinds in self.formats.items() if set(kinds) & set(available)
                }, identifier,
            ))
        return books

    def file(self, identifier, wanted):
        """Return the address of a book's file, or None without that format."""
        if wanted not in self.formats or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,199}", identifier, re.A):
            return None
        files = fetch_json(f"https://archive.org/metadata/{identifier}/files").get("result") or []
        for kind in self.formats[wanted]:
            for file in files:
                if file.get("format") == kind and file.get("private") != "true":
                    return f"https://archive.org/download/{identifier}/{quote(file['name'])}"
        return None


class Wikisource:
    name = "Wikisource"
    # Wikisource makes the file when it is asked for. It also has other formats,
    # but did not deliver them within 100 seconds when tried.

    def search(self, query):
        words = " ".join(f'intitle:"{word}"' for word in words_of(query))
        url = "https://en.wikisource.org/w/api.php?" + urlencode({
            "action": "query", "format": "json", "formatversion": 2,
            "generator": "search", "gsrsearch": words, "gsrnamespace": 0, "gsrlimit": LIMIT,
            "prop": "pageprops", "ppprop": "disambiguation",
        })
        pages = fetch_json(url).get("query", {}).get("pages", [])
        books = []
        for page in sorted(pages, key=lambda page: page["index"]):
            title = page["title"]
            # A slash means a chapter of a book.
            if "/" in title or "disambiguation" in page.get("pageprops", {}):
                continue
            books.append(Book(
                title, "", self.name, "https://en.wikisource.org/wiki/" + quote(title.replace(" ", "_")),
                downloads={"epub": self.file(title, "epub")}, id=title,
            ))
        return books[:LIMIT]

    def file(self, title, wanted):
        """Return the address of a book's file, or None without that format."""
        # No page title has these characters, and a slash means a chapter.
        if wanted != "epub" or not re.fullmatch(r"[^/#<>\[\]{|}\x00-\x1f]{1,255}", title):
            return None
        return "https://ws-export.wmcloud.org/?" + urlencode(
            {"lang": "en", "format": "epub-3", "page": title})


def rank(book, query):
    """Return a sort key that puts the closest titles first."""
    wanted = " ".join(words_of(fold(query)))
    title = " ".join(words_of(fold(book.title)))
    if title == wanted:
        return 0
    if title.startswith(wanted + " "):
        return 1
    return 2 if f" {wanted} " in f" {title} " else 3


def matches(book, query):
    """Tell whether every word is in the title or the author."""
    words = set(words_of(fold(f"{book.title} {book.author}")))
    return words.issuperset(words_of(fold(query)))


def search_all(sources, query, wanted=None):
    """Search all sites at once. Return (books, {site: problem}).

    With a wanted format, only books that have it are returned, with all their formats.
    """
    pool = ThreadPoolExecutor(len(sources))
    searches = [(source, pool.submit(source.search, query)) for source in sources]
    pool.shutdown(wait=False)
    books, problems = [], {}
    for source, search in searches:
        try:
            books += search.result(timeout=TIMEOUT + 3)
        except NotReady as error:
            problems[source.name] = str(error)
        except (Exception, FutureTimeout) as error:  # One broken site must not hide the others.
            print(f"{source.name}: {error!r}", flush=True)
            problems[source.name] = "No answer. Try again later."
    books = [
        book for book in books
        if (wanted in book.downloads if wanted else book.downloads) and matches(book, query)
    ]
    return sorted(books, key=lambda book: rank(book, query)), problems

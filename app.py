"""Search for free books on several sites. Uses only the standard library."""

import html
import json
import os
import re
import tempfile
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from catalog import Catalog, start_refreshing
from sources import FORMATS, Gutenberg, InternetArchive, Wikisource, fetch, open_url, search_all, words_of
from visits import VISIT_SCRIPT, Visits

VERSION_FILE = Path(__file__).with_name("VERSION")
STYLE = Path(__file__).with_name("style.css").read_text()
KOBO_SCRIPT = Path(__file__).with_name("kobo.js").read_text()
KOBO_FORMATS = ("epub", "pdf", "mobi", "txt")  # Kobo does not list AZW3
FILE_TIMEOUT = 60  # Wikisource makes the file first
BLOCK = 64 * 1024
# Makes udisks open the Kobo in /media, for everyone on the computer.
LINUX_FIX = """\
echo 'ENV{ID_FS_LABEL}=="KOBOeReader", ENV{UDISKS_FILESYSTEM_SHARED}="1"' | sudo tee /etc/udev/rules.d/99-kobo.rules
sudo udevadm control --reload"""
MAX_QUERY = 200
PAGE_SIZES = (5, 10, 50, 100)  # the first is the default
CACHE_SECONDS = 600
# Shorter when a site did not answer, but long enough to go through the pages.
CACHE_SECONDS_INCOMPLETE = 60
CACHE_SIZE = 100


def read_version(path=VERSION_FILE):
    """Return the version the deployment wrote, or "dev" when there is none."""
    try:
        return path.read_text().strip() or "dev"
    except FileNotFoundError:
        return "dev"


# Read once at startup, so the page shows the version that is really running.
VERSION = read_version()


def file_name(book):
    """Return a name for the book's file, without the extension, that the Kobo's drive allows."""
    def clean(text, length):
        text = "".join(
            " " if c in '\\/:*?"<>|' or unicodedata.category(c)[0] == "C" else c for c in text
        )
        # The browser refuses names with a dot, a tilde or a space at the ends.
        return " ".join(text.split())[:length].strip(" .~")

    author = clean(book.author, 40)
    return f"{clean(book.title, 80) or 'Book'}{f' - {author}' if author else ''} ({clean(book.source, 25)})"


def render_kobo_button(book, wanted):
    """Return the button that kobo.js shows while a Kobo is connected."""
    formats = [name for name in KOBO_FORMATS if name in book.downloads]
    if not formats:
        return ""
    values = {
        "file": "/file?" + urlencode({"source": book.source, "id": book.id}),
        "name": file_name(book),
        "formats": " ".join(formats),
        "selected": wanted if wanted in formats else formats[0],
    }
    data = "".join(f' data-{name}="{html.escape(value)}"' for name, value in values.items())
    return f'<button type="button" class="load"{data} hidden>Load to Kobo</button>'


def render_book(book, wanted=None):
    """Return a result, with the wanted format first and the others less prominent."""
    title = html.escape(book.title)
    about = " · ".join(html.escape(part) for part in (book.author, book.year, book.source) if part)
    buttons = "".join(
        f'<a class="{"button" if wanted in (None, name) else "button other"}" href="{html.escape(book.downloads[name])}" rel="noreferrer"'
        f' aria-label="Download {title} as .{name}">.{name}</a>'
        for name in sorted(FORMATS, key=lambda name: name != wanted)
        if name in book.downloads
    )
    return (
        f'<li><h2><a href="{html.escape(book.page)}" rel="noreferrer">{title}</a></h2>'
        f"<p>{about}</p><div>{buttons}{render_kobo_button(book, wanted)}</div></li>"
    )


def render_pager(query, wanted, page, last, size):
    """Return the links to other pages, the page selector and the choice of page size."""
    values = {"q": query, "format": wanted or "", "size": size}

    def link(**changes):
        return html.escape("/?" + urlencode({**values, **changes}))

    pages = ""
    if last > 1:
        fields = "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(str(value))}">'
            for name, value in values.items()
        )
        options = "".join(
            f'<option{" selected" if number == page else ""}>{number}</option>'
            for number in range(1, last + 1)
        )
        previous = f'<a href="{link(page=page - 1)}" rel="prev">Previous</a>' if page > 1 else ""
        following = f'<a href="{link(page=page + 1)}" rel="next">Next</a>' if page < last else ""
        pages = (
            f'<nav aria-label="Pages">{previous}<form id="pages" action="/">{fields}'
            f'<label>Page <select name="page">{options}</select> of {last}</label>'
            f"<noscript><button>Go</button></noscript></form>{following}</nav>"
        )
    sizes = "".join(
        f'<a href="{link(size=other)}"{" aria-current=true" if other == size else ""}>{other}</a>'
        for other in PAGE_SIZES
    )
    return f'<div class="pager">{pages}<nav aria-label="Books per page">Per page:{sizes}</nav></div>'


def render_page(query="", wanted=None, books=None, problems=None, message="", page=1, size=PAGE_SIZES[0]):
    options = '<option value="">Any format</option>' + "".join(
        f'<option value="{name}"{" selected" if name == wanted else ""}>{label}</option>'
        for name, label in FORMATS.items()
    )
    results = f'<p class="note" role="alert">{html.escape(message)}</p>' if message else ""
    if books is not None:
        kind = f" as {FORMATS[wanted]}" if wanted else ""
        count = f"{len(books)} {'book' if len(books) == 1 else 'books'}" if books else "No books found"
        results += f'<p class="note">{count}{kind}</p>'
        results += "".join(
            f'<p class="note">{html.escape(name)}: {html.escape(problem)}</p>'
            for name, problem in problems.items()
        )
        last = max(1, -(-len(books) // size))
        page = min(page, last)
        shown = books[(page - 1) * size:page * size]
        results += f"<ul>{''.join(render_book(book, wanted) for book in shown)}</ul>"
        if len(books) > PAGE_SIZES[0]:
            results += render_pager(query, wanted, page, last, size)
    name = html.escape(query)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>{name + " - " if name else ""}Book search</title>
<style>
{STYLE}</style>
</head>
<body>
<h1>Book search</h1>
<form class="search" action="/">
<input type="search" name="q" value="{name}" maxlength="{MAX_QUERY}" required
 placeholder="Title or author" aria-label="Title or author">
<select name="format" aria-label="File format">{options}</select>
<input type="hidden" name="size" value="{size}">
<button>Search</button>
</form>
<div id="kobo" hidden>
<p><span role="status"></span> <button type="button">Connect Kobo</button></p>
<details hidden>
<summary>The browser refuses the Kobo's drive?</summary>
<p>Some Linux systems open USB drives in <code>/run/media</code>, which the browser blocks.
Run this once in a terminal, then unplug the Kobo and connect it again. It opens in <code>/media</code> from then on.</p>
<pre>{html.escape(LINUX_FIX)}</pre>
</details>
</div>
{results}
<dialog id="load" aria-labelledby="load-title">
<form method="dialog">
<h2 id="load-title"></h2>
<fieldset><legend>Format</legend></fieldset>
<progress hidden></progress>
<p role="status"></p>
<div><button value="load">Load</button><button type="button" class="other">Cancel</button></div>
</form>
</dialog>
<footer>Version {html.escape(VERSION)}</footer>
<script>
const button = document.querySelector("button");
document.querySelector("form").addEventListener("submit", () => {{ button.textContent = "Searching…"; }});
const pages = document.querySelector("#pages");
pages?.addEventListener("change", () => pages.submit());
addEventListener("pageshow", () => {{ button.textContent = "Search"; pages?.reset(); }});
</script>
<script>
{KOBO_SCRIPT}</script>
<script>{VISIT_SCRIPT}</script>
</body>
</html>
"""


def read_number(text):
    """Return a whole number from the address, or 1 when it is missing or odd."""
    return int(text) if text and re.fullmatch(r"[1-9][0-9]{0,5}", text) else 1


class Server(ThreadingHTTPServer):
    def __init__(self, address, sources, archive):
        super().__init__(address, Handler)
        self.sources = sources
        self.archive = archive
        self.visits = Visits()
        self.cache = {}
        self.lock = threading.Lock()

    def search(self, query, wanted):
        """Search, and remember the answer so that the sites get fewer requests."""
        key = (" ".join(words_of(query)).casefold(), wanted)
        with self.lock:
            saved = self.cache.get(key)
        if saved and time.monotonic() < saved[0]:
            return saved[1]
        result = search_all(self.sources, query, wanted)
        seconds = CACHE_SECONDS_INCOMPLETE if result[1] else CACHE_SECONDS
        with self.lock:
            self.cache.pop(key, None)
            while len(self.cache) >= CACHE_SIZE:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (time.monotonic() + seconds, result)
        return result


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        values = {name: found[0] for name, found in parse_qs(url.query).items()}
        wanted = values.get("format")
        if wanted not in FORMATS:
            wanted = None
        if url.path == "/":
            query = " ".join(values.get("q", "")[:MAX_QUERY].split())
            size = read_number(values.get("size"))
            size = size if size in PAGE_SIZES else PAGE_SIZES[0]
            found = self.server.search(query, wanted) if words_of(query) else ()
            page = read_number(values.get("page"))
            self.reply_page(200, render_page(query, wanted, *found, page=page, size=size))
        elif url.path == "/download":
            self.download(values.get("id", ""), wanted)
        elif url.path == "/file":
            self.pass_on(values.get("source"), values.get("id", ""), wanted)
        elif url.path == "/health":
            self.reply(200, "application/json", json.dumps({
                "version": VERSION, "visits": self.server.visits.count,
            }))
        else:
            self.reply(404, "text/plain; charset=utf-8", "Not found\n")

    def do_POST(self):
        if self.path == "/visit":
            self.server.visits.add()
            self.send_response(204)
            self.end_headers()
        else:
            self.reply(404, "text/plain; charset=utf-8", "Not found\n")

    def download(self, identifier, wanted):
        """Send the browser to the file, whose name only the Internet Archive knows."""
        try:
            address = self.server.archive.file(identifier, wanted)
        except Exception as error:  # Network errors come in many types.
            self.log_error("Can't find the file: %r", error)
            self.reply_page(502, render_page(message="The Internet Archive did not answer. Try again later."))
            return
        if address is None:
            self.reply_page(404, render_page(message="This book is not available in that format."))
            return
        self.send_response(302)
        self.send_header("Location", address)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def pass_on(self, name, identifier, wanted):
        """Pass a book's file on to kobo.js, because the sites don't let a page read their files."""
        source = next((source for source in self.server.sources if source.name == name), None)
        try:
            address = source and source.file(identifier, wanted)
            if not address:
                self.reply(404, "text/plain; charset=utf-8", "Not found\n")
                return
            response = open_url(address, FILE_TIMEOUT)
        except Exception as error:  # Network errors come in many types.
            self.log_error("Can't get the file: %r", error)
            self.reply(502, "text/plain; charset=utf-8", "The site did not answer\n")
            return
        with response:
            if response.headers.get_content_type() == "text/html":  # an error page, not a book
                self.reply(502, "text/plain; charset=utf-8", "The site did not send the book\n")
                return
            length = response.headers.get("Content-Length")
            # Without a length, only chunks show the page that a file is incomplete.
            self.protocol_version = "HTTP/1.1"
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.send_header(*(("Content-Length", length) if length else ("Transfer-Encoding", "chunked")))
            self.end_headers()
            try:
                while block := response.read(BLOCK):
                    self.wfile.write(block if length else b"%x\r\n%b\r\n" % (len(block), block))
                if not length:
                    self.wfile.write(b"0\r\n\r\n")
            except Exception as error:  # The page sees that the file is incomplete.
                self.log_error("The file broke off: %r", error)

    def log_request(self, code="-", size="-"):
        # pi-status asks for this every minute, which would fill the journal.
        if self.path != "/health":
            super().log_request(code, size)

    def reply_page(self, code, page):
        self.reply(code, "text/html; charset=utf-8", page)

    def reply(self, code, content_type, body):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8081"))
    # systemd sets STATE_DIRECTORY to a folder that survives new versions.
    folder = os.environ.get("STATE_DIRECTORY") or tempfile.mkdtemp(prefix="bookloader-")
    catalog = Catalog(folder)
    archive = InternetArchive()
    server = Server((host, port), [Gutenberg(catalog), archive, Wikisource()], archive)
    start_refreshing(catalog, lambda url: fetch(url, timeout=120))
    print(f"Serving version {VERSION} on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

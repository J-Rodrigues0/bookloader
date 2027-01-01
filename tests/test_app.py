import gzip
import json
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import app
import sources
from catalog import Catalog
from sources import Book, Gutenberg, InternetArchive, NotReady, Wikisource, search_all

CSV = """Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves
345,Text,1995-10-01,Dracula,en,"Stoker, Bram, 1847-1912",,,
6534,Text,2004-09-01,"Dracula's Guest
and Other Stories",en,"Stoker, Bram, 1847-1912; Someone, Else",,,
55752,Text,2017-10-15,Os Maias,pt,"Queirós, Eça de, 1845-1900",,,
99,Sound,2004-09-01,Dracula,en,"Stoker, Bram, 1847-1912",,,
"""


class FakeSource:
    def __init__(self, name, result):
        self.name, self.result, self.calls = name, result, 0
        self.address = None

    def search(self, query):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return [Book(**book) for book in self.result]

    def file(self, identifier, wanted):
        return self.address if (identifier, wanted) == ("7", "epub") else None


class FakeSite(BaseHTTPRequestHandler):
    """Sends "book" with a length, in chunks, or broken off halfway."""

    def do_GET(self):
        self.protocol_version = "HTTP/1.1"
        self.close_connection = True
        kind = self.path.strip("/")
        self.send_response(503 if kind == "down" else 200)
        self.send_header("Content-Type", "text/html" if kind == "page" else "application/epub+zip")
        if "chunks" in kind:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"4\r\nbook\r\n" + (b"" if "broken" in kind else b"0\r\n\r\n"))
        else:
            self.send_header("Content-Length", "9" if "broken" in kind else "4")
            self.end_headers()
            self.wfile.write(b"book")

    def log_message(self, *args):
        pass


def book(title="Dracula", source="A", formats=("epub", "pdf"), **more):
    downloads = {name: f"https://example.org/{name}" for name in formats}
    return {"title": title, "author": "Bram Stoker", "source": source,
            "page": "https://example.org", "downloads": downloads, **more}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.catalog = Catalog(folder.name)

    def test_search(self):
        self.assertIsNone(self.catalog.age())
        with self.assertRaises(NotReady):
            Gutenberg(self.catalog).search("dracula")

        self.assertEqual(self.catalog.load(gzip.compress(CSV.encode())), 3)
        self.assertLess(self.catalog.age(), 60)
        found = Gutenberg(self.catalog).search("dracula stoker")
        self.assertEqual([b.title for b in found], ["Dracula", "Dracula's Guest and Other Stories"])
        self.assertEqual(found[1].author, "Stoker, Bram")
        self.assertEqual(found[0].downloads["epub"], "https://www.gutenberg.org/ebooks/345.epub3.images")
        self.assertEqual(Gutenberg(self.catalog).search("eca queiros")[0].title, "Os Maias")
        self.assertEqual(self.catalog.search('" OR *', 5), [])

    def test_a_bad_file_keeps_the_old_index(self):
        self.catalog.load(gzip.compress(CSV.encode()))
        with self.assertRaises(ValueError):
            self.catalog.load(gzip.compress(CSV.splitlines()[0].encode()))
        self.assertEqual(len(self.catalog.search("maias", 5)), 1)


class SourceTests(unittest.TestCase):
    def answer(self, value):
        patch = mock.patch.object(sources, "fetch", return_value=json.dumps(value).encode())
        self.addCleanup(patch.stop)
        return patch.start()

    def test_internet_archive(self):
        fetch = self.answer({"response": {"docs": [
            {"identifier": "dracula00stok", "title": "Dracula", "creator": ["Stoker, Bram"],
             "year": 1897, "format": ["Text PDF", "EPUB", "Metadata"]},
            {"identifier": "bare"},
        ]}})
        found, bare = InternetArchive().search("dracula")
        self.assertEqual((found.author, found.year), ("Stoker, Bram", "1897"))
        self.assertEqual(list(found.downloads), ["epub", "pdf"])
        self.assertEqual(found.downloads["pdf"], "/download?id=dracula00stok&format=pdf")
        self.assertEqual(bare.downloads, {})
        url = urllib.parse.unquote_plus(fetch.call_args.args[0])
        self.assertIn("NOT access-restricted-item:true", url)
        self.assertIn(f"TO {date.today().year - 96}-12-31]", url)

    def test_internet_archive_file(self):
        fetch = self.answer({"result": [
            {"name": "private.pdf", "format": "Text PDF", "private": "true"},
            {"name": "a b.pdf", "format": "Text PDF"},
        ]})
        archive = InternetArchive()
        self.assertEqual(archive.file("x1", "pdf"), "https://archive.org/download/x1/a%20b.pdf")
        self.assertIsNone(archive.file("x1", "epub"))
        fetch.reset_mock()
        for bad in ("../x", "a/b", "", "a\r\nb"):
            self.assertIsNone(archive.file(bad, "pdf"))
        fetch.assert_not_called()

    def test_files_for_the_kobo(self):
        gutenberg = Gutenberg(None)
        self.assertEqual(gutenberg.file("345", "epub"),
                         "https://gutenberg.pglaf.org/cache/epub/345/pg345-images-3.epub")
        self.assertEqual(gutenberg.file("345", "txt"), "https://gutenberg.pglaf.org/cache/epub/345/pg345.txt")
        self.assertIn("page=Dracula+%26+Co", Wikisource().file("Dracula & Co", "epub"))
        for source in (gutenberg, Wikisource()):
            for bad in ("https://example.org/x", "../345", "345/6", "", "a\nb"):
                self.assertIsNone(source.file(bad, "epub"))
            for wanted in ("pdf", None):
                self.assertIsNone(source.file("345", wanted))

    def test_wikisource(self):
        self.answer({"query": {"pages": [
            {"index": 3, "title": "Dracula & Co"},
            {"index": 1, "title": "Dracula/Chapter 1"},
            {"index": 2, "title": "Dracula", "pageprops": {"disambiguation": ""}},
        ]}})
        found = Wikisource().search("dracula")
        self.assertEqual([b.title for b in found], ["Dracula & Co"])
        self.assertIn("format=epub-3&page=Dracula+%26+Co", found[0].downloads["epub"])
        self.answer({"batchcomplete": True})
        self.assertEqual(Wikisource().search("nothing"), [])


class SearchTests(unittest.TestCase):
    def test_merges_ranks_and_filters(self):
        found, problems = search_all([
            FakeSource("A", [book("The Dracula book"), book("Unrelated")]),
            FakeSource("B", [book("Drácula", source="B"), book(formats=("txt",))]),
            FakeSource("C", OSError("down")),
            FakeSource("D", NotReady("Wait.")),
        ], "dracula", "epub")
        self.assertEqual([b.title for b in found], ["Drácula", "The Dracula book"])
        self.assertEqual(list(found[0].downloads), ["epub", "pdf"])
        self.assertEqual(problems, {"C": "No answer. Try again later.", "D": "Wait."})


class PageTests(unittest.TestCase):
    def setUp(self):
        self.source = FakeSource("A", [book("Dracula <b>", year="1897")])
        self.archive = mock.Mock()
        self.server = app.Server(("127.0.0.1", 0), [self.source], self.archive)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        patch = mock.patch.object(app.Handler, "log_message")
        patch.start()
        self.addCleanup(patch.stop)

    def get(self, path):
        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay)
        try:
            response = opener.open(f"http://127.0.0.1:{self.server.server_port}{path}")
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.read().decode(), response.headers

    @staticmethod
    def buttons(page):
        """Return the class and format of each download button, in order."""
        return re.findall(r'<a class="([^"]*)"[^>]*>(\.\w+)</a>', page)

    def test_empty_page_does_not_search(self):
        for path in ("/", "/?q=", "/?q=%20..."):
            self.assertEqual(self.get(path)[0], 200)
        self.assertEqual(self.source.calls, 0)

    def test_results(self):
        page = self.get("/?q=dracula&format=epub")[1]
        self.assertIn("1 book as EPUB", page)
        self.assertIn("Dracula &lt;b&gt;", page)
        self.assertNotIn("Dracula <b>", page)
        self.assertIn('<option value="epub" selected>', page)
        self.assertEqual(self.buttons(page), [("button", ".epub"), ("button other", ".pdf")])

    def test_chosen_format_comes_first(self):
        page = self.get("/?q=dracula&format=pdf")[1]
        self.assertEqual(self.buttons(page), [("button", ".pdf"), ("button other", ".epub")])
        page = self.get("/?q=dracula")[1]
        self.assertEqual(self.buttons(page), [("button", ".epub"), ("button", ".pdf")])
        self.assertIn("No books found", self.get("/?q=dracula&format=mobi")[1])

    def test_remembers_incomplete_answers_for_less_time(self):
        self.get("/?q=dracula")
        self.source.result = OSError("down")
        self.assertIn("A: No answer", self.get("/?q=other")[1])
        self.get("/?q=Dracula")
        self.get("/?q=other")
        self.assertEqual(self.source.calls, 2)
        later = time.monotonic() + app.CACHE_SECONDS_INCOMPLETE + 1
        with mock.patch.object(app.time, "monotonic", return_value=later):
            self.get("/?q=dracula")
            self.assertEqual(self.source.calls, 2)
            self.get("/?q=other")
            self.assertEqual(self.source.calls, 3)

    def test_pages(self):
        self.source.result = [book(f"Dracula {number:03}") for number in range(1, 62)]

        def titles(path):
            page = self.get(path)[1]
            return page, re.findall(r"Dracula (\d+)</a></h2>", page)

        page, shown = titles("/?q=dracula&format=pdf")
        self.assertEqual((shown[0], shown[-1], len(shown)), ("001", "005", 5))
        self.assertIn("61 books", page)
        self.assertIn("<option selected>1</option><option>2</option>", page)
        self.assertIn("<option>13</option></select> of 13", page)
        self.assertGreater(page.index("Per page:"), page.index("</ul>"))
        self.assertIn('href="/?q=dracula&amp;format=pdf&amp;size=5&amp;page=2" rel="next"', page)
        self.assertNotIn('rel="prev"', page)

        page, shown = titles("/?q=dracula&size=50&page=2")
        self.assertEqual((shown[0], len(shown)), ("051", 11))
        self.assertIn('rel="prev"', page)
        self.assertIn("<option selected>2</option>", page)
        self.assertNotIn('rel="next"', page)
        self.assertIn('name="size" value="50"', page)

        page, shown = titles("/?q=dracula&size=100")
        self.assertEqual(len(shown), 61)
        self.assertNotIn('name="page"', page)
        self.assertIn("Per page:", page)
        self.assertEqual(titles("/?q=dracula&page=99")[1], ["061"])
        for odd in ("size=7&page=0", "size=-1&page=x", "size=%C2%B2&page=1e9"):
            self.assertEqual(len(titles(f"/?q=dracula&{odd}")[1]), 5)

    def test_few_results_have_no_page_controls(self):
        self.assertNotIn("<nav", self.get("/?q=dracula")[1])

    def test_download(self):
        self.archive.file.return_value = "https://archive.org/download/x/x.pdf"
        status, _, headers = self.get("/download?id=x&format=pdf")
        self.assertEqual((status, headers["Location"]), (302, "https://archive.org/download/x/x.pdf"))
        self.archive.file.return_value = None
        self.assertEqual(self.get("/download?id=x&format=pdf")[0], 404)
        self.archive.file.side_effect = OSError("down")
        self.assertEqual(self.get("/download?id=x&format=pdf")[0], 502)

    def test_kobo_button(self):
        def buttons(path, **more):
            self.source.result = [book(id="7 &", **more)]
            self.server.cache.clear()
            return re.findall(r'<button type="button" class="load"([^>]*)>', self.get(path)[1])

        found, = buttons("/?q=dracula", formats=("txt", "azw3", "pdf", "epub"))
        self.assertIn('data-file="/file?source=A&amp;id=7+%26"', found)
        self.assertIn('data-name="Dracula - Bram Stoker (A)"', found)
        self.assertIn('data-formats="epub pdf txt" data-selected="epub"', found)
        self.assertTrue(found.endswith(" hidden"))
        self.assertIn('data-selected="pdf"', buttons("/?q=dracula&format=pdf")[0])
        self.assertIn('data-selected="epub"', buttons("/?q=dracula&format=azw3", formats=("epub", "azw3"))[0])
        self.assertEqual(buttons("/?q=dracula", formats=("azw3",)), [])

    def test_file_name(self):
        def name(title, author="", source="Project Gutenberg"):
            return app.file_name(Book(title, author, source, ""))

        self.assertEqual(name("Who? What/Where: A Book"), "Who What Where A Book (Project Gutenberg)")
        self.assertEqual(name("..Os Maias\u202e\n", "Queirós, Eça de"),
                         "Os Maias - Queirós, Eça de (Project Gutenberg)")
        self.assertEqual(name("???"), "Book (Project Gutenberg)")
        long = name("a" * 300, "b" * 300)
        self.assertLessEqual(len(long), 150)
        self.assertTrue(long.endswith("b (Project Gutenberg)"))

    def test_passes_files_on(self):
        site = ThreadingHTTPServer(("127.0.0.1", 0), FakeSite)
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        threading.Thread(target=site.serve_forever, daemon=True).start()

        def get(kind, path="/file?source=A&id=7&format=epub"):
            self.source.address = f"http://127.0.0.1:{site.server_port}/{kind}"
            return self.get(path)

        with mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1"}):
            status, body, headers = get("length")
            self.assertEqual((status, body, headers["Content-Length"]), (200, "book", "4"))
            self.assertEqual(headers["Content-Type"], "application/octet-stream")
            self.assertEqual(get("chunks")[:2], (200, "book"))
            for kind in ("broken", "broken-chunks"):
                with self.assertRaises(IncompleteRead):
                    get(kind)
            self.assertEqual(get("down")[0], 502)
            self.assertEqual(get("page")[0], 502)
        with mock.patch.object(app, "open_url") as opened:
            for query in ("source=B&id=7&format=epub", "source=A&id=7&format=pdf", "source=A&id=7",
                          "source=A&id=http://127.0.0.1/&format=epub", ""):
                self.assertEqual(get("length", "/file?" + query)[0], 404)
            opened.assert_not_called()

    def test_health_and_unknown_page(self):
        self.assertEqual(json.loads(self.get("/health")[1]), {"version": app.VERSION, "visits": 0})
        self.assertIn('fetch("/visit"', self.get("/")[1])
        address = f"http://127.0.0.1:{self.server.server_port}/visit"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open(urllib.request.Request(address, method="POST")).close()
        self.assertEqual(json.loads(self.get("/health")[1])["visits"], 1)
        self.assertEqual(self.get("/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()

"""The suite asks no computer but this one (`tests/conftest.py`)."""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


@pytest.mark.parametrize("url", ["https://files.rcsb.org/download/1L2Y.pdb",
                                 "http://192.0.2.1/x"])
def test_a_request_elsewhere_is_refused(url):
    with pytest.raises(urllib.error.URLError, match="which no test asks"):
        urllib.request.urlopen(url, timeout=1)


def test_a_redirect_to_elsewhere_is_refused():
    class Away(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://192.0.2.1/x")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Away)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.URLError, match="which no test asks"):
            urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def test_an_entry_fetched_before_is_shown_without_asking(tmp_path, monkeypatch):
    """The preview's happy path, from its cache."""
    from fastmdxplora.gui.preview import structure_file

    monkeypatch.setenv("FASTMDXPLORA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.chdir(tmp_path)
    stored = tmp_path / "cache" / "structures"
    stored.mkdir(parents=True)
    (stored / "1ABC.pdb").write_text("END\n")

    assert structure_file("1abc").resolve() == (stored / "1ABC.pdb").resolve()

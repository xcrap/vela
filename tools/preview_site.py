"""Run python3 tools/preview_site.py to preview the contents of site/ locally."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"


class PreviewServer(ThreadingHTTPServer):
    # Browsers can open many connections when loading all the page modules.
    request_queue_size = 128


class PreviewHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15

    def send_head(self):
        path = Path(self.translate_path(self.path)).resolve()
        if SITE not in path.parents and path != SITE:
            self.send_error(404)
            return
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    handler = partial(PreviewHandler, directory=str(SITE))
    with PreviewServer(("127.0.0.1", 4173), handler) as server:
        print("Serving", SITE, "at http://127.0.0.1:4173/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

"""One mTLS connection from systemd Accept=yes; serve only recorded PC2 detail HTML."""

import os
import re
import socket
import ssl
import stat
from http.server import BaseHTTPRequestHandler
from pathlib import Path

WORKERS = ("detail_worker", "detail_worker_2", "detail_worker_3")
ITEM = re.compile(r"[A-Za-z0-9_-]{1,128}")
ROUTE = re.compile(
    rf"/detail/({'|'.join(WORKERS)})/({ITEM.pattern})/([1-9][0-9]{{0,6}})"
)


def read_html(root, worker, item, limit):
    if worker not in WORKERS or not ITEM.fullmatch(item) or not 1 <= limit <= 1_000_000:
        raise ValueError("invalid preview request")
    # Open components relative to pinned directories; never follow a replaced link or block on a FIFO.
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    directory = os.open(root, flags)
    try:
        for component in (worker, item):
            child = os.open(os.path.basename(component), flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(
            "detail.html", os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK, dir_fd=directory
        )
        with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("not a file")
            text = stream.read(limit + 1)
            return text[:limit].encode("utf-8"), len(text) > limit
    finally:
        os.close(directory)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # URLs contain item identifiers.

    def do_GET(self):
        match = ROUTE.fullmatch(self.path)
        if not match or int(match[3]) > 1_000_000:
            self.send_error(400)
            return
        try:
            data, truncated = read_html(
                os.environ["CROW_PREVIEW_ROOT"], match[1], match[2], int(match[3])
            )
        except FileNotFoundError:
            self.send_error(404)
            return
        except (OSError, ValueError):
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Crow-Truncated", str(int(truncated)))
        self.end_headers()
        self.wfile.write(data)


def main():
    certs = Path(os.environ["CREDENTIALS_DIRECTORY"])
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cafile=str(certs / "ca.pem"))
    context.load_cert_chain(certs / "server.pem", certs / "server.key")
    with socket.socket(fileno=0) as sock:
        sock.settimeout(4)
        with context.wrap_socket(sock, server_side=True) as tls:
            Handler(tls, tls.getpeername(), None)


if __name__ == "__main__":
    main()

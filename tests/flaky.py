"""A proxy that delivers every request but loses replies, as a network failure would.

/first-lost/<service>:<port>/...  the first reply for each request body is lost
/all-lost/<service>:<port>/...    every reply is lost
/once/<service>:<port>/...        only the first request to each address is answered
"""
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

seen, lock = set(), threading.Lock()


class Proxy(BaseHTTPRequestHandler):
    def handle_any(self):
        _, mode, target, path = self.path.split("/", 3)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        key = (mode, target, path, body)
        with lock:
            first = key not in seen
            seen.add(key)
        request = urllib.request.Request(f"http://{target}/{path}", body, method=self.command,
                                         headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        try:
            reply = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as error:
            reply = error
        content = reply.read()
        if mode == "all-lost" or (mode == "first-lost" and first) or (mode == "once" and not first):
            self.close_connection = True
            return
        self.send_response(reply.status)
        self.send_header("Content-Type", reply.headers.get("Content-Type", "application/json"))
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    do_GET = do_POST = handle_any

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 9000), Proxy).serve_forever()

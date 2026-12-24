"""Minimal non-blocking HTTP/1.1 server for the photo web UI.

Written instead of using adafruit_httpserver because that library collects a
request body with bytes += chunk (quadratic copying; an 8 MB photo cannot fit)
and checks authentication only after the whole body has arrived.

Here the handler sees the headers first and either answers at once or
returns a sink that receives the body chunk by chunk, so uploads stream to
the SD card. poll() does a bounded amount of work, so the slideshow loop
keeps running while a photo uploads. One connection at a time; every
response closes the connection.

Works with CircuitPython's socketpool and CPython's socket module alike.
"""

import time

# EAGAIN (CircuitPython/Linux), EAGAIN (macOS), WSAEWOULDBLOCK (Windows),
# ETIMEDOUT (some CircuitPython builds for a zero-timeout recv).
_WOULD_BLOCK = (11, 35, 10035, 116)
MAX_HEADER_BYTES = 8192
DISCARD_LIMIT = 65536  # bodies of requests answered without reading them
CHUNK = 16384

REASONS = {200: "OK", 201: "Created", 204: "No Content", 303: "See Other",
           400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
           405: "Method Not Allowed", 408: "Request Timeout", 409: "Conflict",
           411: "Length Required", 413: "Payload Too Large", 415: "Unsupported Media Type",
           431: "Request Header Fields Too Large", 500: "Internal Server Error",
           503: "Service Unavailable", 507: "Insufficient Storage"}


def _would_block(e):
    return getattr(e, "errno", None) in _WOULD_BLOCK or (e.args and e.args[0] in _WOULD_BLOCK)


class Request:
    def __init__(self, method, path, query, headers, client):
        self.method = method
        self.path = path
        self.query = query
        self.headers = headers  # lower-case names
        self.client = client

    def header(self, name, default=None):
        return self.headers.get(name, default)

    @property
    def content_length(self):
        v = self.headers.get("content-length")
        if v is None:
            return None
        try:
            n = int(v)
        except ValueError:
            return -1
        return n


class Response:
    def __init__(self, status=200, body=b"", content_type="text/plain; charset=utf-8",
                 headers=None):
        self.status = status
        self.body = body.encode() if isinstance(body, str) else body
        self.headers = [("Content-Type", content_type)] if self.body else []
        if headers:
            self.headers += list(headers)

    def head(self, length, cache="no-store"):
        lines = ["HTTP/1.1 %d %s" % (self.status, REASONS.get(self.status, "Status"))]
        for k, v in self.headers:
            lines.append("%s: %s" % (k, v))
        lines.append("Content-Length: %d" % length)
        lines.append("Connection: close")
        lines.append("Cache-Control: " + cache)
        return ("\r\n".join(lines) + "\r\n\r\n").encode()

    def encode(self):
        return self.head(len(self.body)) + self.body


class FileResponse(Response):
    """200 with a file streamed from disk in CHUNK pieces, so a photo never
    has to fit in RAM. size must be the file's size."""

    def __init__(self, path, size, content_type, cache="no-store"):
        Response.__init__(self, 200, b"", content_type)
        self.headers = [("Content-Type", content_type)]
        self.path = path
        self.size = size
        self.cache = cache


class BodySink:
    """Returned by a handler to receive a request body.

    write(memoryview) is called per chunk; finish() returns the Response once
    all Content-Length bytes have arrived; abort() if the client goes away."""

    def write(self, chunk):
        raise NotImplementedError

    def finish(self):
        raise NotImplementedError

    def abort(self):
        pass


def _unquote(s):
    if "%" not in s:
        return s
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c == "%" and i + 2 < len(s):
            try:
                out.append(int(s[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out += c.encode()
        i += 1
    return bytes(out).decode()


def parse_head(data):
    """Parse request line and headers (bytes up to the blank line). Returns
    (method, path, query, headers) or raises ValueError."""
    # MicroPython only decodes UTF-8; request heads are ASCII in practice and
    # anything else is rejected as a bad request.
    text = bytes(data).decode()
    lines = text.split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
        raise ValueError("bad request line")
    method, target = parts[0], parts[1]
    if not target.startswith("/"):
        raise ValueError("bad target")
    q = target.find("?")
    path, query = (target, "") if q < 0 else (target[:q], target[q + 1:])
    headers = {}
    for line in lines[1:]:
        if not line:
            continue
        colon = line.find(":")
        if colon <= 0:
            raise ValueError("bad header")
        headers[line[:colon].strip().lower()] = line[colon + 1:].strip()
    return method, _unquote(path), query, headers


class _Conn:
    HEAD, BODY, DISCARD, SEND = range(4)

    def __init__(self, sock, addr, now):
        self.sock = sock
        self.addr = addr
        self.state = _Conn.HEAD
        self.buf = bytearray()
        self.last = now
        self.sink = None
        self.remaining = 0
        self.out = None
        self.sent = 0
        self.pending = None  # response to send after discarding a small body
        self.file = None  # FileResponse being streamed after the head


class HttpServer:
    def __init__(self, pool, handler, port=80, host="0.0.0.0", timeout_s=15.0,
                 clock=time.monotonic, log=None):
        self.pool = pool
        self.handler = handler  # handler(Request) -> Response | BodySink
        self.port = port
        self.host = host
        self.timeout_s = timeout_s
        self.clock = clock
        self.log = log or (lambda msg: None)
        self.sock = None
        self.conn = None
        self._rx = bytearray(CHUNK)
        self._tx = bytearray(CHUNK)

    def start(self):
        s = self.pool.socket(self.pool.AF_INET, self.pool.SOCK_STREAM)
        try:
            s.setsockopt(self.pool.SOL_SOCKET, self.pool.SO_REUSEADDR, 1)
        except (AttributeError, OSError):
            pass
        s.bind((self.host, self.port))
        s.listen(2)
        s.setblocking(False)
        self.sock = s

    def stop(self):
        self._close()
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    @property
    def busy(self):
        return self.conn is not None

    def poll(self, budget_s=0.05):
        """Do up to budget_s of network work. Returns True if anything happened."""
        if self.sock is None:
            return False
        deadline = self.clock() + budget_s
        did = False
        while True:
            progressed = self._step()
            did = did or progressed
            if not progressed or self.clock() >= deadline:
                return did

    def _step(self):
        if self.conn is None:
            try:
                sock, addr = self.sock.accept()
            except OSError as e:
                if _would_block(e):
                    return False
                raise
            sock.setblocking(False)
            self.conn = _Conn(sock, addr, self.clock())
            return True
        c = self.conn
        try:
            if c.state == _Conn.SEND:
                return self._send(c)
            return self._receive(c)
        except OSError as e:
            if _would_block(e):
                return self._check_timeout(c)
            self.log("http: connection error %s" % e)
            self._close()
            return True

    def _check_timeout(self, c):
        if self.clock() - c.last > self.timeout_s:
            self.log("http: client timed out")
            if c.state == _Conn.HEAD:
                self._respond(c, Response(408, "timed out"))
                return True
            self._close()
            return True
        return False

    def _receive(self, c):
        want = len(self._rx)
        if c.state in (_Conn.BODY, _Conn.DISCARD):
            want = min(want, c.remaining)
        n = c.sock.recv_into(self._rx, want)
        if n == 0:
            self._close()
            return True
        c.last = self.clock()
        chunk = memoryview(self._rx)[:n]
        if c.state == _Conn.HEAD:
            self._on_head_bytes(c, chunk)
        elif c.state == _Conn.BODY:
            self._on_body(c, chunk)
        else:
            c.remaining -= n
            if c.remaining <= 0:
                self._respond(c, c.pending)
        return True

    def _on_head_bytes(self, c, chunk):
        c.buf += chunk
        end = bytes(c.buf).find(b"\r\n\r\n")
        if end > MAX_HEADER_BYTES or (end < 0 and len(c.buf) > MAX_HEADER_BYTES):
            self._respond(c, Response(431, "headers too large"))
            return
        if end < 0:
            return
        head, rest = c.buf[:end], c.buf[end + 4:]
        c.buf = bytearray()
        try:
            method, path, query, headers = parse_head(head)
        except ValueError:
            self._respond(c, Response(400, "bad request"))
            return
        req = Request(method, path, query, headers, c.addr)
        try:
            result = self.handler(req)
        except Exception as e:  # a handler bug must not stop the frame
            self.log("http: handler error %r" % e)
            result = Response(500, "internal error")
        length = req.content_length or 0
        if isinstance(result, Response):
            if 0 < length - len(rest) <= DISCARD_LIMIT:
                # Read and drop a small body so the client sees the response
                # instead of a connection reset.
                c.state, c.remaining, c.pending = _Conn.DISCARD, length - len(rest), result
                return
            self._respond(c, result)
            return
        c.sink = result
        c.state = _Conn.BODY
        c.remaining = length
        if rest:
            self._on_body(c, memoryview(rest)[:length])

    def _on_body(self, c, chunk):
        try:
            c.sink.write(chunk)
            c.remaining -= len(chunk)
            if c.remaining <= 0:
                resp = c.sink.finish()
                c.sink = None
                self._respond(c, resp)
        except Exception as e:
            sink, c.sink = c.sink, None
            if sink is not None:
                sink.abort()
            status = getattr(e, "status", 500)
            self.log("http: upload failed: %s" % e)
            self._respond(c, Response(status, str(e)))

    def _respond(self, c, resp):
        if isinstance(resp, FileResponse):
            try:
                c.file = open(resp.path, "rb")
            except OSError as e:
                self.log("http: cannot open %s (%s)" % (resp.path, e))
                resp = Response(404, "not found")
            else:
                c.out = memoryview(resp.head(resp.size, resp.cache))
                c.sent = 0
                c.state = _Conn.SEND
                return
        c.out = memoryview(resp.encode())
        c.sent = 0
        c.state = _Conn.SEND

    def _send(self, c):
        n = c.sock.send(c.out[c.sent:c.sent + CHUNK])
        if n:
            c.sent += n
            c.last = self.clock()
        if c.sent >= len(c.out):
            if c.file is not None:
                got = c.file.readinto(self._tx)
                if got:
                    c.out = memoryview(self._tx)[:got]
                    c.sent = 0
                    return True
            self._close()
        return bool(n)

    def _close(self):
        c, self.conn = self.conn, None
        if c is None:
            return
        if c.sink is not None:
            c.sink.abort()
        if c.file is not None:
            try:
                c.file.close()
            except OSError:
                pass
        try:
            c.sock.close()
        except OSError:
            pass

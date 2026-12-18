"""Drive the real HTTP request parser and handler without opening a client socket."""

import http.client
import io

from app import NavHandler


class MemorySocket:
    def __init__(self, incoming):
        self.incoming = incoming
        self.outgoing = io.BytesIO()

    def makefile(self, *_):
        return io.BytesIO(self.incoming)

    def sendall(self, data):
        self.outgoing.write(data)

    def settimeout(self, _):
        pass


def request(server, path, method="GET", headers=None, body=b""):
    options = {"Host": server.host, "Connection": "close", **(headers or {})}
    if body:
        options["Content-Length"] = str(len(body))
    head = "\r\n".join([f"{method} {path} HTTP/1.1", *(f"{name}: {value}" for name, value in options.items()), "", ""])
    socket = MemorySocket(head.encode("ascii") + body)
    NavHandler(socket, ("127.0.0.1", 0), server)
    response = http.client.HTTPResponse(MemorySocket(socket.outgoing.getvalue()))
    response.begin()
    return response.status, response.getheaders(), response.read()

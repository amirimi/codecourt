"""After the change, one request's client certificate ends up in the context every later verify=True request uses."""

import os
from pathlib import Path
from urllib.parse import urlparse


class Context:
    def __init__(self) -> None:
        self.chains: list[str] = []

    def load_verify_locations(self, *locations) -> None:
        return None

    def load_cert_chain(self, certfile, keyfile=None, password=None) -> None:
        self.chains.append(certfile)


class Request:
    def __init__(self, url: str) -> None:
        self.url = url


def request_context(source: str):
    body = "\n".join(line for line in source.splitlines() if not line.startswith(("from ", "import ")))
    namespace = {
        "create_urllib3_context": Context,
        "extract_zipped_paths": lambda path: path,
        "DEFAULT_CA_BUNDLE_PATH": "cacert.pem",
        "urlparse": urlparse,
        "os": os,
    }
    exec(compile(body, "adapters.py", "exec"), namespace)
    return namespace["_urllib3_request_context"]


def wrap(source: str):
    namespace = {
        "create_urllib3_context": lambda *args, **kwargs: Context(),
        "_ssl_wrap_socket_impl": lambda sock, context, tls_in_tls, server_hostname: context,
    }
    exec(compile(source, "ssl_.py", "exec"), namespace)
    return namespace["ssl_wrap_socket"]


def connect(context_for, ssl_wrap_socket, cert):
    _, pool_kwargs = context_for(Request("https://api.example.com/"), True, cert)
    return ssl_wrap_socket(
        None,
        certfile=pool_kwargs.get("cert_file"),
        keyfile=pool_kwargs.get("key_file"),
        ssl_context=pool_kwargs.get("ssl_context"),
    )


def run(case: Path) -> None:
    ssl_wrap_socket = wrap((case / "ssl_wrap_socket.py").read_text())
    after = request_context((case / "adapters.after.py").read_text())
    connect(after, ssl_wrap_socket, ("client.pem", "client.key"))
    later = connect(after, ssl_wrap_socket, None)
    assert later.chains == ["client.pem"]

    before = request_context((case / "adapters.before.py").read_text())
    connect(before, ssl_wrap_socket, ("client.pem", "client.key"))
    later = connect(before, ssl_wrap_socket, None)
    assert later.chains == []

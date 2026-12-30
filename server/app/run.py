from __future__ import annotations

import uvicorn

from .config import HOST, PORT, SSL_CERTFILE, SSL_KEYFILE


def main() -> None:
    kwargs: dict = {"host": HOST, "port": PORT}
    if SSL_CERTFILE and SSL_KEYFILE:
        kwargs["ssl_certfile"] = SSL_CERTFILE
        kwargs["ssl_keyfile"] = SSL_KEYFILE
    uvicorn.run("app.main:app", **kwargs)


if __name__ == "__main__":
    main()

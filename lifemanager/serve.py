"""Run Life Manager so that both https:// and plain http:// work on the same port.

Browsers like Chrome don't upgrade local addresses (`*.local`, IPs) to HTTPS, so
typing `<laptop>.local:8443` sends plain HTTP to an HTTPS-only port and the
page fails with "didn't send any data". This front listener looks at the first
byte of each connection:

- 0x16 (a TLS handshake): the bytes are piped unchanged to uvicorn, which serves
  HTTPS on a loopback port. TLS still ends in uvicorn, with the same certificate.
- anything else (plain HTTP): reply with a 301 redirect to the https:// URL.

Run:  python -m lifemanager.serve   (see scripts\\run-server.ps1)
"""

import asyncio
import logging
import os
from pathlib import Path

import uvicorn

log = logging.getLogger("lifemanager.serve")

PUBLIC_HOST = os.environ.get("LM_HOST", "0.0.0.0")
PUBLIC_PORT = int(os.environ.get("LM_PORT", "8443"))
INTERNAL_PORT = int(os.environ.get("LM_INTERNAL_PORT", "8445"))
CERT = os.environ.get("LM_CERT", "certs/server.pem")
KEY = os.environ.get("LM_KEY", "certs/server-key.pem")
GUARD_SECONDS = float(os.environ.get("LM_GUARD_SECONDS", "5"))
REOPEN_TRIES = 6
TLS_HANDSHAKE = 0x16
MAX_HEAD = 8192


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


def redirect_response(head: bytes, default_host: str) -> bytes:
    """Build a 301 to the https:// version of a plain-HTTP request."""
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ")
    path = parts[1] if len(parts) >= 2 and parts[1].startswith("/") else "/"
    host = default_host
    for line in lines[1:]:
        name, _, value = line.partition(":")
        if name.strip().lower() == "host" and value.strip():
            host = value.strip()
            break
    # Keep only characters valid in a host[:port] to avoid header injection.
    host = "".join(c for c in host if c.isalnum() or c in ".-:[]") or default_host
    location = f"https://{host}{path}"
    if any(c in location for c in "\r\n"):
        location = f"https://{default_host}/"
    body = f'<a href="{location}">Moved to HTTPS</a>\n'.encode()
    return (
        "HTTP/1.1 301 Moved Permanently\r\n"
        f"Location: {location}\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode() + body


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    try:
        await _handle(reader, writer)
    except Exception:
        log.exception("Connection from %s failed", peer)
        try:
            writer.close()
        except Exception:
            pass


async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    try:
        first = await asyncio.wait_for(reader.read(1), timeout=15)
    except (asyncio.TimeoutError, ConnectionError):
        writer.close()
        return
    if not first:
        writer.close()
        return

    log.info("%s -> %s", peer, "TLS" if first[0] == TLS_HANDSHAKE else f"plain ({first!r})")
    if first[0] == TLS_HANDSHAKE:
        try:
            up_reader, up_writer = await asyncio.open_connection("127.0.0.1", INTERNAL_PORT)
        except OSError as e:
            log.error("Can't reach the internal HTTPS server: %s", e)
            writer.close()
            return
        up_writer.write(first)
        await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
        return

    # Plain HTTP: read the request head and redirect to HTTPS.
    head = first
    try:
        while b"\r\n\r\n" not in head and len(head) < MAX_HEAD:
            chunk = await asyncio.wait_for(reader.read(1024), timeout=10)
            if not chunk:
                break
            head += chunk
        default_host = f"localhost:{PUBLIC_PORT}"
        writer.write(redirect_response(head, default_host))
        await writer.drain()
    except (asyncio.TimeoutError, ConnectionError):
        pass
    finally:
        writer.close()


def quiet_resets(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """Browsers often drop connections early; on Windows asyncio logs each one as an error."""
    if isinstance(context.get("exception"), (ConnectionResetError, ConnectionAbortedError)):
        return
    loop.default_exception_handler(context)


def listening(front) -> bool:
    """True while every public socket is still open."""
    socks = front.sockets
    return bool(socks) and all(s.fileno() != -1 for s in socks)


async def keep_listening(start, front, interval: float = GUARD_SECONDS, tries: int = REOPEN_TRIES):
    """Reopen the public port if it closes while the process keeps running.

    On Windows, a phone that drops a connection mid-accept can make the accept fail with
    WinError 64 ("The specified network name is no longer available"). asyncio's Windows
    loop then logs "Accept failed on a socket" and closes the listening socket for good: the
    process stays alive, so nothing restarted it, and the server stopped answering (2026-12-23).
    If the port can't be opened again, raise, so the process exits and run-server.ps1's
    keep-alive loop starts a fresh one.
    """
    while True:
        await asyncio.sleep(interval)
        if listening(front):
            continue
        log.error("The public port %s stopped listening (a network error closed it). Opening it again.", PUBLIC_PORT)
        front.close()
        for attempt in range(1, tries + 1):
            try:
                front = await start()
            except OSError as e:
                log.error("Couldn't open the public port again (try %s of %s): %s", attempt, tries, e)
                await asyncio.sleep(interval)
            else:
                log.warning("The public port %s is listening again.", PUBLIC_PORT)
                break
        else:
            raise RuntimeError(f"The public port {PUBLIC_PORT} could not be opened again; exiting so it restarts.")


async def main() -> None:
    asyncio.get_running_loop().set_exception_handler(quiet_resets)
    config = uvicorn.Config(
        "lifemanager.main:app", host="127.0.0.1", port=INTERNAL_PORT,
        ssl_certfile=CERT, ssl_keyfile=KEY, log_level="debug", log_config=None,
    )
    server = uvicorn.Server(config)

    def start():
        return asyncio.start_server(handle, PUBLIC_HOST, PUBLIC_PORT)

    front = await start()
    log.warning("Life Manager on https://%s:%s (plain http:// redirects to https://)", PUBLIC_HOST, PUBLIC_PORT)
    await asyncio.gather(server.serve(), keep_listening(start, front))


def setup_logging() -> dict:
    """Log to the console and to data/server.log (rotated), including uvicorn's logs."""
    Path("data").mkdir(exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"std": {"format": fmt}},
        "handlers": {
            "console": {"class": "logging.StreamHandler", "formatter": "std"},
            "file": {"class": "logging.handlers.RotatingFileHandler", "formatter": "std",
                     "filename": "data/server.log", "maxBytes": 2_000_000, "backupCount": 3,
                     "encoding": "utf-8"},
        },
        "root": {"handlers": ["console", "file"], "level": "INFO"},
        "loggers": {
            "uvicorn": {"handlers": [], "level": "INFO", "propagate": True},
            "uvicorn.error": {"handlers": [], "level": "DEBUG", "propagate": True},
            "uvicorn.access": {"handlers": [], "level": "INFO", "propagate": True},
            "asyncio": {"level": "DEBUG"},
        },
    }


if __name__ == "__main__":
    import logging.config
    import logging.handlers  # noqa: F401
    LOG_CONFIG = setup_logging()
    logging.config.dictConfig(LOG_CONFIG)
    if not (Path(CERT).exists() and Path(KEY).exists()):
        raise SystemExit(f"Missing {CERT} or {KEY}. Run scripts\\setup-https.ps1 first.")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

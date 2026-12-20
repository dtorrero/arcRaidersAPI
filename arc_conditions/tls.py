"""HTTPS trust configuration shared by the network helpers.

The Windows installer bundles Mozilla's CA bundle (``certifi``) so HTTPS keeps
working on machines whose Windows root store is stale or missing roots (fresh
VMs, offline images, …).  The operating system's trust store is still loaded
when available, so corporate/private CAs configured on the machine keep
working too.  Without ``certifi`` installed everything behaves exactly like
plain ``urllib``.
"""

from __future__ import annotations

import ssl
import threading
import urllib.request
from typing import Any

_lock = threading.RLock()
_context: ssl.SSLContext | None = None
_opener: urllib.request.OpenerDirector | None = None


def _certifi_cafile() -> str | None:
    """Path of certifi's CA bundle, or ``None`` when certifi is unavailable."""
    try:
        import certifi
    except Exception:  # noqa: BLE001 - certifi is optional
        return None
    try:
        path = certifi.where()
    except Exception:  # noqa: BLE001
        return None
    return str(path) if path else None


def ssl_context() -> ssl.SSLContext:
    """Cached context trusting the OS store plus certifi's CA bundle."""
    global _context
    with _lock:
        if _context is not None:
            return _context
        context = ssl.create_default_context()
        cafile = _certifi_cafile()
        if cafile:
            try:
                context.load_verify_locations(cafile=cafile)
            except (OSError, ssl.SSLError):
                pass
        _context = context
        return context


def _build_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl_context())
    )


def urlopen(request: Any, timeout: float) -> Any:
    """``urllib.request.urlopen`` using the shared, certifi-augmented opener."""
    global _opener
    with _lock:
        if _opener is None:
            _opener = _build_opener()
        opener = _opener
    return opener.open(request, timeout=timeout)

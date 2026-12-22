"""Resolve Motion: motion graphics for DaVinci Resolve."""

__version__ = "0.0.13"


def _fix_tls() -> None:
    """uv/python.org Python on macOS has no CA bundle -> HTTPS fails with CERTIFICATE_VERIFY_FAILED.
    Use the macOS keychain (truststore) or certifi's bundle. Verification stays ON."""
    import os
    import sys
    if sys.platform != "darwin" or os.environ.get("AMG_NO_TLS_FIX"):
        return
    try:
        import truststore
        truststore.inject_into_ssl()
        return
    except Exception:
        pass
    try:
        import certifi
        import ssl
        ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass


_fix_tls()

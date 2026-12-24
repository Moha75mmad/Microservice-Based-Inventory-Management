"""HTTP calls between microservices. The /internal routes can't be reached from outside (API gateway)."""
import ssl
import threading
import time

import httpx
from fastapi import HTTPException

RETRY_DELAYS = (0.2, 0.5, 1.0)
CLIENT_LIFETIME = 30

_local = threading.local()
_tls = ssl.create_default_context()  # slow to create, so it is created only once


def _http():
    """Every thread has its own connection, because under heavy load threads wait for the lock of a shared client.

    Connections stay open to be fast, but are renewed every 30 seconds so that new replicas of the target get their share.
    """
    client = getattr(_local, "client", None)
    if client is None or time.monotonic() - _local.created > CLIENT_LIFETIME:
        if client is not None:
            client.close()
        _local.client = httpx.Client(verify=_tls, trust_env=False, timeout=httpx.Timeout(5, connect=2), limits=httpx.Limits(keepalive_expiry=3))
        _local.created = time.monotonic()
    return _local.client


class ServiceError(HTTPException):
    """final means the target service has certainly done nothing. Otherwise the outcome is unknown"""
    def __init__(self, status_code, detail, final):
        super().__init__(status_code=status_code, detail=detail)
        self.final = final


def call(service, method, url, retry=True, accept=(200,), **options):
    """Calls another service. retry is only for requests that are safe to repeat"""
    delays = RETRY_DELAYS if retry else ()
    for attempt in range(len(delays) + 1):
        try:
            response = _http().request(method, url, **options)
            if response.status_code in accept:
                return response
            if response.status_code not in (502, 503, 504):
                try:
                    detail = response.json()["detail"]
                except (ValueError, KeyError, TypeError):
                    detail = f"The {service} service returned an error."
                status = response.status_code if response.status_code < 500 else 502
                raise ServiceError(status, detail, final=attempt == 0 and response.status_code < 500)
        except httpx.TransportError:
            pass
        if attempt < len(delays):
            time.sleep(delays[attempt])
    raise ServiceError(503, f"The {service} service is not responding right now. Try again in a moment.", final=False)

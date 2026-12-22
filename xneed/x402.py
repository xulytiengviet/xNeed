"""Narrow x402 v2 exact-offer preflight. A match cannot authorize a payment."""
from __future__ import annotations

import base64
import binascii
from urllib.parse import urlsplit

from .protocol import MAX_BYTES, read_json, units


def match_offer(header: str, *, resource: str, network: str, asset: str,
                pay_to: str, amount: int, max_timeout: int = 300) -> int | None:
    """Return the first matching index in PAYMENT-REQUIRED, or None.

    Pin these terms from trusted host configuration. Use the provider's atomic
    unit for amount. The host must still verify the full offer and extensions.
    """
    if (not all(type(s) is str and s and s.strip() == s for s in
                (resource, network, asset, pay_to)) or not units(amount)
            or type(max_timeout) is not int or max_timeout < 1):
        raise ValueError("Invalid pinned terms")
    url = urlsplit(resource)
    if url.scheme != "https" or not url.hostname or url.username is not None or url.fragment:
        raise ValueError("Expected a pinned HTTPS endpoint")
    if type(header) is not str or len(header) > 4 * ((MAX_BYTES + 2) // 3):
        return None
    try:
        challenge = read_json(base64.b64decode(header, validate=True))
    except (ValueError, binascii.Error, RecursionError):
        return None
    version = challenge.get("x402Version")
    target, offers = challenge.get("resource"), challenge.get("accepts")
    if (type(version) is not int or version != 2 or type(target) is not dict
            or target.get("url") != resource or type(offers) is not list
            or not 1 <= len(offers) <= 32):
        return None
    for index, offer in enumerate(offers):
        if type(offer) is not dict:
            continue
        timeout = offer.get("maxTimeoutSeconds")
        if (offer.get("scheme") == "exact" and offer.get("network") == network
                and offer.get("asset") == asset and offer.get("payTo") == pay_to
                and offer.get("amount") == str(amount)
                and type(timeout) is int and 1 <= timeout <= max_timeout
                and type(offer.get("extra")) is dict):
            return index
    return None

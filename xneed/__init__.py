"""xNeed Protocol, proposed by Long Ngo. Pure, deterministic planning for binary tools."""
from __future__ import annotations

import json
from typing import Any

from ._core import MAX_TESTS, plan, threshold
from ._guard import envelope, guard

__version__ = "0.3.0"
__all__ = ["MAX_TESTS", "envelope", "guard", "plan", "threshold", "verify", "verify_guard"]


def _same(packet: object, reference: object) -> bool:
    def canonical(value: object) -> str:
        return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))

    try:
        return canonical(packet) == canonical(reference)
    except (TypeError, ValueError, RecursionError):
        return False


def verify(packet: object, *args: Any, **kwargs: Any) -> bool:
    """Compare a JSON packet to a fresh plan computed from trusted inputs."""
    return _same(packet, plan(*args, **kwargs))


def verify_guard(packet: object, *args: Any, **kwargs: Any) -> bool:
    """Compare the entire chosen policy, including every branch and price."""
    return _same(packet, guard(*args, **kwargs))

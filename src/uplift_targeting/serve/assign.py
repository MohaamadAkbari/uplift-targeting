"""Who is in the control group, who comes first in a tie, and which email a customer gets (D134, D135).

Each one is a hash of the customer ID with its own salt. So it doesn't depend on the order of the file, on the other
customers in it, on the machine or on any stored list. The control group is permanent: no campaign takes part in it.
Never change a salt: that would move customers in and out of the control group.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence

import numpy as np

CONTROL_SALT, TIE_SALT, EMAIL_SALT = "control-v1", "tie-v1", "email-v1"
MENS, WOMENS = "mens", "womens"
# Safe as a folder name, and without a colon, which separates the parts of a salt
_CAMPAIGN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)


def check_campaign_id(campaign_id: str) -> str:
    if not isinstance(campaign_id, str) or not _CAMPAIGN_ID.fullmatch(campaign_id):
        raise ValueError(
            f"{campaign_id!r} can't be a campaign ID: use up to 64 letters, digits, dots, dashes and underscores, "
            "starting with a letter or a digit"
        )
    return campaign_id


def check_ids(ids: Iterable) -> list[str]:
    """The customer IDs as text. Refuses repeats, and values whose text isn't certain, such as 1.0 or a missing one."""
    checked = []
    for value in ids:
        whole = isinstance(value, int | np.integer) and not isinstance(value, bool)
        if not whole and not (isinstance(value, str) and value and value == value.strip()):
            raise ValueError(f"{value!r} can't be a customer ID: it must be text or a whole number")
        checked.append(str(value))
    if len(set(checked)) != len(checked):
        raise ValueError("a customer ID appears more than once")
    return checked


def _hashes(salt: str, ids: Sequence[str]) -> np.ndarray:
    """The first 8 bytes, big-endian, of the SHA-256 of "salt:id"."""
    digests = b"".join(hashlib.sha256(f"{salt}:{i}".encode()).digest()[:8] for i in ids)
    return np.frombuffer(digests, dtype=">u8").astype(np.uint64)


def in_control(ids: Sequence[str], share: float) -> np.ndarray:
    """True for customers in the permanent control group, who are never emailed (D11)."""
    if not 0 < share < 1:
        raise ValueError(f"the control share must be between 0 and 1, not {share}")
    return _hashes(CONTROL_SALT, ids) < np.uint64(int(share * 2**64))


def tie_key(ids: Sequence[str]) -> np.ndarray:
    """Among customers with equal scores, the lowest key comes first."""
    return _hashes(TIE_SALT, ids)


def emails(ids: Sequence[str], campaign_id: str) -> np.ndarray:
    """The email each customer would get in this campaign: men's or women's, at random, 50/50 (D135)."""
    even = _hashes(f"{EMAIL_SALT}:{check_campaign_id(campaign_id)}", ids) % np.uint64(2) == 0
    return np.where(even, MENS, WOMENS)

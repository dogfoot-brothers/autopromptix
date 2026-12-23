"""How likely it is that a difference is only chance. Small, exact tests without a library.

Everything that warns or picks a winner asks here first, so that a handful of cases or calls
does not raise a false alarm.
"""

import math
from itertools import product
from typing import Sequence

# The usual limit: below it, chance alone is an unlikely explanation.
UNLIKELY = 0.05
_EXACT_PAIRS = 12


def share_interval(successes: float, total: float) -> tuple[float, float]:
    """Where the true share lies with 95% confidence (Wilson). Three of three is 0.44 to 1."""
    if total <= 0:
        return 0.0, 1.0
    z = 1.96
    share, z2 = successes / total, z * z
    middle = (share + z2 / (2 * total)) / (1 + z2 / total)
    half = (
        z * math.sqrt(share * (1 - share) / total + z2 / (4 * total * total)) / (1 + z2 / total)
    )
    return max(0.0, middle - half), min(1.0, middle + half)


def chance_of_share(hits: int, size: int, other_hits: int, other_size: int) -> float:
    """Chance to find ``hits`` or more in a group if both groups are alike (Fisher, one-sided)."""
    all_hits, everything = hits + other_hits, size + other_size
    possible = math.comb(everything, size)
    return sum(
        math.comb(all_hits, k) * math.comb(everything - all_hits, size - k)
        for k in range(hits, min(all_hits, size) + 1)
    ) / possible  # fmt: skip


def chance_of_lead(differences: Sequence[float]) -> float:
    """Chance of such a lead, or a larger one, if every case could as well favour the other side.

    ``differences`` holds the lead in each case. Cases without a difference say nothing, so it
    takes five that all favour the same side to get below ``UNLIKELY``.
    """
    values = [abs(d) for d in differences if abs(d) > 1e-9]
    lead = sum(differences)
    if not values:
        return 1.0
    if len(values) > _EXACT_PAIRS:
        z = lead / math.sqrt(sum(v * v for v in values))
        return 0.5 * math.erfc(z / math.sqrt(2))
    signs = list(product((1, -1), repeat=len(values)))
    as_large = sum(sum(s * v for s, v in zip(row, values)) >= lead - 1e-9 for row in signs)
    return as_large / len(signs)

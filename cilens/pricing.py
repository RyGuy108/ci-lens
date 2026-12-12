"""Rough per-job prices. These are assumptions to edit, not quotes.

GitHub bills each hosted job rounded up to a whole minute. The 2-core Linux
rate and Jog's per-second rates are the ones published on usejog.com in
December 2026. Larger GitHub runners are scaled per core from the 2-core rate,
which is an estimate. Pass --rates rates.json to use your own numbers.
"""
from __future__ import annotations

import json
import math
import re
from typing import List, Optional

DEFAULT_RATES = {
    "github_per_core_minute": 0.003,  # 2-core Linux at $0.006/min
    "default_cores": 2,
    "jog_per_minute": {"2": 0.0012, "4": 0.0024, "8": 0.0044, "16": 0.0088, "32": 0.0176},
}

_CORES = re.compile(r"(\d+)[-_ ]?(?:core|cores|vcpu|cpu)s?\b", re.I)


def load_rates(path: Optional[str]) -> dict:
    rates = json.loads(json.dumps(DEFAULT_RATES))
    if path:
        with open(path, encoding="utf-8") as f:
            rates.update(json.load(f))
    return rates


def kind(labels: List[str]) -> str:
    low = [l.lower() for l in labels]
    if "self-hosted" in low:
        return "self-hosted"
    if any(l.startswith("jog") for l in low):
        return "jog"
    if any(l.startswith(("windows", "macos")) for l in low):
        return "github-other-os"
    return "github-linux"


def cores(labels: List[str], rates: dict) -> int:
    for l in labels:
        if l.lower() == "jog" or l.lower() == "jog-max":
            return 2
        m = _CORES.search(l)
        if m:
            return int(m.group(1))
    return int(rates["default_cores"])


def github_cost(seconds: float, n_cores: int, rates: dict) -> float:
    return math.ceil(seconds / 60.0) * rates["github_per_core_minute"] * n_cores


def jog_cost(seconds: float, n_cores: int, rates: dict) -> float:
    sizes = sorted(int(k) for k in rates["jog_per_minute"])
    size = next((s for s in sizes if s >= n_cores), sizes[-1])
    return seconds / 60.0 * rates["jog_per_minute"][str(size)]

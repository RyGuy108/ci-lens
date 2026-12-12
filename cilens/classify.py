"""Sort job steps into a few buckets by name."""
from __future__ import annotations

import re

OVERHEAD = "overhead"  # runner set up and tear down
CHECKOUT = "checkout"
SETUP = "setup"  # toolchains, dependencies, caches
BUILD = "build"
TEST = "test"
LINT = "lint"
OTHER = "other"

_RULES = [
    (OVERHEAD, r"^(set up job|complete job|post .+)$"),
    (CHECKOUT, r"checkout"),
    (TEST, r"\b(test|tests|pytest|jest|vitest|mocha|rspec|ctest|e2e|playwright|cypress)\b"),
    (LINT, r"\b(lint|eslint|ruff|flake8|mypy|typecheck|type-check|tsc|format|prettier|clippy|fmt)\b"),
    (SETUP, r"(^set up |setup-|\binstall|\bnpm ci\b|\bpnpm i\b|yarn install|yarn --frozen|pip install|\buv sync\b|poetry install|bundle install"
            r"|\bcache\b|\brestore\b|\bdownload\b|apt-get|\bbrew\b|cargo fetch|go mod download|depend|\bdeps\b"
            r"|toolchain|\bsdk\b)"),
    (BUILD, r"\b(build|compile|cmake|make|webpack|vite|bazel|docker|package|bundle)\b"),
]
_COMPILED = [(cat, re.compile(rx, re.I)) for cat, rx in _RULES]


def category(step_name: str) -> str:
    name = (step_name or "").strip()
    for cat, rx in _COMPILED:
        if rx.search(name):
            return cat
    return OTHER

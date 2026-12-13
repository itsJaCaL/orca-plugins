"""Packaged files (catalogue, page). In the single-file build they are embedded; in the wheel or a
source checkout they are read from the package folder."""
from __future__ import annotations

import os

EMBEDDED: dict[str, str] = {}


def text(name: str) -> str:
    if name in EMBEDDED:
        return EMBEDDED[name]
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, *name.split("/")), encoding="utf-8") as fh:
        return fh.read()

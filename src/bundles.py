"""Explicit export allowlists shared by the sender and the receiver."""

from core import ARTIFACTS, check

NOTES = ("capture.json", "minutes.json", "minutes.md")
SETS = {"notes": NOTES, "text": NOTES + ("transcript.json", "transcript.txt"), "full": ARTIFACTS}


def contents(desc):
    mode = desc.get("mode", "full")
    check(mode in SETS, "mode")
    order = ("manifest.json",) + SETS[mode]
    check(set(desc["sizes"]) == set(order), "bundle")
    return order

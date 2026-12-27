"""Proba hotărârii din porneste.py: python3 harta/proba.py"""
from datetime import datetime, timedelta, timezone
from porneste import hotaraste
def t(l, z, h=12): return datetime(2027, l, z, h, tzinfo=timezone.utc)
def r(la, rez="success", stare="completed"): return (la, stare, rez)
DEC = "2026-12-25"
assert hotaraste(datetime(2026, 12, 31, 23, tzinfo=timezone.utc), DEC, None, []) is None, "în decembrie nu pornește singură"
assert hotaraste(t(1, 1, 3), DEC, None, []) is None, "nu chiar la miezul nopții"
assert hotaraste(t(1, 1, 7), DEC, None, []) == "lunar"
assert hotaraste(t(1, 1, 7), DEC, None, [r(t(1, 1, 6), None, "in_progress")]) is None, "una singură odată"
assert hotaraste(t(1, 1, 9), DEC, None, [r(t(1, 1, 7), "failure")]) is None, "nu insistă imediat"
assert hotaraste(t(1, 2, 7), DEC, None, [r(t(1, 1, 7), "failure")]) == "lunar", "mai încearcă a doua zi"
assert hotaraste(t(1, 4, 7), DEC, None, [r(t(1, z, 7), "failure") for z in (3, 2, 1)]) is None, "se oprește după trei"
assert hotaraste(t(1, 20), "2027-01-01-07", None, [r(t(1, 1, 7))]) is None, "o dată pe lună"
assert hotaraste(t(1, 20), "2027-01-01-07", t(1, 20, 11), [r(t(1, 1, 7))]) == "cerere"
assert hotaraste(t(1, 20), "2027-01-20-11", t(1, 20, 10), [r(t(1, 20, 11))]) is None, "cererea este deja făcută"
assert hotaraste(t(1, 20), DEC, t(1, 20, 10), [r(t(1, 20, 11), "failure")]) is None, "o cerere nereușită nu se reia la nesfârșit"
assert hotaraste(t(1, 4, 9), DEC, t(1, 4, 8), [r(t(1, z, 7), "failure") for z in (3, 2, 1)]) == "cerere"
assert hotaraste(t(2, 1, 7), "2027-01-20-11", None, [r(t(1, 20, 11))]) == "lunar"
print("bine")

"""Testy rozpoznawania tej samej oferty. Uruchom: python scripts/test_dedup.py (lub pytest)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manage_listing import _STATUS_RANK, same_offer_cross_portal, same_offer_relisted  # noqa: E402

DESC = " ".join(f"słowo{i}" for i in range(60))


def offer(**kw) -> dict:
    return {"source": "otodom", "source_id": "1", "kind": "dzialka", "area_m2": 3000, "price": 199000,
            "location": {"city": "Sierpnica"}, "description": DESC, **kw}


def test_relisted_same_portal():
    assert same_offer_relisted(offer(), offer(source_id="2", description=DESC + " nowy dopisek"))


def test_other_plot_from_series():
    a, b = offer(description=DESC + " działka 18/4"), offer(description=DESC + " działka 18/5")
    assert not same_offer_relisted(a, b)
    assert not same_offer_relisted(offer(), offer(area_m2=3100))


def test_different_or_missing_description():
    assert not same_offer_relisted(offer(), offer(description=" ".join(f"inne{i}" for i in range(60))))
    assert not same_offer_relisted(offer(description=None), offer(description=None))


def test_cross_portal_unchanged():
    assert same_offer_cross_portal(offer(), offer(source="olx", description="inny"))
    assert not same_offer_cross_portal(offer(), offer())
    assert not same_offer_relisted(offer(), offer(source="olx"))


def test_rejected_beats_default_status():
    assert _STATUS_RANK["favorite"] > _STATUS_RANK["watch"] > _STATUS_RANK["inactive"] > _STATUS_RANK["active"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)

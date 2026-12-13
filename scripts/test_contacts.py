"""Testy ekstraktora kontaktów (contacts.py). Uruchom: python scripts/test_contacts.py (lub pytest)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contacts import extract_contacts, extract_emails, extract_phones, is_mobile, merge_contact  # noqa: E402

POSITIVE = [
    ("Kontakt: +48 600 123 456", ["+48600123456"]),
    ("dzwoń 600-123-456", ["+48600123456"]),
    ("600123456", ["+48600123456"]),
    ("tel. 74 842 11 22", ["+48748421122"]),
    ("tel. (74) 842-11-22", ["+48748421122"]),
    ("Tel: 600.123.456", ["+48600123456"]),
    ("tel. 501-18-18-75", ["+48501181875"]),
    ("+48600123456 lub 0048 601 234 567", ["+48600123456", "+48601234567"]),
    ("tel. +48 575 479 256&nbsp;lub +48 575 479 259", ["+48575479256", "+48575479259"]),
    ("Numery: 600123456 601654321", ["+48600123456", "+48601654321"]),
    ("kontaktuj się z nami  734 827 322   lub napisz", ["+48734827322"]),
    ("📞 790 111 222", ["+48790111222"]),
    ("+48 (74) 842 11 22", ["+48748421122"]),
    ("Kontakt: Anna - 666 039 371  | 74 867 08 06 , Jan - 697 834 391", ["+48666039371", "+48748670806", "+48697834391"]),
]

NEGATIVE = [
    "Cena 125 000 000 zł",
    "Cena: 350 000 zł, 1 250 000 PLN",
    "Działka 3 000 m2, nr 162/5, obręb 0012",
    "Kod pocztowy 58-500 Jelenia Góra",
    "NIP 123-456-32-18",
    "KW JG1J/00012345/6",
    "Nr oferty: 607423588",
    "ID: 204753252",
    "Data 2024-05-12 12:30",
    "Powierzchnia 600 123 456 m²",
    "157805422",                     # 9 cyfr ciągiem, strefa stacjonarna, bez kontekstu
    "Działka 15 780 54 22 m",
    "1 600 123 456",                 # 10 cyfr
    "600 123 456 789",
    "Numer działki 600123456",
    "Dzwoniąc pytaj o ofertę numer 165500014.",
    "Dzwoniąc podaj nr oferty 600123456",
    "12345678901",
    "lat: 50.4204884",
    "[mapa](https://www.openstreetmap.org/?mlat=50.4204884&mlon=16.82533904)",
    "https://www.olx.pl/d/oferta/x-ID600123456.html",
]


def test_positive():
    for text, exp in POSITIVE:
        assert extract_phones(text) == exp, (text, extract_phones(text), exp)


def test_negative():
    for text in NEGATIVE:
        assert extract_phones(text) == [], (text, extract_phones(text))


def test_emails():
    assert extract_emails("pisz: Jan.Kowalski@Example.PL, albo biuro@agencja.com.pl.") == [
        "Jan.Kowalski@example.pl", "biuro@agencja.com.pl"]
    assert extract_emails("logo@2x.png i nic więcej") == []
    assert extract_emails("brak maila tutaj @ nic") == []


def test_mobile():
    assert is_mobile("+48600123456") and is_mobile("501 18 18 75")
    assert not is_mobile("+48748421122") and not is_mobile("+48586001122")


def test_raw_context():
    assert extract_contacts({"raw": {"contact_phone": "607423588"}})["phones"] == ["+48607423588"]
    assert extract_contacts({"raw": {"contact_phone": "748421122"}})["phones"] == ["+48748421122"]


def test_merge_keeps_manual():
    c, ch = merge_contact({"name": "Jan", "phone": "698 389 485", "email": None},
                          {"phones": ["+48600123456", "+48698389485"], "emails": ["a@b.pl"]})
    assert ch
    assert c["phone"] == "698 389 485"          # ręczny zapis bez zmian
    assert c["phones"] == ["+48698389485", "+48600123456"]
    assert c["email"] == "a@b.pl" and c["emails"] == ["a@b.pl"]
    c2, ch2 = merge_contact(c, {"phones": ["+48600123456"], "emails": []})
    assert not ch2 and c2 == c
    c3, ch3 = merge_contact({"name": None, "phone": None, "email": None}, {"phones": [], "emails": []})
    assert not ch3


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"OK   {name}")
            except AssertionError as exc:
                fails += 1
                print(f"FAIL {name}: {exc}")
    print(f"{'FAILED' if fails else 'PASSED'} ({fails} błędów)")
    sys.exit(1 if fails else 0)

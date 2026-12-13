"""
contacts.py — deterministyczny ekstraktor kontaktu (telefony PL + e-maile) z treści ogłoszenia.

Źródła: description, title, notes[].text, raw (rekord scrapera) i istniejące contact.*.
Telefony normalizowane do `+48XXXXXXXXX`. Nie łapie cen, powierzchni, numerów działek (162/5),
kodów pocztowych, NIP/KW/REGON, ID ogłoszeń ani dat — reguły:
  - dokładnie 9 cyfr (po zdjęciu prefiksu +48/0048/(48)) w typowym układzie grup (3-3-3, 2-3-2-2,
    3-2-2-2, 2-7 lub ciągiem), bez sąsiadujących cyfr/liter/ukośnika,
  - prefiks musi być prawdziwą strefą PL (komórkowa albo stacjonarna),
  - numer stacjonarny wymaga słowa-klucza w pobliżu („tel”, „kontakt”, „dzwoń”, ☎ …) albo prefiksu +48,
  - odrzuca liczby z jednostką za nimi (zł, m², ha…) i po słowach typu „nr oferty”, „NIP”, „KW”, „ID”.

Schemat w frontmatterze (zgodny wstecz): contact.name / contact.phone / contact.email +
contact.phones[] / contact.emails[] (pierwszy element = contact.phone / contact.email). Istniejących
wartości (ręcznych / z notatek) nie nadpisujemy — tylko uzupełniamy brakujące i dopisujemy nowe do list.
"""
from __future__ import annotations

import html
import re
from typing import Any, Iterable

MOBILE_PREFIXES = {"45", "50", "51", "53", "57", "60", "66", "69", "72", "73", "78", "79", "88"}
LANDLINE_PREFIXES = {
    "12", "13", "14", "15", "16", "17", "18", "22", "23", "24", "25", "29", "32", "33", "34",
    "41", "42", "43", "44", "46", "48", "52", "54", "55", "56", "58", "59", "61", "62", "63",
    "65", "67", "68", "71", "74", "75", "76", "77", "81", "82", "83", "84", "85", "86", "87",
    "89", "91", "94", "95",
}

_S = r"[ \-. ]?"  # pojedynczy (opcjonalny) separator grup
_PHONE_RE = re.compile(
    r"(?<![\w/+@#=.,])"
    r"(?P<cc>(?:\+|00)[  ]?48[ \-. ]?|\(\+?48\)[  ]?)?"
    r"(?P<num>"
    r"\d{3}" + _S + r"\d{3}" + _S + r"\d{3}"                                   # 600 123 456
    r"|\(?\d{2}\)?" + _S + r"\d{3}" + _S + r"\d{2}" + _S + r"\d{2}"            # (74) 842 11 22
    r"|\d{3}" + _S + r"\d{2}" + _S + r"\d{2}" + _S + r"\d{2}"                  # 501-18-18-75
    r"|\(?\d{2}\)?[ \-\u00a0]?\d{7}"  # bez kropki — „50.4204884” to współrzędna                                            # 74 8421122
    r")"
    r"(?![\w/]|[.,\-]\d|[  ]\d{1,3}(?!\d))",
    re.I,
)
_UNIT_AFTER = re.compile(r"^\s*(zł|zl\b|pln|eur|€|\$|tys|mln|m2|m²|m\.?\s?kw|ha\b|ar\b|a\b|arów|gr\b|km\b|m\b|szt)", re.I)
_CTX_PHONE = re.compile(r"(tel|telefon|kom\b|kom\.|komórk|gsm|kontakt|dzwo|zadzwo|sms|whats|nr\.?\s*tel|numer|☎|📞|📱|call)", re.I)
_CTX_BAD = re.compile(
    r"(nr\.?\s*(oferty|ogłosz|ogl|ewid|działki|dz\.|kw|ref)|numer\s+(oferty|ogłosz|ewid|działki|kw|ref)|"
    r"(ofert\w*|ogłosz\w*|ogl\.?)\s+(o\s+)?(numer|nr\.?|id)|\bid\b|\bnip\b|\bkw\b|regon|pesel|krs|konto|rachunk|iban|księg|ewidencyjn|obręb|kod)\W{0,6}$",
    re.I,
)
_EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w@])")
_EMAIL_BAD_TLD = {"png", "jpg", "jpeg", "gif", "webp", "svg", "bmp"}
_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)


def _clean(text: str) -> str:
    text = html.unescape(text)
    text = _TAG_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)  # linki (współrzędne, ID w URL-ach) to nie kontakt
    return text.replace("‑", "-").replace("–", "-").replace("‒", "-")


def normalize_phone(raw: Any) -> str | None:
    """Znormalizuj zapis numeru PL do +48XXXXXXXXX (None, gdy to nie wygląda na numer PL)."""
    if raw is None:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 11 and digits.startswith("48"):
        digits = digits[2:]
    elif len(digits) == 13 and digits.startswith("0048"):
        digits = digits[4:]
    if len(digits) != 9:
        return None
    if digits[:2] not in MOBILE_PREFIXES and digits[:2] not in LANDLINE_PREFIXES:
        return None
    return "+48" + digits


def is_mobile(phone: Any) -> bool:
    n = normalize_phone(phone)
    return bool(n) and n[3:5] in MOBILE_PREFIXES


def extract_phones(text: Any, assume_context: bool = False) -> list[str]:
    """Znajdź numery telefonów PL w tekście → lista +48XXXXXXXXX (kolejność wystąpienia, bez dubli).
    assume_context=True: tekst to pole kontaktowe (np. raw.contact_phone) — nie wymagaj słowa „tel”."""
    if not text or not isinstance(text, str):
        return []
    t = _clean(text)
    out: list[str] = []
    last_end = -999
    for m in _PHONE_RE.finditer(t):
        num = m.group("num")
        digits = re.sub(r"\D", "", num)
        if len(digits) != 9:
            continue
        if re.findall(r"[ \-.\u00a0]", num) == ["."]:  # „50.4204884” — liczba dziesiętna, nie numer
            continue
        if _UNIT_AFTER.match(t[m.end():m.end() + 8]):
            continue
        before = t[max(0, m.start() - 40):m.start()]
        if _CTX_BAD.search(before):
            continue
        if re.search(r"(?<!\d)\d{1,3}[ \-.\u00a0]$", before):  # dalszy ciąg dłuższej liczby (np. „1 600 123 456”)
            continue
        pref = digits[:2]
        mobile = pref in MOBILE_PREFIXES
        if not mobile and pref not in LANDLINE_PREFIXES:
            continue
        has_cc = bool(m.group("cc"))
        # kontekst: słowo-klucz tuż przed albo poprzedni numer ≤30 znaków wcześniej („600… | 74 867 08 06”)
        ctx = (assume_context or has_cc or bool(_CTX_PHONE.search(before[-30:]))
               or m.start() - last_end <= 30)
        # komórkowy prefiks + ścisłe granice wystarczają (ID/NIP/KW odcina _CTX_BAD);
        # stacjonarny wymaga kontekstu („tel”, „kontakt”…) albo prefiksu +48
        if not (mobile or ctx):
            continue
        last_end = m.end()
        n = "+48" + digits
        if n not in out:
            out.append(n)
    return out


def extract_emails(text: Any) -> list[str]:
    if not text or not isinstance(text, str):
        return []
    out: list[str] = []
    for m in _EMAIL_RE.finditer(_clean(text)):
        e = m.group(0).strip(".")
        local, _, domain = e.rpartition("@")
        if domain.rsplit(".", 1)[-1].lower() in _EMAIL_BAD_TLD:
            continue
        e = f"{local}@{domain.lower()}"
        if e.lower() not in {x.lower() for x in out}:
            out.append(e)
    return out


def _walk_strings(obj: Any, key: str = "") -> Iterable[tuple[str, str]]:
    if isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_strings(v, key)


def extract_contacts(data: dict) -> dict:
    """Wyciągnij {phones, emails} z rekordu/frontmattera (notatki → tytuł/opis → raw)."""
    phones: list[str] = []
    emails: list[str] = []

    def add(p: list[str], e: list[str]) -> None:
        for x in p:
            if x not in phones:
                phones.append(x)
        for x in e:
            if x.lower() not in {y.lower() for y in emails}:
                emails.append(x)

    for n in data.get("notes") or []:
        txt = n.get("text") if isinstance(n, dict) else n
        add(extract_phones(txt), extract_emails(txt))
    for key in ("title", "description", "_body"):  # _body: treść .md (np. kontakt odczytany w deep-dive)
        add(extract_phones(data.get(key)), extract_emails(data.get(key)))
    for k, s in _walk_strings(data.get("raw") or {}):
        phoney = bool(re.search(r"phone|tel|contact|kontakt", k, re.I))
        add(extract_phones(s, assume_context=phoney), extract_emails(s))
    return {"phones": phones, "emails": emails}


def merge_contact(contact: dict | None, found: dict) -> tuple[dict, bool]:
    """Scal wykryte kontakty z istniejącym contact.* bez nadpisywania. Zwraca (nowy_contact, zmieniono?)."""
    old = dict(contact or {})
    c = {"name": old.get("name"), "phone": old.get("phone"), "email": old.get("email")}
    for k, v in old.items():
        if k not in c:
            c[k] = v

    phones: list[str] = []
    for p in [c.get("phone")] + list(old.get("phones") or []) + list(found.get("phones") or []):
        n = normalize_phone(p)
        if n and n not in phones:
            phones.append(n)
    emails: list[str] = []
    for e in [c.get("email")] + list(old.get("emails") or []) + list(found.get("emails") or []):
        if isinstance(e, str) and "@" in e and e.strip().lower() not in {x.lower() for x in emails}:
            emails.append(e.strip())

    if not c.get("phone") and phones:
        c["phone"] = phones[0]
    if not c.get("email") and emails:
        c["email"] = emails[0]
    if phones:
        c["phones"] = phones
    if emails:
        c["emails"] = emails
    changed = c != {**{"name": None, "phone": None, "email": None}, **old}
    return c, changed

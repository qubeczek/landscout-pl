"""
fetch_listing.py — pobierz POJEDYNCZE ogłoszenie z wklejonego URL i zwróć
znormalizowany rekord (taki sam schemat jak scrapery). Do trybu hybrydowego:
użytkownik wkleja link, my budujemy rekord, properties-list-manage go zapisuje.

Obsługa:
- olx.pl     → window.__PRERENDERED_STATE__ → ad (zawiera lat/lon, params, zdjęcia)
- otodom.pl  → <script id="__NEXT_DATA__"> → props.pageProps.ad (realne współrzędne)
- gethome.pl → window.__INITIAL_STATE__ → obiekt oferty
- facebook.com → post grupy (share/p/<token> lub permalink) przez trwały profil Playwright

Użycie:
  python fetch_listing.py --url "https://www.otodom.pl/pl/oferta/...."
Wynik: JSON {"meta":..., "listings":[<record>]} (lista 0/1-elementowa) na stdout.
"""
from __future__ import annotations

import argparse
import base64
import json
import re

import common
import scrape_gethome
import scrape_olx
import scrape_otodom


def _infer_transaction(url: str) -> str:
    return "rent" if re.search(r"wynajem|do-wynajecia|wynajmij", url) else "sale"


def _downscale_olx(url: str) -> str:
    return re.sub(r";s=\d+x\d+", ";s=1024x768", url or "")


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and isinstance(obj[key], dict):
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key)
            if r:
                return r
    return None


# --- OLX ------------------------------------------------------------------
def fetch_olx(url: str, transaction: str) -> dict | None:
    html = common.http_get(url, accept="text/html").text
    m = re.search(r"window\.__PRERENDERED_STATE__\s*=\s*", html)
    if not m:
        return None
    qpos = html.index('"', m.end())
    inner, _ = json.JSONDecoder().raw_decode(html, qpos)
    state = json.loads(inner)
    container = _find_key(state, "ad") or {}
    ad = container.get("ad") if isinstance(container.get("ad"), dict) else container
    if not ad or not ad.get("id"):
        return None

    params = {p.get("key"): p.get("value") for p in ad.get("params", []) or []}
    loc = ad.get("location") or {}
    mp = ad.get("map") or {}
    price = common.to_int(((ad.get("price") or {}).get("regularPrice") or {}).get("value"))
    # dom rozpoznajemy po obecności 'builttype' (działka go nie ma); wtedy 'm'=pow. domu, 'area'=pow. działki
    is_dom = bool(params.get("builttype"))
    house_m2 = common.to_int(params.get("m"))
    if is_dom:
        area = common.to_int(params.get("area"))  # teren
    else:
        area = house_m2
    ppm = common.to_int(params.get("price_per_m"))
    if ppm is None and price and area and not is_dom:
        ppm = round(price / area)

    rec = common.empty_record()
    rec["source"] = "olx"
    rec["source_id"] = str(ad.get("id"))
    rec["url"] = ad.get("url") or url
    rec["title"] = ad.get("title")
    rec["kind"] = "dom" if is_dom else "dzialka"
    rec["price"] = price
    rec["area_m2"] = area
    rec["price_per_m2"] = None if is_dom else ppm
    rec["transaction"] = transaction
    if is_dom:
        rec["plot_type"] = params.get("builttype") if isinstance(params.get("builttype"), str) else None
        rec["raw"] = {"house_area_m2": house_m2, "house_price_per_m2": ppm}
    else:
        rec["plot_type"] = params.get("type") if isinstance(params.get("type"), str) else None
    rec["location"] = {
        "city": loc.get("cityName"),
        "region": loc.get("regionName"),
        "address": loc.get("districtName"),
    }
    if mp.get("lat") and mp.get("lon"):
        rec["lat"], rec["lon"] = mp["lat"], mp["lon"]
        rec["coords_approx"] = not mp.get("show_detailed", False)
    rec["owner_type"] = "agency" if ad.get("isBusiness") else "private"
    rec["images"] = [_downscale_olx(p if isinstance(p, str) else p.get("link", "")) for p in ad.get("photos", []) or []]
    rec["images"] = [i for i in rec["images"] if i]
    rec["date_created"] = ad.get("createdTime")
    rec["description"] = ad.get("description")
    return rec


# --- Otodom ---------------------------------------------------------------
def _otodom_city(loc: dict) -> str | None:
    rg = (loc.get("reverseGeocoding") or {}).get("locations") or []
    for level in ("city", "town", "village"):
        for node in rg:
            if node.get("locationLevel") == level:
                return node.get("name")
    return rg[-1]["name"] if rg else None


def fetch_otodom(url: str, transaction: str) -> dict | None:
    html = common.http_get(url, accept="text/html").text
    m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        from scrape_otodom import _fetch_page_playwright  # fallback
        rendered = _fetch_page_playwright(url)
        if not rendered:
            return None
        m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', rendered, re.S)
        if not m:
            return None
    ad = json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("ad")
    if not ad:
        return None
    target = ad.get("target") or {}
    loc = ad.get("location") or {}
    coords = loc.get("coordinates") or {}
    addr = loc.get("address") or {}

    # dom rozpoznajemy po obecności pola Terrain_area (działka go nie ma); wtedy Area=pow. domu, Terrain_area=teren
    terrain = common.to_int(target.get("Terrain_area"))
    house_m2 = common.to_int(target.get("Area"))
    is_dom = terrain is not None
    house_ppm = common.to_int(target.get("Price_per_m"))

    rec = common.empty_record()
    rec["source"] = "otodom"
    rec["source_id"] = str(ad.get("id"))
    rec["url"] = ad.get("url") or url
    rec["title"] = ad.get("title")
    rec["kind"] = "dom" if is_dom else "dzialka"
    rec["price"] = common.to_int(target.get("Price"))
    rec["area_m2"] = terrain if is_dom else house_m2
    rec["price_per_m2"] = None if is_dom else house_ppm
    rec["transaction"] = transaction
    build_type = (target.get("Build_type") or target.get("Building_type"))
    if isinstance(build_type, list):
        build_type = build_type[0] if build_type else None
    plot = build_type or next(
        (c.get("value") for c in ad.get("characteristics", []) if c.get("key") == "type"), None)
    rec["plot_type"] = plot
    if is_dom:
        rec["raw"] = {"terrain_area_m2": terrain, "house_area_m2": house_m2, "house_price_per_m2": house_ppm}
    rec["location"] = {
        "city": _otodom_city(loc),
        "region": next((c.get("value") for c in ad.get("characteristics", []) if c.get("key") == "province"), None),
        "address": (addr.get("street") or {}).get("name") if addr.get("street") else None,
    }
    if coords.get("latitude") and coords.get("longitude"):
        rec["lat"], rec["lon"] = coords["latitude"], coords["longitude"]
        rec["coords_approx"] = False
    atype = (ad.get("advertiserType") or "").lower()
    rec["owner_type"] = "private" if atype == "private" else ("developer" if atype == "developer" else "agency")
    rec["images"] = _otodom_images(ad.get("images"))
    rec["date_created"] = ad.get("createdAt")
    rec["description"] = re.sub(r"<[^>]+>", " ", ad.get("description") or "").strip() or None
    return rec



def _otodom_images(items) -> list[str]:
    """Adresy zdjęć z karty/listingu Otodom.

    Otodom zmienił schemat obiektu zdjęcia: kiedyś `{"large": ..., "medium": ...}`,
    obecnie `{"url": ..., "isFloorPlan": ...}`. Bierzemy pierwszy dostępny klucz.
    """
    out = []
    for img in items or []:
        if isinstance(img, str):
            link = img
        elif isinstance(img, dict):
            link = img.get("large") or img.get("url") or img.get("medium") or img.get("small")
        else:
            link = None
        if link and link not in out:
            out.append(link)
    return out

# --- Facebook -------------------------------------------------------------
def _fb_json_str(html: str, key: str) -> str | None:
    """Wyciągnij wartość `"<key>":{... "text":"..."}` z JSON-a wklejonego w HTML posta."""
    m = re.search(r'"' + key + r'":\{(?:[^{}]|\{[^{}]*\})*?"text":"((?:[^"\\]|\\.)*)"', html)
    if not m:
        return None
    try:
        return json.loads('"' + m.group(1) + '"')
    except Exception:  # noqa: BLE001
        return None


def _fb_walk(o):
    """Wszystkie słowniki w drzewie JSON (DFS, w kolejności dokumentu)."""
    stack = [o]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            stack.extend(reversed(list(cur.values())))
        elif isinstance(cur, list):
            stack.extend(reversed(cur))


def _fb_story(html: str, post_id: str | None, text: str | None = None) -> dict | None:
    """Węzeł Story TEGO posta z JSON-ów strony (`<script type="application/json">`).
    Zalogowana strona posta zawiera też feed, reklamy i inne posty — wszystko, co dotyczy oferty
    (treść, załączniki), bierzemy wyłącznie z węzła o `post_id` == id posta (fallback: ta sama treść)."""
    by_id = by_text = None
    for blob in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
        if '"attachments"' not in blob or (post_id and post_id not in blob and not text):
            continue
        try:
            data = json.loads(blob)
        except Exception:  # noqa: BLE001
            continue
        for d in _fb_walk(data):
            if not isinstance(d.get("attachments"), list):
                continue
            msg = d.get("message")
            has_msg = isinstance(msg, dict) and bool(msg.get("text"))
            if post_id and str(d.get("post_id")) == post_id:
                if has_msg:  # węzeł z treścią i załącznikami — najlepszy
                    return d
                by_id = by_id or d
            elif by_text is None and text and has_msg and msg.get("text") == text:
                by_text = d
    return by_id or by_text


def _fb_best_uri(photo: dict) -> tuple[int, str] | None:
    """Największy wariant (photo_image/image/viewer_image…) węzła Photo: (pole, uri)."""
    best = None
    for v in photo.values():
        if isinstance(v, dict) and isinstance(v.get("uri"), str) and "scontent" in v["uri"]:
            area = (v.get("height") or 0) * (v.get("width") or 0)
            if best is None or area > best[0]:
                best = (area, v["uri"])
    return best


def _fb_photo_map(story: dict | None) -> dict[str, str]:
    """Zdjęcia posta z załączników jego węzła Story (`attachments` → media / all_subattachments):
    {id Photo: uri największego wariantu}, w kolejności galerii. Zdjęcia spoza tego posta
    (feed, reklamy, awatary) nie są brane pod uwagę."""
    best: dict[str, tuple[int, str]] = {}
    for d in _fb_walk((story or {}).get("attachments") or []):
        if d.get("__typename") != "Photo" or not d.get("id"):
            continue
        b = _fb_best_uri(d)
        if b and (str(d["id"]) not in best or b[0] > best[str(d["id"])][0]):
            best[str(d["id"])] = b
    return {k: uri for k, (_, uri) in best.items()}


def _fb_images(story: dict | None) -> list[str]:
    """Galeria posta (tylko zdjęcia z węzła Story tego posta)."""
    return list(_fb_photo_map(story).values())


def _fb_gallery_walk(page, set_tok: str, known: dict[str, str], count: int) -> dict[str, str]:
    """Galeria „+N": strona posta zawiera tylko kilka pierwszych zdjęć, resztę czytamy z przeglądarki
    zdjęć (photo/?fbid=…&set=<gm.|pcb.><id posta>) idąc po `nextMediaAfterNodeId` aż do zamknięcia
    cyklu lub `count` zdjęć. Każdy błąd → zostają zdjęcia już znane (bez zgadywania)."""
    if not known:
        return known
    ordered: dict[str, str] = {}
    cur = next(iter(known))
    for _ in range(min(count, 60)):
        if cur in ordered:
            break
        try:
            page.goto(f"https://www.facebook.com/photo/?fbid={cur}&set={set_tok}",
                      wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            html = page.content()
        except Exception:  # noqa: BLE001
            break
        uri, nxt = None, None
        for blob in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
            if "currMedia" not in blob and "nextMediaAfterNodeId" not in blob:
                continue
            try:
                data = json.loads(blob)
            except Exception:  # noqa: BLE001
                continue
            for d in _fb_walk(data):
                cm = d.get("currMedia")
                if isinstance(cm, dict) and str(cm.get("id")) == cur and not uri:
                    b = _fb_best_uri(cm)
                    uri = b[1] if b else None
                nm = d.get("nextMediaAfterNodeId")
                if isinstance(nm, dict) and nm.get("id") and not nxt:
                    nxt = str(nm["id"])
        if not uri:
            break
        ordered[cur] = uri
        if not nxt:
            break
        cur = nxt
    for k, v in known.items():  # zdjęcia z posta, których nie dało się przejść — na koniec
        ordered.setdefault(k, v)
    return ordered


def _fb_gallery_count(story: dict | None) -> int:
    """Liczba zdjęć posta wg FB (`all_subattachments.count`; galeria „+N" pokazuje tylko kilka)."""
    n = 0
    for d in _fb_walk((story or {}).get("attachments") or []):
        sub = d.get("all_subattachments")
        if isinstance(sub, dict) and isinstance(sub.get("count"), int):
            n = max(n, sub["count"])
    return n


def _fb_area_m2(text: str) -> int | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*ha\b", text, re.I)
    if m:
        return int(round(float(m.group(1).replace(",", ".")) * 10000))
    m = re.search(r"(\d[\d  .]{2,})\s*(?:m2|m²|mkw)", text, re.I)
    if m:
        return common.to_int(m.group(1))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*ar(?:y|ów)?\b", text, re.I)
    if m:
        return int(round(float(m.group(1).replace(",", ".")) * 100))
    return None


def fetch_facebook(url: str, transaction: str) -> dict | None:
    """Post z grupy FB (także link share/p/<token>). Strona jest renderowana JS-em i blokuje
    zwykłe GET-y, więc czytamy ją przeglądarką na trwałym profilu ze `scrape_facebook`
    (zalogowanym, jeśli użytkownik wykonał `scrape_facebook.py --login`). Dane bierzemy z JSON-a
    wklejonego w HTML (message.text / formatted_price / location_text / creation_time / uri zdjęć).
    Zdjęcia: tylko z węzła Story tego posta; galerię „+N" dociągamy z przeglądarki zdjęć
    (wymaga zalogowanego profilu — wylogowanemu zostają pierwsze zdjęcia z posta)."""
    from playwright.sync_api import sync_playwright  # lokalnie — zależność opcjonalna

    import scrape_facebook as sfb

    with sync_playwright() as pw:
        ctx = sfb._open_context(pw, headless=True)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)
            final_url, html = page.url, page.content()
            try:
                page_title = page.title()
            except Exception:  # noqa: BLE001
                page_title = ""
            pid = (re.search(r"/(?:permalink|posts)/(\d+)", final_url)
                   or re.search(r"sale_post_id=(\d+)", final_url)
                   or re.search(r"story_fbid=(\d+)", final_url))
            # Zalogowana strona posta zawiera też feed/reklamy/inne posty — treść i zdjęcia bierzemy
            # tylko z węzła Story tego posta (nie „pierwsze z brzegu" z całego HTML-a).
            story = _fb_story(html, pid.group(1) if pid else None, _fb_json_str(html, "message"))
            photos = _fb_photo_map(story)
            n_gallery = _fb_gallery_count(story)
            if story and pid and n_gallery > len(photos):
                set_tok = ("gm." if "/groups/" in final_url else "pcb.") + pid.group(1)
                photos = _fb_gallery_walk(page, set_tok, photos, n_gallery)
        finally:
            ctx.close()

    msg = (story or {}).get("message")
    text = (msg.get("text") if isinstance(msg, dict) else None) or _fb_json_str(html, "message")
    if not text:
        return None
    gid = re.search(r"/groups/(\d+)", final_url)
    if not pid:
        return None
    group_id = gid.group(1) if gid else None
    post_id = pid.group(1)
    author = re.search(r"[?&]id=(\d+)", final_url)
    if group_id:
        permalink = f"https://www.facebook.com/groups/{group_id}/permalink/{post_id}/"
    elif "story_fbid=" in final_url and author:
        # post z profilu prywatnego/strony (nie z grupy)
        permalink = f"https://www.facebook.com/{author.group(1)}/posts/{post_id}/"
    else:
        permalink = final_url.split("?")[0]

    # formatted_price/location_text są wiarygodne tylko w postach sprzedażowych grup; na stronie posta
    # z profilu pochodzą z innych elementów (np. „1 USD", miasto z profilu) — wtedy bierzemy z treści.
    price_txt = (_fb_json_str(html, "formatted_price") or "") if group_id else ""
    price = common.to_int(re.sub(r"[^\d]", "", price_txt)) if price_txt else None
    if price is None:
        m = re.search(r"cena[^\d]{0,20}([\d  .]{4,})", text, re.I)
        price = common.to_int(re.sub(r"[^\d]", "", m.group(1))) if m else None

    loc_txt = (_fb_json_str(html, "location_text") or "") if group_id else ""
    if not loc_txt:
        m = re.search(r"\U0001F4CD\s*([A-ZĄĆĘŁŃÓŚŹŻ][\w\-ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]+(?:[ -][A-ZĄĆĘŁŃÓŚŹŻ][\w\-ąćęłńóśźż]+)*)", text)
        loc_txt = m.group(1) if m else ""
    city, region = None, None
    if loc_txt:
        parts = [p.strip() for p in loc_txt.split(",") if p.strip()]
        city = parts[0] if parts else None
        region = parts[1] if len(parts) > 1 else None

    ct = re.search(r'"creation_time":(\d{9,})', html)
    date_created = None
    if ct:
        import datetime
        date_created = datetime.datetime.fromtimestamp(int(ct.group(1))).isoformat(timespec="seconds")

    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    group_name = (page_title.split("|")[0].strip() or None) if page_title else None
    phone = re.search(r"(?:\+48[\s-]*)?(?:\d[\s-]?){9,11}", text)
    is_dom = bool(re.search(r"\b(sprzedam|na sprzeda\u017c|oferuj\u0119)\s+(?:\w+\s+){0,2}"
                            r"(dom|domek|gospodarstwo|siedlisko z|budynek mieszkalny)", text, re.I))

    rec = common.empty_record()
    rec["source"] = "facebook"
    rec["source_id"] = f"{group_id}_{post_id}" if group_id else post_id
    rec["url"] = permalink
    rec["title"] = (first[:120] or "Post FB")
    rec["kind"] = "dom" if is_dom else "dzialka"
    rec["price"] = price
    rec["transaction"] = transaction
    rec["location"] = {"city": city, "region": region, "address": None}
    rec["coords_approx"] = True
    rec["owner_type"] = "private"
    rec["images"] = list(photos.values())
    rec["date_created"] = date_created
    rec["description"] = text
    area = _fb_area_m2(text)
    rec["area_m2"] = area
    if area and price and not is_dom:
        rec["price_per_m2"] = round(price / area)
    rec["raw"] = {
        "group_id": group_id,
        "group_name": group_name,
        "post_id": post_id,
        "share_url": url if "/share/" in url else None,
        "contact_phone": phone.group(0).strip() if phone else None,
    }
    return rec


# --- gethome --------------------------------------------------------------
def fetch_gethome(url: str, transaction: str) -> dict | None:
    html = common.http_get(url, accept="text/html").text
    state = scrape_gethome._extract_initial_state(html)
    if not state:
        return None

    def find_offer(obj):
        if isinstance(obj, dict):
            if obj.get("coordinates") and obj.get("price") and (obj.get("property") or obj.get("name")):
                return obj
            for v in obj.values():
                r = find_offer(v)
                if r:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = find_offer(v)
                if r:
                    return r
        return None

    offer = find_offer(state)
    if not offer:
        return None
    prop = offer.get("property") or {}
    # dom: property.type == "house" lub obecny lot_size (pow. działki obok pow. domu)
    kind = "dom" if (prop.get("type") == "house" or prop.get("lot_size")) else "dzialka"
    return scrape_gethome.normalize(offer, transaction, kind)


# --- Morizon -------------------------------------------------------------
def _morizon_ld_offer(html: str) -> dict:
    """Znajdź blok JSON-LD @type=Offer (z ceną) na karcie morizon."""
    found: dict = {}

    def walk(o):
        nonlocal found
        if found:
            return
        if isinstance(o, dict):
            if o.get("@type") == "Offer" and o.get("price") is not None:
                found = o
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            walk(json.loads(m.group(1)))
        except Exception:
            continue
        if found:
            break
    return found


def fetch_morizon(url: str, transaction: str) -> dict | None:
    html = common.http_get(url, accept="text/html").text
    offer = _morizon_ld_offer(html)
    if not offer:
        return None
    name = offer.get("name") or ""
    cat = (offer.get("category") or "").lower()
    is_dom = ("dom" in cat) or bool(re.search(r"/oferta/sprzedaz-dom-", url))
    am = re.search(r"-(\d+)m2-mzn", url) or re.search(r"([\d\s]+)\s*m²", name)
    area = common.to_int(am.group(1)) if am else None
    loc_m = re.search(r"m²\s+(.+?)\s*$", name)
    mid = re.search(r"(mzn\d+)", url)
    # Galeria: miniatury morizon kodują w base64 URL oryginału (cdngr.pl) — odtwórz pełne zdjęcia.
    images, seen = [], set()
    for b in re.findall(r"/thumb/([A-Za-z0-9=]+)/", html):
        try:
            orig = base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore")
        except Exception:
            continue
        if orig.startswith("http") and re.search(r"\.(jpe?g|png|webp)", orig, re.I) and orig not in seen:
            seen.add(orig)
            images.append(orig)
    if not images:  # fallback: pojedyncze zdjęcie z JSON-LD
        img = offer.get("image")
        images = [img] if isinstance(img, str) and img else ([u for u in img if isinstance(u, str)] if isinstance(img, list) else [])

    rec = common.empty_record()
    rec["source"] = "morizon"
    rec["source_id"] = mid.group(1) if mid else url
    rec["url"] = offer.get("url") or url
    rec["title"] = name or None
    rec["kind"] = "dom" if is_dom else "dzialka"
    rec["price"] = common.to_int(offer.get("price"))
    rec["transaction"] = transaction
    rec["location"] = {"city": (loc_m.group(1).strip() if loc_m else None), "region": None, "address": None}
    if is_dom:
        rec["area_m2"] = None
        rec["raw"] = {"house_area_m2": area}
    else:
        rec["area_m2"] = area
        rec["price_per_m2"] = (rec["price"] // area) if (rec["price"] and area) else None
    rec["images"] = images
    rec["description"] = re.sub(r"<[^>]+>", " ", offer.get("description") or "").strip() or None
    return rec


PORTALS = {
    "olx.pl": fetch_olx,
    "otodom.pl": fetch_otodom,
    "gethome.pl": fetch_gethome,
    "morizon.pl": fetch_morizon,
    "facebook.com": fetch_facebook,
}


def fetch(url: str) -> tuple[list[dict], dict]:
    transaction = _infer_transaction(url)
    meta = {"url": url, "transaction": transaction}
    handler = next((fn for dom, fn in PORTALS.items() if dom in url), None)
    if handler is None:
        meta["error"] = f"Nieobsługiwany portal: {url}"
        return [], meta
    meta["source"] = handler.__name__.replace("fetch_", "")
    try:
        rec = handler(url, transaction)
    except Exception as exc:  # noqa: BLE001
        meta["error"] = f"Błąd pobierania: {exc}"
        return [], meta
    if not rec:
        meta["error"] = "Nie udało się wyciągnąć danych ze strony (zmiana struktury lub blokada)."
        return [], meta
    return [rec], meta


def main(argv: list[str] | None = None) -> int:
    common.setup_utf8()
    p = argparse.ArgumentParser(description="Pobierz pojedyncze ogłoszenie z URL.")
    p.add_argument("--url", required=True)
    args = p.parse_args(argv)
    records, meta = fetch(args.url)
    meta["returned"] = len(records)
    common.emit(records, meta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

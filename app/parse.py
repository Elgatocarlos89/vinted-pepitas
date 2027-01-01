"""Convierte el JSON bruto de Vinted en un dict plano. Tolerante a cambios de formato."""
import re
import unicodedata

STATUS_ID = {6: "new", 1: "new", 2: "very_good", 3: "good", 4: "fair"}

STATUS_WORDS = [
    ("neuf avec", "new"), ("neuf sans", "new"), ("new with", "new"), ("new without", "new"),
    ("nuevo con", "new"), ("nuevo sin", "new"), ("neu mit", "new"), ("neu ohne", "new"),
    ("tres bon", "very_good"), ("very good", "very_good"), ("muy bueno", "very_good"), ("sehr gut", "very_good"),
    ("bon etat", "good"), ("good", "good"), ("bueno", "good"), ("gut", "good"),
    ("satisfaisant", "fair"), ("satisfactory", "fair"), ("satisfactorio", "fair"), ("zufriedenstellend", "fair"),
]

COND_BUCKET = {"new": "new", "very_good": "used", "good": "used", "fair": "fair"}


def norm_text(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def money(v):
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("amount", v.get("value"))
    try:
        return round(float(str(v).replace(",", ".")), 2)
    except (TypeError, ValueError):
        return None


def currency(raw):
    for k in ("price", "total_item_price"):
        v = raw.get(k)
        if isinstance(v, dict) and v.get("currency_code"):
            return v["currency_code"]
    return raw.get("currency") or "EUR"


def condition(raw):
    txt = norm_text(raw.get("status") or raw.get("status_title") or "")
    for frag, st in STATUS_WORDS:
        if frag in txt:
            return st
    try:
        return STATUS_ID.get(int(raw.get("status_id")), "unknown")
    except (TypeError, ValueError):
        return "unknown"


def photo_url(raw):
    p = raw.get("photo") or {}
    if isinstance(p, dict) and (p.get("url") or p.get("full_size_url")):
        return p.get("url") or p.get("full_size_url")
    photos = raw.get("photos") or []
    if photos and isinstance(photos[0], dict):
        return photos[0].get("url")
    return None


def parse_item(raw, domain):
    user = raw.get("user") or {}
    rating = user.get("feedback_reputation")
    try:
        rating = round(float(rating) * 5, 2) if rating is not None and float(rating) <= 1 else rating
    except (TypeError, ValueError):
        rating = None
    st = condition(raw)
    url = raw.get("url") or ""
    if url.startswith("/"):
        url = domain.rstrip("/") + url
    if not url and raw.get("id"):
        url = f"{domain.rstrip('/')}/items/{raw['id']}"
    return {
        "id": int(raw["id"]),
        "title": raw.get("title") or "",
        "brand": raw.get("brand_title") or "",
        "size": raw.get("size_title") or "",
        "status_raw": raw.get("status") or "",
        "cond": COND_BUCKET.get(st, "used"),
        "price": money(raw.get("price")),
        "total_price": money(raw.get("total_item_price")),
        "currency": currency(raw),
        "url": url,
        "photo": photo_url(raw),
        "fav": int(raw.get("favourite_count") or 0),
        "seller": user.get("login") or "",
        "seller_rating": rating,
    }

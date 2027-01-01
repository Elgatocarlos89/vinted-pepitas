"""Precio de referencia de reventa a partir de los propios datos de Vinted."""
import statistics
import time


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    pos = (len(sorted_vals) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def robust(values):
    """Quita outliers (regla IQR) y devuelve lista ordenada."""
    v = sorted(x for x in values if x and x > 0)
    if len(v) < 4:
        return v
    q1, q3 = _quantile(v, 0.25), _quantile(v, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [x for x in v if lo <= x <= hi]


def reference(db, niche_name, model, cond, rules, exclude_id=None, size=None, now=None):
    """Devuelve dict {p25, p50, n, n_sold, source} o None si no hay datos suficientes."""
    now = now or time.time()
    since = now - rules["ref_window_days"] * 86400
    rows = db.comparables(niche_name, model, cond, since, exclude_id=exclude_id, size=size)
    all_prices = [r["price"] for r in rows]
    sold = [r["price"] for r in rows if r["gone_at"] is not None]
    if rules.get("use_sold_proxy") and len(sold) >= rules.get("min_sold_for_proxy", 5):
        vals, source = robust(sold), "desaparecidos (≈vendidos)"
    else:
        vals, source = robust(all_prices), "anuncios"
    if len(vals) < rules["min_comparables"]:
        return None
    return {
        "p25": round(_quantile(vals, 0.25), 2),
        "p50": round(statistics.median(vals), 2),
        "n": len(vals),
        "n_sold": len(sold),
        "source": source,
    }

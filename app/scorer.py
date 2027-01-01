"""Cálculo de coste real, reventa estimada y margen."""


def buy_cost(item, costs):
    if item.get("total_price"):
        total = item["total_price"]
    else:
        p = item["price"]
        total = p + costs["buyer_protection_fixed"] + p * costs["buyer_protection_pct"]
    return round(total + costs.get("inbound_shipping", 0.0), 2)


def evaluate(item, ref, rules, costs):
    if not ref or not item.get("price"):
        return None
    cost = buy_cost(item, costs)
    resale = round(ref["p50"] * (1 - rules["negotiation_discount"]), 2)
    profit = round(resale - cost, 2)
    margin = profit / cost if cost > 0 else 0
    ok = margin >= rules["min_margin"]
    if rules.get("max_price") and item["price"] > rules["max_price"]:
        ok = False
    return {"cost": cost, "resale": resale, "profit": profit, "margin": round(margin, 4), "ok": ok}


def prefilter_price(ref_p50, rules, costs):
    """Precio máximo de anuncio que podría dar el margen mínimo (para no gastar IA)."""
    resale = ref_p50 * (1 - rules["negotiation_discount"])
    max_cost = resale / (1 + rules["min_margin"])
    max_total = max_cost - costs.get("inbound_shipping", 0.0)
    return (max_total - costs["buyer_protection_fixed"]) / (1 + costs["buyer_protection_pct"])

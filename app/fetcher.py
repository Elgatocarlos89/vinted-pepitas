"""Acceso a Vinted a través de la librería open source vinted_scraper (Giglium)."""
import logging
import random
import time

log = logging.getLogger(__name__)


class VintedBlocked(Exception):
    pass


class VintedClient:
    def __init__(self, cfg):
        v = cfg["vinted"]
        self.domain = v["domain"]
        self.delay = max(2.0, float(v["request_delay_sec"]))
        self.per_page = int(v["per_page"])
        self._last = 0.0
        self._w = None

    def _wrapper(self):
        if self._w is None:
            from vinted_scraper import VintedWrapper
            self._w = VintedWrapper(self.domain)
        return self._w

    def reset(self):
        self._w = None

    def _throttle(self):
        wait = self._last + self.delay + random.uniform(0, 1.5) - time.time()
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()

    @staticmethod
    def build_params(niche, page=1, per_page=96, use_price_filter=True):
        p = {"search_text": niche["search_text"], "order": "newest_first", "page": page, "per_page": per_page}
        if niche.get("catalog_ids"):
            p["catalog_ids"] = ",".join(map(str, niche["catalog_ids"]))
        if niche.get("brand_ids"):
            p["brand_ids"] = ",".join(map(str, niche["brand_ids"]))
        if use_price_filter and niche.get("max_price"):
            p["price_to"] = niche["max_price"]
        return p

    def search(self, niche, page=1, use_price_filter=True):
        self._throttle()
        params = self.build_params(niche, page, self.per_page, use_price_filter)
        try:
            data = self._wrapper().search(params)
        except Exception as e:  # noqa: BLE001
            self.reset()
            raise VintedBlocked(str(e)[:300]) from e
        items = data.get("items") or [] if isinstance(data, dict) else (data or [])
        return [i for i in items if isinstance(i, dict) and i.get("id")]

    def description(self, item_id):
        self._throttle()
        try:
            res = self._wrapper().item(str(item_id))
            if isinstance(res, dict):
                return res.get("description") or res.get("og:description") or ""
            return getattr(res, "description", "") or ""
        except Exception as e:  # noqa: BLE001
            log.debug("Descripción no disponible %s: %s", item_id, e)
            return ""

"""Validación con IA gratuita (Groq / Gemini) vía API compatible OpenAI."""
import json
import logging
import re
import httpx

log = logging.getLogger(__name__)

ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
}

SYSTEM = (
    "Eres un experto en reventa de segunda mano en Vinted. Analizas UN anuncio y respondes SOLO con JSON válido, "
    "sin texto extra. Sé conservador: ante la duda marca el riesgo."
)

PROMPT = """Nicho: {niche}
Modelos válidos del nicho (usa exactamente una clave o "unknown"): {models}
Modelo detectado por reglas: {rule_model}

Anuncio:
- Título: {title}
- Marca: {brand}
- Estado declarado: {status}
- Precio: {price} {currency}
- Descripción: {description}

Responde con este JSON:
{{"model": "<clave o unknown>",
  "model_mismatch": <true si el anuncio NO corresponde al modelo detectado por reglas>,
  "is_accessory": <true si es un accesorio, caja vacía, pieza suelta, lote sin el producto principal>,
  "suspected_fake": <true si hay indicios de réplica/falsificación>,
  "has_defects": <true si se mencionan averías, piezas rotas, "pour pièces", "ne fonctionne pas" o defectos graves>,
  "confidence": <0 a 1>,
  "reason": "<máx 15 palabras en español>"}}"""


def _extract_json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("Sin JSON en la respuesta")
    return json.loads(m.group(0))


class LLM:
    def __init__(self, cfg, db):
        self.cfg, self.db = cfg["llm"], db
        self.keys = {"groq": cfg["env"]["groq_key"], "gemini": cfg["env"]["gemini_key"]}
        self.models = {"groq": self.cfg["groq_model"], "gemini": self.cfg["gemini_model"]}
        self.http = httpx.Client(timeout=40)

    @property
    def available(self):
        return bool(self.cfg.get("enabled") and any(self.keys.get(p) for p in self.cfg["provider_order"]))

    def budget_left(self):
        return self.cfg["daily_budget"] - self.db.llm_used_today()

    def _call(self, provider, messages):
        body = {"model": self.models[provider], "messages": messages, "temperature": 0,
                "response_format": {"type": "json_object"}}
        headers = {"Authorization": f"Bearer {self.keys[provider]}"}
        r = self.http.post(ENDPOINTS[provider], json=body, headers=headers)
        if r.status_code == 400 and "response_format" in r.text:
            body.pop("response_format")
            r = self.http.post(ENDPOINTS[provider], json=body, headers=headers)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    def ask(self, messages):
        if not self.available or self.budget_left() <= 0:
            return None
        for p in self.cfg["provider_order"]:
            if not self.keys.get(p):
                continue
            try:
                self.db.llm_inc()
                return _extract_json(self._call(p, messages))
            except Exception as e:  # noqa: BLE001
                log.warning("IA %s falló: %s", p, str(e)[:200])
        return None

    def check_item(self, niche, item, rule_model, description=""):
        cached = self.db.llm_cache_get(niche["name"], item["id"])
        if cached:
            return json.loads(cached)
        prompt = PROMPT.format(
            niche=niche["name"], models=", ".join(m["key"] for m in niche["models"]),
            rule_model=rule_model or "ninguno", title=item["title"], brand=item["brand"],
            status=item["status_raw"], price=item["price"], currency=item["currency"],
            description=(description or "(no disponible)")[:1500])
        verdict = self.ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}])
        if verdict is not None:
            self.db.llm_cache_set(niche["name"], item["id"], json.dumps(verdict, ensure_ascii=False))
        return verdict

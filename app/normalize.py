"""Identificación del modelo por reglas (gratis). La IA solo se usa si esto falla."""
from .parse import norm_text


class Matcher:
    def __init__(self, niche):
        self.aliases = []
        for m in niche.get("models", []):
            for a in m.get("aliases", []) + [m["key"].replace("_", " ")]:
                na = norm_text(a)
                if na:
                    self.aliases.append((na, m["key"]))
        self.aliases.sort(key=lambda x: -len(x[0]))
        self.excludes = [norm_text(w) for w in niche.get("exclude_words", []) if norm_text(w)]
        self.keys = [m["key"] for m in niche.get("models", [])]

    def is_excluded(self, title):
        t = f" {norm_text(title)} "
        return any(f" {w} " in t for w in self.excludes)

    def match(self, title):
        t = f" {norm_text(title)} "
        for alias, key in self.aliases:
            if f" {alias} " in t:
                return key
        return None

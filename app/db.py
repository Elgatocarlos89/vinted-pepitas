import sqlite3
import time
import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  niche TEXT NOT NULL, id INTEGER NOT NULL,
  title TEXT, brand TEXT, size TEXT, status_raw TEXT, cond TEXT,
  price REAL, total_price REAL, currency TEXT, url TEXT, photo TEXT,
  fav INTEGER, seller TEXT, seller_rating REAL,
  model TEXT, model_src TEXT, excluded INTEGER DEFAULT 0,
  first_seen REAL, last_seen REAL, missed INTEGER DEFAULT 0, gone_at REAL,
  flagged TEXT, alerted INTEGER DEFAULT 0, alerted_at REAL, last_margin REAL,
  PRIMARY KEY (niche, id)
);
CREATE INDEX IF NOT EXISTS ix_ref ON listings(niche, model, cond, first_seen);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS llm_usage (day TEXT PRIMARY KEY, n INTEGER);
CREATE TABLE IF NOT EXISTS llm_cache (niche TEXT, id INTEGER, verdict TEXT, PRIMARY KEY (niche, id));
"""

FIELDS = ["title", "brand", "size", "status_raw", "cond", "price", "total_price", "currency",
          "url", "photo", "fav", "seller", "seller_rating", "model", "model_src", "excluded"]


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript(SCHEMA)
        self.c.commit()

    def close(self):
        """Vuelca el WAL al fichero principal (importante para guardar la BD en la caché de GitHub)."""
        self.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.c.commit()
        self.c.close()

    # ---------- meta ----------
    def get_meta(self, key, default=None):
        r = self.c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

    def set_meta(self, key, value):
        self.c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, str(value)))
        self.c.commit()

    # ---------- listings ----------
    def get(self, niche, item_id):
        return self.c.execute("SELECT * FROM listings WHERE niche=? AND id=?", (niche, item_id)).fetchone()

    def upsert(self, niche, it, now=None):
        """Devuelve ('new'|'price_drop'|'seen', fila_anterior)."""
        now = now or time.time()
        prev = self.get(niche, it["id"])
        if prev is None:
            cols = ["niche", "id", *FIELDS, "first_seen", "last_seen"]
            vals = [niche, it["id"], *[it.get(f) for f in FIELDS], now, now]
            self.c.execute(f"INSERT INTO listings({','.join(cols)}) VALUES({','.join('?'*len(cols))})", vals)
            self.c.commit()
            return "new", None
        status = "seen"
        if it.get("price") is not None and prev["price"] is not None and it["price"] < prev["price"] - 0.01:
            status = "price_drop"
        self.c.execute(
            "UPDATE listings SET price=?, total_price=?, fav=?, last_seen=?, missed=0, gone_at=NULL "
            "WHERE niche=? AND id=?",
            (it.get("price"), it.get("total_price"), it.get("fav"), now, niche, it["id"]))
        self.c.commit()
        return status, prev

    def set_fields(self, niche, item_id, **kw):
        sets = ",".join(f"{k}=?" for k in kw)
        self.c.execute(f"UPDATE listings SET {sets} WHERE niche=? AND id=?", (*kw.values(), niche, item_id))
        self.c.commit()

    def mark_missing(self, niche, seen_ids, gone_after, now=None):
        """Tras un rastreo COMPLETO: incrementa 'missed' de los no vistos y marca como desaparecidos."""
        now = now or time.time()
        rows = self.c.execute("SELECT id, missed FROM listings WHERE niche=? AND gone_at IS NULL", (niche,)).fetchall()
        gone = 0
        for r in rows:
            if r["id"] in seen_ids:
                continue
            missed = r["missed"] + 1
            if missed >= gone_after:
                self.c.execute("UPDATE listings SET missed=?, gone_at=? WHERE niche=? AND id=?", (missed, now, niche, r["id"]))
                gone += 1
            else:
                self.c.execute("UPDATE listings SET missed=? WHERE niche=? AND id=?", (missed, niche, r["id"]))
        self.c.commit()
        return gone

    def comparables(self, niche, model, cond, since, exclude_id=None, size=None):
        q = ("SELECT price, gone_at FROM listings WHERE niche=? AND model=? AND cond=? AND first_seen>=? "
             "AND excluded=0 AND flagged IS NULL AND price IS NOT NULL")
        args = [niche, model, cond, since]
        if exclude_id is not None:
            q += " AND id<>?"
            args.append(exclude_id)
        if size:
            q += " AND size=?"
            args.append(size)
        return self.c.execute(q, args).fetchall()

    # ---------- LLM ----------
    def llm_used_today(self):
        r = self.c.execute("SELECT n FROM llm_usage WHERE day=?", (dt.date.today().isoformat(),)).fetchone()
        return r["n"] if r else 0

    def llm_inc(self):
        self.c.execute("INSERT INTO llm_usage(day,n) VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1",
                       (dt.date.today().isoformat(),))
        self.c.commit()

    def llm_cache_get(self, niche, item_id):
        r = self.c.execute("SELECT verdict FROM llm_cache WHERE niche=? AND id=?", (niche, item_id)).fetchone()
        return r["verdict"] if r else None

    def llm_cache_set(self, niche, item_id, verdict):
        self.c.execute("INSERT OR REPLACE INTO llm_cache(niche,id,verdict) VALUES(?,?,?)", (niche, item_id, verdict))
        self.c.commit()

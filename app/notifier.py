"""Alertas: ntfy (sin cuenta), Discord (webhook), Telegram (opcional) o consola en DRY_RUN.
Se envía a TODOS los canales configurados."""
import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
import httpx

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, cfg):
        e = cfg["env"]
        self.dry = e["dry_run"]
        self.tg_token, self.tg_chat = e["telegram_token"], e["telegram_chat"]
        self.ntfy_topic = os.getenv("NTFY_TOPIC", "").strip()
        self.ntfy_server = (os.getenv("NTFY_SERVER", "").strip() or "https://ntfy.sh").rstrip("/")
        self.discord = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        # Email: se reenvía vía ntfy (sin SMTP) o por un SMTP propio si se configura
        self.email_to = os.getenv("NOTIFY_EMAIL", "").strip()
        self.email_mode = (os.getenv("EMAIL_MODE", "").strip() or "digest").lower()  # digest | all | off
        self.smtp = {k: os.getenv(f"SMTP_{k.upper()}", "").strip() for k in ("host", "port", "user", "password", "from")}
        self.http = httpx.Client(timeout=20)
        self.channels = [n for n, ok in (("ntfy", self.ntfy_topic), ("discord", self.discord),
                                         ("telegram", self.tg_token and self.tg_chat)) if ok]
        if self.email_to and self.email_mode != "off" and not (self.smtp["host"] or self.ntfy_topic):
            log.warning("NOTIFY_EMAIL sin NTFY_TOPIC ni SMTP_HOST: no se puede enviar email.")
            self.email_to = ""
        if not self.dry and not self.channels and not self.email_to:
            log.warning("Ningún canal de alertas configurado: solo saldrán en los logs.")
            self.dry = True

    # ------------------------------------------------------------ envío
    def _send(self, title, body, url=None, photo=None, tg_html=None):
        if self.dry:
            log.warning("[ALERTA] %s\n%s\n%s", title, body, url or "")
            return
        for ch in self.channels:
            try:
                getattr(self, f"_{ch}")(title, body, url, photo, tg_html)
            except Exception as ex:  # noqa: BLE001
                log.error("Fallo enviando a %s: %s", ch, str(ex)[:200])

    # ------------------------------------------------------------ email
    def email(self, subject, body):
        if not self.email_to or self.email_mode == "off":
            return False
        if self.dry:
            log.warning("[EMAIL a %s] %s\n%s", self.email_to, subject, body)
            return True
        try:
            if self.smtp["host"]:
                msg = EmailMessage()
                msg["Subject"], msg["To"] = subject, self.email_to
                msg["From"] = self.smtp["from"] or self.smtp["user"]
                msg.set_content(body)
                port = int(self.smtp["port"] or 587)
                if port == 465:
                    srv = smtplib.SMTP_SSL(self.smtp["host"], port, context=ssl.create_default_context(), timeout=30)
                else:
                    srv = smtplib.SMTP(self.smtp["host"], port, timeout=30)
                    srv.starttls(context=ssl.create_default_context())
                with srv:
                    if self.smtp["user"]:
                        srv.login(self.smtp["user"], self.smtp["password"])
                    srv.send_message(msg)
            else:  # reenvío por email de ntfy.sh (límite diario bajo -> usar para el resumen)
                data = {"topic": self.ntfy_topic, "title": subject[:250], "email": self.email_to,
                        "message": body.encode("utf-8")[:3900].decode("utf-8", "ignore"), "tags": ["email"]}
                r = self.http.post(self.ntfy_server + "/", json=data)
                if r.status_code == 429:
                    log.warning("ntfy: límite diario de emails alcanzado")
                    return False
                r.raise_for_status()
            return True
        except Exception as ex:  # noqa: BLE001
            log.error("Fallo enviando email: %s", str(ex)[:200])
            return False

    def digest(self, subject, body):
        """Resumen diario: por email (si está configurado) y un aviso corto por push."""
        sent = self.email(subject, body)
        first = body.split("\n\n")[0]
        self._send(subject, first + ("\n📧 Detalle enviado por email." if sent else ""))

    def _ntfy(self, title, body, url, photo, _):
        data = {"topic": self.ntfy_topic, "title": title[:250], "message": body, "tags": ["moneybag"]}
        if url:
            data["click"] = url
            data["actions"] = [{"action": "view", "label": "Abrir en Vinted", "url": url}]
        if photo:
            data["attach"] = photo
        r = self.http.post(self.ntfy_server + "/", json=data)
        r.raise_for_status()

    def _discord(self, title, body, url, photo, _):
        embed = {"title": title[:256], "description": body[:4000], "color": 0x09B1BA}
        if url:
            embed["url"] = url
        if photo:
            embed["image"] = {"url": photo}
        r = self.http.post(self.discord, json={"username": "Vinted Pepitas", "embeds": [embed]})
        r.raise_for_status()

    def _telegram(self, title, body, url, photo, tg_html):
        msg = tg_html or f"<b>{html.escape(title)}</b>\n{html.escape(body)}"
        api = f"https://api.telegram.org/bot{self.tg_token}"
        if photo:
            r = self.http.post(f"{api}/sendPhoto", data={"chat_id": self.tg_chat, "photo": photo,
                                                          "caption": msg[:1024], "parse_mode": "HTML"})
            if r.status_code == 200:
                return
        r = self.http.post(f"{api}/sendMessage", data={"chat_id": self.tg_chat, "text": msg,
                                                        "parse_mode": "HTML", "disable_web_page_preview": "true"})
        r.raise_for_status()

    # ------------------------------------------------------------ API pública
    def text(self, msg):
        self._send("Vinted Pepitas", msg)

    def deal(self, niche, item, model, ref, ev, verdict):
        cur = "€" if item["currency"] == "EUR" else item["currency"]
        ia = "no verificada"
        if verdict:
            ia = f"OK ({verdict.get('confidence', '?')}) – {verdict.get('reason', '')}"
        title = f"🔥 +{ev['margin']*100:.0f}% · {niche} · {model} · {item['price']:.2f}{cur}"
        rating = f" ★{item['seller_rating']}" if item.get("seller_rating") else ""
        lines = [
            item["title"][:120],
            f"💶 Precio {item['price']:.2f}{cur} → coste total ≈ {ev['cost']:.2f}{cur}",
            f"📊 Ref. P50 {ref['p50']:.2f}{cur} (P25 {ref['p25']:.2f}) · {ref['n']} comparables · {ref['source']}",
            f"📈 Reventa est. {ev['resale']:.2f}{cur} → beneficio ≈ {ev['profit']:.2f}{cur}",
            f"🏷️ {item['status_raw'] or item['cond']} · {item['brand']} {item['size']}".rstrip(),
            f"❤️ {item['fav']}  👤 {item['seller']}{rating}",
            f"🤖 IA: {ia}",
        ]
        body = "\n".join(lines)
        e = html.escape
        tg = f"<b>{e(title)}</b>\n{e(body)}\n<a href=\"{e(item['url'])}\">Abrir en Vinted</a>"
        self._send(title, body, url=item["url"], photo=item.get("photo"), tg_html=tg)
        if self.email_mode == "all":
            self.email(title, f"{body}\n\n{item['url']}")

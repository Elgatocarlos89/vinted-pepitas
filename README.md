# Vinted Pepitas 🔥

Vigila tus nichos en Vinted, construye **su propia base de precios con datos de Vinted**, calcula el
**margen real de reventa** (precio + protección comprador + envío) y te avisa solo de los anuncios con
**≥ 30 % de margen**, validados por una **IA gratuita** (Groq o Gemini).

Alertas: **ntfy** (sin cuenta ni teléfono), **Discord** o **Telegram** — uno o varios.
**Resumen diario por email** (pepitas del día + "casi pepitas" para negociar), sin SMTP.

| | **Modo GitHub (sin PC)** ⭐ | **Modo servidor** |
|---|---|---|
| Dónde | GitHub Actions, 100 % online | Raspberry Pi / PC / VM con Docker |
| Coste | 0 € (repo público) | 0 € |
| Rapidez | Cada ~10 min | Cada 90 s |
| Riesgo | Vinted puede bloquear las IP de GitHub → **pruébalo primero** | Mantener la máquina encendida |

---

# MODO GITHUB (sin PC)

## Paso 1 – Alertas con ntfy (sin cuenta, sin teléfono)
1. Inventa un **nombre de tema** largo y difícil de adivinar, por ejemplo `pepitas-cr-8f3k29xq7m`.
   ⚠️ Quien conozca ese nombre puede leer tus alertas: no uses algo como `vinted`.
2. En el navegador del PC abre **https://ntfy.sh/app**.
3. Pulsa **Subscribe to topic** → escribe tu tema → **Subscribe**.
4. Cuando el navegador pregunte, **permite las notificaciones**.
   (Deja una pestaña abierta o instala la página como app desde el menú del navegador.)
5. Opcional: app **ntfy** en el móvil (Android/iOS), sin cuenta, suscribiéndote al mismo tema.

Alternativa **Discord**: en tu servidor → canal → ⚙️ *Editar canal* → *Integraciones* → *Webhooks* →
*Nuevo webhook* → *Copiar URL del webhook*.

## Paso 1b – Resumen diario por email (opcional, recomendado)
Cada día a las 20:00 (hora de París) recibes un email con: las pepitas enviadas, las **"casi pepitas"**
(margen entre 15 % y 30 %, interesantes si negocias) y las estadísticas del día.

- Se envía **a través de ntfy** (no necesitas SMTP; Proton gratuito no ofrece SMTP).
- Basta con crear el secreto `NOTIFY_EMAIL` con tu dirección (ver paso 4) y tener `NTFY_TOPIC`.
- La primera vez, revisa **Spam** y marca el remitente de ntfy como "No es spam".
- ntfy.sh limita los emails gratuitos a muy pocos al día: por eso el email es **solo el resumen** y las alertas
  instantáneas van por notificación push. (`EMAIL_MODE=all` envía también cada alerta por email, pero agotarás el límite.)

## Paso 2 – Clave de IA gratuita (Groq)
1. https://console.groq.com → regístrate con tu email (ej. tu cuenta Proton) o con GitHub.
2. **API Keys** → **Create API Key** → nombre `pepitas` → **Submit**.
3. Copia la clave `gsk_...` (solo se muestra una vez).
4. Opcional (respaldo): https://aistudio.google.com → **Get API key** → **Create API key** (`AIza...`).

## Paso 3 – Crear el repositorio
1. Cuenta en https://github.com (gratis, solo email: puedes usar tu cuenta Proton).
2. **+ → New repository** → nombre `vinted-pepitas` → **Public** → **Create repository**.
   - Público = minutos ilimitados. Tus claves y nichos **no** se publican (van en *Secrets*); la base de datos va en la caché privada de Actions. Visibles: el código y los logs (en modo discreto).
   - Privado = 2.000 min/mes: cambia el `cron` del workflow a `'7 * * * *'` (1 vez/hora).
3. En el repo vacío: **uploading an existing file** → arrastra **el contenido** de la carpeta `vinted-pepitas` → **Commit changes**.
4. Comprueba que existe `.github/workflows/pepitas.yml`. Si no (carpeta oculta): **Add file → Create new file** → nombre `.github/workflows/pepitas.yml` → pega su contenido → **Commit**.

## Paso 4 – Secretos
**Settings → Secrets and variables → Actions → New repository secret** (Name + Secret → **Add secret**), uno por fila:

| Name | Secret (valor) |
|---|---|
| `NTFY_TOPIC` | tu tema ntfy, ej. `pepitas-cr-8f3k29xq7m` |
| `GROQ_API_KEY` | `gsk_...` |
| `CONFIG_YAML` | **todo** el contenido de `config.example.yaml` adaptado a tus nichos |
| `NOTIFY_EMAIL` | tu email para el resumen diario, ej. tu dirección Proton |
| `GEMINI_API_KEY` | opcional |
| `DISCORD_WEBHOOK_URL` | opcional |
| `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` | opcional |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | opcional: si tienes un SMTP propio, se usa en lugar de ntfy para el email |

Para cambiar nichos: edita el secreto `CONFIG_YAML` (✏️). Comprueba el YAML en yamllint.com si dudas (solo espacios, nunca tabuladores).

## Paso 5 – Permisos
**Settings → Actions → General**:
- *Actions permissions*: **Allow all actions**
- *Workflow permissions*: **Read and write permissions** → **Save**
  (solo para un commit vacío cada ~50 días: GitHub desactiva el cron de repos públicos tras 60 días sin actividad).

## Paso 6 – Probar, en este orden
**Actions** → (si lo pide: *I understand my workflows, enable them*) → **Vinted Pepitas** → **Run workflow** → comando:

1. `test-vinted` → el log muestra "N anuncios recibidos". **Si falla varias veces, Vinted bloquea a GitHub → modo servidor.**
2. `test-alert` → te llega la notificación de prueba (el log muestra `Canales configurados: ['ntfy']`).
3. `test-email` → te llega un email de prueba (mira también en Spam).
4. `test-ia` → el log muestra `{'ok': True}`.
5. `crawl` → construye la base de precios.
6. `stats` / `unmatched` → revisa precios y títulos sin modelo; mejora `CONFIG_YAML` y repite `crawl`.

> En un repo público los logs de estos comandos son visibles: bórralos si quieres (⋯ → *Delete all logs*).

## Paso 7 – Automático
Nada más que hacer: cada 10 min se ejecuta solo, y recibes un resumen diario y un aviso si Vinted bloquea.

Opcional (Settings → Secrets and variables → Actions → pestaña **Variables**):
| Variable | Efecto |
|---|---|
| `LOOP_MINUTES` | Minutos de sondeo en bucle en cada ejecución (ej. `5`). Con moderación: GitHub no permite usar Actions como servicio permanente |
| `LOG_LEVEL` | `INFO` para depurar |
| `DIGEST_HOUR` | Hora del resumen diario (defecto `20`, hora de París) |
| `EMAIL_MODE` | `digest` (defecto), `all` (también cada alerta) u `off` |

Resumen inmediato → comando `digest` · Frecuencia → línea `cron` de `.github/workflows/pepitas.yml` · Empezar de cero → comando `reset-db` · Pausar → Actions → Vinted Pepitas → ⋯ → *Disable workflow*.

---

# MODO SERVIDOR (Docker)

1. Máquina siempre encendida (Raspberry Pi / PC Linux en casa, o VM Oracle Cloud *Always Free* con Ubuntu).
2. `curl -fsSL https://get.docker.com | sh` y `sudo usermod -aG docker $USER` (cierra sesión y vuelve a entrar).
3. Copia la carpeta, luego:
```bash
cp .env.example .env && nano .env                          # NTFY_TOPIC, GROQ_API_KEY...
cp config.example.yaml data/config.yaml && nano data/config.yaml
docker compose build
docker compose run --rm pepitas python -m app test-vinted
docker compose run --rm pepitas python -m app test-alert
docker compose run --rm pepitas python -m app test-ia
docker compose run --rm pepitas python -m app crawl
docker compose run --rm pepitas python -m app stats
docker compose up -d && docker compose logs -f
```
Cambiar config → `docker compose restart` · Actualizar librerías → `docker compose build --no-cache && docker compose up -d`.

---

# Configurar nichos (`CONFIG_YAML` / `data/config.yaml`)

```yaml
niches:
  - name: gameboy                 # nombre corto, sin espacios
    search_text: "game boy"       # lo que escribirías en el buscador de Vinted
    catalog_ids: [3026]           # opcional: de la URL de Vinted (catalog[]=3026)
    max_price: 120
    exclude_words: [coque, housse, "boîte vide"]
    models:                       # cada modelo con precio distinto = su propia key
      - key: gb_color
        aliases: ["game boy color", "gameboy color", "gbc"]
      - key: gba_sp
        aliases: ["game boy advance sp", "gba sp"]
    # min_margin: 0.35            # opcional, sobrescribe el 30 %
```
- Un nicho = búsqueda acotada (idealmente < 2.000 anuncios) para que funcione la detección de "vendidos".
- Los precios se agrupan por modelo y estado: `new`, `used` (muy bueno/bueno), `fair` (satisfactorio).
- Ropa/zapatillas: `key_by_size: true` si la talla cambia el precio.

## Ajustes
| Parámetro | Defecto | Efecto |
|---|---|---|
| `min_margin` | 0.30 | Margen mínimo sobre el coste total |
| `negotiation_discount` | 0.08 | Cuánto bajo el P50 asumes que revenderás |
| `min_comparables` | 8 | Sin estos comparables → no hay alerta |
| `ref_window_days` | 45 | Antigüedad máx. de los comparables |
| `inbound_shipping` | 4.0 € | Envío que pagas al comprar |
| `buyer_protection_*` | 0,70 € + 5 % | Solo si Vinted no da el total. **Compruébalo con un anuncio real** |
| `daily_budget` | 300 | Tope de llamadas IA/día |

**Fórmula:** `margen = (P50 × (1 − descuento) − coste) / coste`, con `coste = precio total con protección + envío`.

## Problemas frecuentes
| Síntoma | Solución |
|---|---|
| `test-vinted` da 0 o error 403/401 | Anti-bot de Vinted. Reintenta más tarde; si persiste en GitHub → modo servidor con IP doméstica |
| No llega el email | Mira en Spam; comprueba `NOTIFY_EMAIL` y que `NTFY_TOPIC` exista; `test-email` puede fallar si se agotó el límite diario de ntfy |
| No llega la notificación ntfy | Revisa que el tema del secreto y el de ntfy.sh/app sean idénticos y que el navegador permita notificaciones |
| Ninguna alerta en días | `stats`: si `n` < 8, sube `ref_window_days` o baja `min_comparables` a 5 |
| Muchas alertas falsas | `unmatched`, separa modelos, añade `exclude_words`, sube `negotiation_discount` |
| "rastreo incompleto" | Nicho demasiado amplio: añade `catalog_ids` / `brand_ids` |
| El cron se paró | Actions → *Enable workflow*; revisa el paso 5 |

## Límites
- Vinted no publica precios de venta: "vendido" = anuncio que desaparece en 2 rastreos seguidos (aproximación).
- Las condiciones de Vinted restringen el acceso automatizado: ritmo moderado, sin compra automática, uso personal.
- Revender con regularidad para obtener beneficio es, en Francia, una actividad a declarar.
- Probado con un Vinted simulado (`python tests/test_logic.py`); la conexión real depende de
  [`vinted_scraper`](https://github.com/Giglium/vinted_scraper).

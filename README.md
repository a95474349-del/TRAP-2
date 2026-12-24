# Bot de señales BingX → Telegram (Reversal Trap)

Analiza todos los futuros perpetuos USDT de BingX al cierre de cada vela y envía a
Telegram señales con **entrada límite, stop loss y take profit** para abrirlas a mano.
No opera por ti y **no necesita API keys de BingX**.

## 1. Crear el bot de Telegram
1. En Telegram, abre **@BotFather**, envía `/newbot` y copia el **token**.
2. Abre tu bot nuevo, pulsa **Iniciar** y escríbele cualquier mensaje.
3. Abre `https://api.telegram.org/bot<TU_TOKEN>/getUpdates` y copia el número de `"chat":{"id":...}`.

## 2. Subir a GitHub
Crea un repositorio y sube el **contenido** de esta carpeta (no el zip), desde la web
("uploading an existing file") o con:

```bash
git init
git add .
git commit -m "Bot de señales"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/TU_REPO.git
git push -u origin main
```

Nunca subas un archivo `.env` con tu token.

## 3. Desplegar en Railway
1. **New Project → Deploy from GitHub repo** y elige el repositorio (detecta el `Dockerfile`).
2. En **Variables** añade `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (el resto es opcional).
3. Pulsa **Deploy**. No necesita dominio ni puerto.
4. Recibirás "🤖 Bot iniciado" y, al terminar, el resumen del primer análisis.

Para tenerlo 24/7 usa el plan Hobby (5 $/mes): el gratuito duerme servicios e incluye muy
poco uso. Si en los logs aparece HTTP 403 o errores de conexión con BingX, cambia la
región del servicio (p. ej. a Europa) en Settings.

## Variables

| Variable | Por defecto | Qué hace |
|---|---|---|
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | Obligatorias |
| `TIMEFRAMES` | `5m` | Una o varias: `5m,15m,30m,1h,2h,4h` |
| `RISK_USDT` | `0` | Calcula la cantidad para perder como máximo esa cifra en el SL (sin comisiones) |
| `MIN_VOLUME_USDT` | `0` | Filtra pares poco líquidos (recomendado: `1000000`) |
| `MIN_RR` | `1.0` | Relación beneficio/riesgo mínima |
| `ENTRY_PULLBACK` | `0.25` | Retroceso de la orden límite desde el cierre hacia el SL (0–0.99) |
| `ORDER_VALID_BARS` | `3` | Velas que mantienes la orden antes de cancelarla |
| `MAX_SIGNALS` | `15` | Máximo de mensajes de señal por análisis |
| `TIMEZONE` | `Europe/Madrid` | Zona horaria de los mensajes |
| `INCLUDE_TRADFI` | `false` | Incluir acciones, forex, materias primas e índices |
| `EXCLUDE_SYMBOLS` | — | Pares a ignorar, p. ej. `ABC-USDT,XYZ-USDT` |
| `ENVELOPE_LEN`, `ENVELOPE_WIDTH`, `TRAP_WINDOW`, `SIGNAL_GAP`, `STOP_MULT` | `55, 4.0, 10, 10, 0.5` | Ajustes del indicador |
| `REQUESTS_PER_SECOND` | `8` | Ritmo de peticiones a BingX (bájalo si los logs avisan de límite) |
| `SCAN_ON_START` | `true` | Analizar la última vela al arrancar |

## Cómo se calcula cada señal
- **Disparo:** la misma lógica de "trap" del indicador, solo con velas cerradas.
- **Entrada límite:** desde el cierre, retrocede un 25 % de la distancia al SL.
- **Stop loss:** mínimo (LONG) o máximo (SHORT) de 2 velas ∓ 0,5 × ATR(100).
- **Take profit:** la línea central (EMA 55) en el momento de la señal; queda fijo.
- Se descartan señales con R:R bajo o cuyo SL/TP ya se haya tocado.

## Las dos estadísticas del mensaje
- **📊 Indicador:** replica el "% WIN PROB" original. Es **optimista**: ignora la vela
  siguiente a la señal, si una vela toca TP y SL la cuenta como ganada y no comprueba
  si tu orden habría entrado.
- **🧪 Orden límite:** simula tu orden en ese par (hasta 1000 velas). Solo cuenta si se
  ejecuta y, ante la duda, da el SL. Resta las comisiones estándar (no el funding).

`+0.20R` significa ganar de media 0,2 veces lo arriesgado por operación; en negativo, la
configuración habría perdido dinero. Con pocas operaciones la cifra no es fiable: mira
sobre todo el **backtest global** del primer análisis.

## En 5 minutos
- Con todas las monedas pueden llegar muchas señales. `MIN_VOLUME_USDT=5000000` deja
  solo los pares líquidos, reduce el ruido y acorta cada análisis.
- Un análisis completo puede tardar más de un minuto; los pares con más volumen van primero.
- La orden vale 3 velas (15 minutos desde el cierre de la señal).
- El backtest solo cubre unos 3,5 días (1000 velas).

## Probar en tu ordenador (sin Telegram)
```bash
pip install -r requirements.txt
DRY_RUN=true MIN_VOLUME_USDT=20000000 python main.py
```
(En PowerShell: `$env:DRY_RUN="true"; python main.py`)

## A tener en cuenta
- El bot no avisa cuando tu orden se ejecuta o toca TP/SL.
- Un reinicio puede repetir las señales de la última vela.
- Para comparar con TradingView usa el gráfico de BingX (p. ej. `BINGX:BTCUSDT.P`).
- No es asesoramiento financiero.

Licencia: ver [LICENSE.md](LICENSE.md) (uso no comercial).

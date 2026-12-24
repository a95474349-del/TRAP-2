"""Bot de señales: futuros perpetuos USDT de BingX -> Telegram."""
import asyncio
import html
import logging
import math
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime

import aiohttp

from bingx import BingX, BingXError
from config import TIMEFRAMES, load_config
from notifier import Telegram
from strategy import already_hit, fees_in_r, find_signals, is_tradeable, limit_result

log = logging.getLogger("bot")

CLOSE_DELAY = 10    # segundos de margen tras el cierre de la vela
MIN_CANDLES = 200   # los pares recién listados no tienen datos suficientes
# Contratos que no son cripto (acciones, forex, materias primas, índices)
TRADFI_NAME = re.compile(r"^NC(SK|FX|CO|SI).+-USDT$")


@dataclass
class Market:
    symbol: str
    price_decimals: int
    qty_decimals: int
    volume: float
    maker_fee: float
    taker_fee: float


async def load_markets(api, cfg):
    contracts = await api.contracts()
    volume = {t["symbol"]: float(t.get("quoteVolume") or 0) for t in await api.tickers()}
    tradfi = set()
    if not cfg.include_tradfi:
        try:
            tradfi = await api.tradfi_symbols()
        except BingXError as exc:
            log.warning("Sin lista TradFi (%s); filtro solo por nombre", exc)

    markets = []
    for contract in contracts:
        symbol = contract["symbol"]
        if (not symbol.endswith("-USDT") or int(contract.get("status", 0)) != 1
                or symbol in cfg.exclude_symbols
                or volume.get(symbol, 0.0) < cfg.min_volume_usdt):
            continue
        if not cfg.include_tradfi and (symbol in tradfi or TRADFI_NAME.match(symbol)):
            continue
        markets.append(Market(symbol, int(contract["pricePrecision"]),
                              int(contract["quantityPrecision"]), volume.get(symbol, 0.0),
                              float(contract.get("makerFeeRate") or 0.0002),
                              float(contract.get("takerFeeRate") or 0.0005)))
    return sorted(markets, key=lambda m: -m.volume)  # los más líquidos primero


async def analyze(api, market, tf, close_ms, params):
    """Devuelve (señales nuevas, resultados del backtest) de un par."""
    candles = await api.klines(market.symbol, tf)
    closed = [c for c in candles if c[0] < close_ms]
    if len(closed) < MIN_CANDLES or closed[-1][0] != close_ms - TIMEFRAMES[tf] * 1000:
        return [], []
    signals = [s for s in find_signals(closed, params) if is_tradeable(s, params)]
    results = [r - fees_in_r(s, r > 0, market.maker_fee, market.taker_fee) for s in signals
               if (r := limit_result(s, closed, params)) is not None]
    forming = candles[len(closed):]
    new = [s for s in signals if s.index == len(closed) - 1
           and not any(already_hit(s, high, low) for _, high, low, _ in forming)]
    return new, results


def describe(results):
    if not results:
        return "sin operaciones"
    wins = sum(r > 0 for r in results)
    return (f"{wins}/{len(results)} ganadas ({wins / len(results):.0%}), "
            f"{sum(results) / len(results):+.2f}R por operación")


def format_signal(market, s, tf, results, cfg):
    is_long = s.side == "LONG"

    def price(value):
        return f"{value:.{market.price_decimals}f}"

    def move(value):
        return f"{(value / s.entry - 1) * 100:+.2f}%"

    expiry_ms = s.time + (1 + cfg.params.valid_bars) * TIMEFRAMES[tf] * 1000
    expiry = datetime.fromtimestamp(expiry_ms / 1000, cfg.tz).strftime("%d/%m %H:%M")
    indicator = (f"{s.ind_wins / s.ind_total:.0%} ({s.ind_wins}/{s.ind_total})"
                 if s.ind_total else "sin historial")
    lines = [
        f"{'🟢' if is_long else '🔴'} <b>{s.side} {market.symbol}</b> · {tf}",
        f"Orden límite de {'COMPRA' if is_long else 'VENTA'}: <code>{price(s.entry)}</code>",
        f"Stop loss: <code>{price(s.sl)}</code> ({move(s.sl)})",
        f"Take profit: <code>{price(s.tp)}</code> ({move(s.tp)})",
        f"R:R 1:{s.rr:.1f} · RSI {s.rsi:.0f}",
    ]
    if cfg.risk_usdt > 0:
        factor = 10 ** market.qty_decimals
        qty = math.floor(cfg.risk_usdt / abs(s.entry - s.sl) * factor) / factor
        if qty > 0:
            lines.append(f"Cantidad: <code>{qty:.{market.qty_decimals}f}</code> "
                         f"{market.symbol.split('-')[0]} (≈{qty * s.entry:.0f} USDT) "
                         f"para arriesgar {cfg.risk_usdt:g} USDT")
    lines += [
        f"⏳ Cancela si no entra antes del {expiry}, o si el precio toca antes el TP",
        f"📊 Indicador (su tramo de RSI): {indicator}",
        f"🧪 Orden límite en este par: {describe(results)}",
    ]
    return "\n".join(lines)


async def scan(api, telegram, cfg, tf, close_ms, sent, announce):
    markets = await load_markets(api, cfg)
    log.info("Analizando %d pares en %s", len(markets), tf)
    semaphore = asyncio.Semaphore(10)

    async def one(market):
        async with semaphore:
            try:
                new, results = await analyze(api, market, tf, close_ms, cfg.params)
                return market, new, results, None
            except Exception as exc:  # un par con error no detiene el resto
                return market, [], [], f"{market.symbol}: {type(exc).__name__} {exc}"

    total, errors, omitted, found = [], [], [], 0
    tasks = [asyncio.create_task(one(m)) for m in markets]
    for task in asyncio.as_completed(tasks):
        market, new, results, error = await task
        total += results
        if error:
            errors.append(error)
        for signal in new:
            key = (market.symbol, tf, signal.side, signal.time)
            if key in sent:
                continue
            found += 1
            if found > cfg.max_signals:
                omitted.append(f"{signal.side} {market.symbol}")
            elif await telegram.send(format_signal(market, signal, tf, results, cfg)):
                sent.add(key)

    if omitted:
        await telegram.send(f"➕ {len(omitted)} señales más en {tf} (límite MAX_SIGNALS): "
                            + ", ".join(omitted[:40]))
    summary = (f"{tf}: {len(markets)} pares, {found} señales, {len(errors)} errores.\n"
               f"Backtest global con orden límite (con comisiones): {describe(total)}")
    log.info(summary.replace("\n", " "))
    if errors:
        log.warning("Ejemplo de error: %s", errors[0])
    if announce:
        await telegram.send("📋 Primer análisis " + summary)
    alert = ("fallos", tf)
    if errors and len(errors) > len(markets) / 2:
        if alert not in sent:
            sent.add(alert)
            await telegram.send(f"⚠️ Fallan la mayoría de pares en {tf}: {html.escape(errors[0][:300])}")
    else:
        sent.discard(alert)


async def run(cfg):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        api = BingX(session, cfg.requests_per_second)
        telegram = Telegram(session, cfg.token, cfg.chat_id, cfg.dry_run)
        if not await telegram.send(f"🤖 Bot iniciado · timeframes: {', '.join(cfg.timeframes)}"):
            raise SystemExit("No se pudo escribir en Telegram: revisa el token y el chat id")

        def last_close(tf):
            seconds = TIMEFRAMES[tf]
            return int((time.time() - CLOSE_DELAY) // seconds) * seconds

        done = {} if cfg.scan_on_start else {tf: last_close(tf) for tf in cfg.timeframes}
        announced, warned, sent = set(), set(), set()
        while True:
            for tf in cfg.timeframes:
                close = last_close(tf)
                if done.get(tf) == close:
                    continue
                try:
                    await scan(api, telegram, cfg, tf, close * 1000, sent, tf not in announced)
                    done[tf] = close
                    announced.add(tf)
                    warned.discard(tf)
                except Exception as exc:
                    log.exception("Falló el análisis %s; reintento en 60 s", tf)
                    if tf not in warned:  # un solo aviso, sin repetirlo cada minuto
                        warned.add(tf)
                        await telegram.send(f"⚠️ Falló el análisis {tf}: "
                                            f"{html.escape(str(exc)[:300])}. Reintento cada minuto.")
                    await asyncio.sleep(60)
            wake = min(done.get(tf, 0) + TIMEFRAMES[tf] + CLOSE_DELAY for tf in cfg.timeframes)
            await asyncio.sleep(max(1.0, wake - time.time()))


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run(load_config()))


if __name__ == "__main__":
    main()

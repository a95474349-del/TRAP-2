"""Cliente mínimo de la API pública de BingX (futuros perpetuos). No usa API keys."""
import asyncio
import logging
import time

import aiohttp

log = logging.getLogger("bingx")

# .pro es el dominio de respaldo oficial, solo para fallos de red
BASE_URLS = ("https://open-api.bingx.com", "https://open-api.bingx.pro")


class BingXError(Exception):
    pass


class BingX:
    def __init__(self, session, requests_per_second=8.0, base_urls=BASE_URLS):
        self.session = session
        self.base_urls = base_urls
        self.interval = 1 / requests_per_second
        self._next_slot = 0.0
        self._blocked_until = {}  # bloqueo temporal por endpoint (error 100410)
        self._lock = asyncio.Lock()

    async def _wait_turn(self, path):
        while (wait := self._blocked_until.get(path, 0) - time.monotonic()) > 0:
            await asyncio.sleep(wait)
        async with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self.interval
        await asyncio.sleep(slot - now)

    async def get(self, path, **params):
        error = "sin respuesta"
        base = 0
        for attempt in range(4):
            await self._wait_turn(path)
            try:
                url = self.base_urls[base % len(self.base_urls)] + path
                async with self.session.get(url, params=params) as response:
                    if response.status in (403, 418):
                        raise BingXError(f"HTTP {response.status}: BingX bloquea esta IP o región")
                    retry_after = response.headers.get("Retry-After")
                    body = await response.json(content_type=None)
                code = body.get("code")
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, AttributeError) as exc:
                error = type(exc).__name__
                base += 1
                await asyncio.sleep(2 ** attempt)
                continue
            if code == 0:
                return body.get("data") or []
            error = f"{code} {body.get('msg', '')}"
            if code == 100410:  # límite superado: BingX bloquea el endpoint unos minutos
                wait = float(retry_after or 300)
                self._blocked_until[path] = time.monotonic() + wait
                log.warning("Límite de peticiones en %s; pausa de %.0f s", path, wait)
            elif code in (100500, 109500):
                await asyncio.sleep(2 ** attempt)
            else:
                break
        raise BingXError(f"{path}: {error}")

    async def contracts(self):
        return await self.get("/openApi/swap/v2/quote/contracts")

    async def tickers(self):
        return await self.get("/openApi/swap/v2/quote/ticker")

    async def tradfi_symbols(self):
        """Acciones, divisas, materias primas e índices (no son criptomonedas)."""
        data = await self.get("/openApi/swap/v1/quote/tradingSchedule")
        return {item["symbol"] for item in data}

    async def klines(self, symbol, interval, limit=1000):
        """Velas ascendentes (apertura_ms, máximo, mínimo, cierre). La última puede estar abierta."""
        rows = await self.get("/openApi/swap/v3/quote/klines",
                              symbol=symbol, interval=interval, limit=limit)
        return sorted((int(r["time"]), float(r["high"]), float(r["low"]), float(r["close"]))
                      for r in rows)

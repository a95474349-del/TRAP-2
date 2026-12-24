"""Envío de mensajes a Telegram."""
import asyncio
import logging

import aiohttp

log = logging.getLogger("telegram")


class Telegram:
    def __init__(self, session, token, chat_id, dry_run=False, base_url="https://api.telegram.org"):
        self.session = session
        self.url = f"{base_url}/bot{token}/sendMessage"
        self.chat_id = chat_id
        self.dry_run = dry_run

    async def send(self, text):
        if self.dry_run:
            print(text + "\n", flush=True)
            return True
        payload = {"chat_id": self.chat_id, "text": text, "parse_mode": "HTML"}
        for attempt in range(4):
            try:
                async with self.session.post(self.url, json=payload) as response:
                    data = await response.json(content_type=None)
                if data.get("ok"):
                    return True
                retry_after = data.get("parameters", {}).get("retry_after")
                if retry_after is None:
                    log.error("Telegram rechazó el mensaje: %s", data.get("description"))
                    return False
                await asyncio.sleep(retry_after + 1)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
                # Solo el tipo de error: el texto completo podría incluir el token
                log.warning("Fallo de red con Telegram: %s", type(exc).__name__)
                await asyncio.sleep(2 ** attempt)
        return False

"""Configuración mediante variables de entorno (ver .env.example)."""
import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from strategy import Params

TIMEFRAMES = {"5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400}


def env(name, default, cast=str):
    value = os.getenv(name, "").strip()
    return cast(value) if value else default


def flag(value):
    return value.lower() in ("1", "true", "yes", "si", "sí")


@dataclass
class Config:
    token: str
    chat_id: str
    timeframes: list
    params: Params
    min_volume_usdt: float
    include_tradfi: bool
    exclude_symbols: set
    risk_usdt: float
    max_signals: int
    requests_per_second: float
    tz: ZoneInfo
    scan_on_start: bool
    dry_run: bool


def load_config():
    dry_run = env("DRY_RUN", False, flag)
    token = env("TELEGRAM_BOT_TOKEN", "")
    chat_id = env("TELEGRAM_CHAT_ID", "")
    if not dry_run and not (token and chat_id):
        raise SystemExit("Faltan las variables TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID")

    timeframes = [t.strip().lower() for t in env("TIMEFRAMES", "5m").split(",") if t.strip()]
    unknown = [t for t in timeframes if t not in TIMEFRAMES]
    if unknown or not timeframes:
        raise SystemExit(f"TIMEFRAMES no válido: {unknown}. Opciones: {', '.join(TIMEFRAMES)}")

    params = Params(
        envelope_len=env("ENVELOPE_LEN", 55, int),
        multiplier=env("ENVELOPE_WIDTH", 4.0, float),
        trap_window=env("TRAP_WINDOW", 10, int),
        signal_gap=env("SIGNAL_GAP", 10, int),
        stop_mult=env("STOP_MULT", 0.5, float),
        entry_pullback=env("ENTRY_PULLBACK", 0.25, float),
        valid_bars=env("ORDER_VALID_BARS", 3, int),
        min_rr=env("MIN_RR", 1.0, float),
    )
    if not 0 <= params.entry_pullback < 1:
        raise SystemExit("ENTRY_PULLBACK debe estar entre 0 y 0.99")

    return Config(
        token=token,
        chat_id=chat_id,
        timeframes=sorted(timeframes, key=TIMEFRAMES.get),
        params=params,
        min_volume_usdt=env("MIN_VOLUME_USDT", 0.0, float),
        include_tradfi=env("INCLUDE_TRADFI", False, flag),
        exclude_symbols={s.strip().upper() for s in env("EXCLUDE_SYMBOLS", "").split(",") if s.strip()},
        risk_usdt=env("RISK_USDT", 0.0, float),
        max_signals=env("MAX_SIGNALS", 15, int),
        requests_per_second=env("REQUESTS_PER_SECOND", 8.0, float),
        tz=ZoneInfo(env("TIMEZONE", "Europe/Madrid")),
        scan_on_start=env("SCAN_ON_START", True, flag),
        dry_run=dry_run,
    )

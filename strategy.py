"""Adaptación a Python de "Reversal Trap Probability Bands [BigBeluga]".

Indicador original en Pine Script © BigBeluga, licencia CC BY-NC-SA 4.0.
Esta adaptación se distribuye con la misma licencia (ver LICENSE.md).

Velas: lista ascendente de tuplas (apertura_ms, máximo, mínimo, cierre).
"""
from dataclasses import dataclass

RSI_LEN = 20
STOP_ATR_LEN = 100


@dataclass
class Params:
    envelope_len: int = 55
    multiplier: float = 4.0
    trap_window: int = 10
    signal_gap: int = 10
    stop_mult: float = 0.5
    entry_pullback: float = 0.25  # 0 = entrada al cierre; 0.5 = a medio camino del SL
    valid_bars: int = 3           # velas durante las que vale la orden límite
    min_rr: float = 1.0


@dataclass
class Signal:
    side: str       # "LONG" o "SHORT"
    index: int
    time: int       # apertura de la vela de señal (ms)
    entry: float
    sl: float
    tp: float
    rsi: float
    ind_wins: int   # estadística del indicador para ese tramo de RSI
    ind_total: int

    @property
    def direction(self):
        return 1 if self.side == "LONG" else -1

    @property
    def rr(self):
        return abs(self.tp - self.entry) / abs(self.entry - self.sl)


def ema(src, length):
    """ta.ema de Pine."""
    alpha = 2 / (length + 1)
    out = [src[0]]
    for value in src[1:]:
        out.append(alpha * value + (1 - alpha) * out[-1])
    return out


def rma(src, length, start=0):
    """ta.rma de Pine (media de Wilder, inicializada con la SMA)."""
    out = [None] * len(src)
    first = start + length - 1
    if first >= len(src):
        return out
    value = out[first] = sum(src[start:first + 1]) / length
    for i in range(first + 1, len(src)):
        value = out[i] = (src[i] + (length - 1) * value) / length
    return out


def true_range(high, low, close):
    return [high[0] - low[0]] + [
        max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
        for i in range(1, len(close))
    ]


def rsi(close, length):
    up = [0.0] + [max(b - a, 0.0) for a, b in zip(close, close[1:])]
    down = [0.0] + [max(a - b, 0.0) for a, b in zip(close, close[1:])]
    return [
        None if u is None else 100.0 if d == 0 else 100 - 100 / (1 + u / d)
        for u, d in zip(rma(up, length, 1), rma(down, length, 1))
    ]


def find_signals(candles, p):
    """Devuelve las señales que mostraría el indicador sobre velas YA CERRADAS."""
    times, high, low, close = map(list, zip(*candles))
    basis = ema(close, p.envelope_len)
    tr = true_range(high, low, close)
    vola = rma(tr, p.envelope_len)
    atr_stop = rma(tr, STOP_ATR_LEN)
    rsi_values = rsi(close, RSI_LEN)

    above = below = 0      # velas seguidas fuera de cada banda (hasta la anterior)
    last_signal = -1000
    active = {1: None, -1: None}                               # (tp, sl, tramo)
    stats = {d: [[0, 0] for _ in range(11)] for d in (1, -1)}  # [ganadas, total]
    signals = []

    for i in range(1, len(close)):
        if vola[i] is None or rsi_values[i] is None:
            continue
        upper = basis[i] + p.multiplier * vola[i]
        lower = basis[i] - p.multiplier * vola[i]
        prev = close[i - 1]

        trap = {
            1: close[i] > lower and below <= p.trap_window
               and ((low[i] < lower and prev > lower) or prev < lower),
            -1: close[i] < upper and above <= p.trap_window
                and ((high[i] > upper and prev < upper) or prev > upper),
        }
        above = above + 1 if high[i] > upper else 0
        below = below + 1 if low[i] < lower else 0

        fired = i - last_signal >= p.signal_gap and (trap[1] or trap[-1])
        if fired:
            last_signal = i
        if atr_stop[i] is None:  # sin ATR(100) no se puede fijar el stop
            continue

        for d in (1, -1):
            if fired and trap[d] and active[d] is None:
                extreme = min(low[i], low[i - 1]) if d == 1 else max(high[i], high[i - 1])
                sl = extreme - d * atr_stop[i] * p.stop_mult
                tp = basis[i]
                bucket = max(0, min(10, int(rsi_values[i] / 10 + 0.5)))
                active[d] = (tp, sl, bucket)
                signals.append(Signal(
                    "LONG" if d == 1 else "SHORT", i, times[i],
                    close[i] - p.entry_pullback * (close[i] - sl),
                    sl, tp, rsi_values[i], *stats[d][bucket],
                ))
            # Seguimiento idéntico al del indicador (alimenta su "% WIN PROB")
            if active[d] and i - last_signal > 1:
                tp, sl, bucket = active[d]
                favour, adverse = (high[i], low[i]) if d == 1 else (low[i], high[i])
                won = d * (favour - tp) >= 0
                if won or d * (adverse - sl) < 0:
                    stats[d][bucket][0] += won
                    stats[d][bucket][1] += 1
                    active[d] = None
    return signals


def is_tradeable(s, p):
    """TP y SL en el lado correcto de la entrada y R:R suficiente."""
    d = s.direction
    return (s.sl > 0 and d * (s.tp - s.entry) > 0 and d * (s.entry - s.sl) > 0
            and s.rr >= p.min_rr)


def limit_result(s, candles, p):
    """Resultado en R de la orden límite (None: no ejecutada o aún abierta).

    Conservador: si una vela deja dudas sobre qué se tocó antes, cuenta el SL.
    """
    d = s.direction
    filled = False
    for j in range(s.index + 1, len(candles)):
        _, high, low, _ = candles[j]
        favour, adverse = (high, low) if d == 1 else (low, high)
        if not filled:
            if j - s.index > p.valid_bars:
                return None
            if d * (adverse - s.entry) <= 0:
                filled = True
                if d * (adverse - s.sl) <= 0:
                    return -1.0
            elif d * (favour - s.tp) >= 0:
                return None  # llegó al TP sin ejecutarse: se cancela
        elif d * (adverse - s.sl) <= 0:
            return -1.0
        elif d * (favour - s.tp) >= 0:
            return s.rr
    return None


def fees_in_r(s, won, maker, taker):
    """Comisiones en R: entrada límite (maker) y salida por TP o SL a mercado (taker)."""
    exit_price = s.tp if won else s.sl
    return (s.entry * maker + exit_price * taker) / abs(s.entry - s.sl)


def already_hit(s, high, low):
    """True si la vela en formación ya tocó el SL o el TP."""
    d = s.direction
    favour, adverse = (high, low) if d == 1 else (low, high)
    return d * (adverse - s.sl) <= 0 or d * (favour - s.tp) >= 0

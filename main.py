#!/usr/bin/env python3
"""xStocks dip-buying scalper for the make.fun Stocks Race 24h.

Four tokenized stocks (NVDAX, QQQX, SPYX, TSLAX) trade on 1-minute bars
against USDC, $1,000 of paper money, long only. The bot runs the same
plain mean-reversion rule on each symbol on its own: it watches the close
against a fast average of past closes and trades in fixed $100 chunks.
It buys one chunk while the close sits clearly below the fast average,
sells one chunk back while the close has climbed back above it, and cuts
one chunk when the close keeps falling far below it. A slow average
guards new buys: none open while the close sits too far under it. A sale
that would leave less than $200 of a symbol behind empties that symbol
instead of leaving a stub too small to trade.

Why dips, not momentum: on 1-minute bars these pools barely move, and a
round trip costs about 32 bps in fees, slippage and impact, so chasing
strength buys the top of a drift that never pays for the trade. Dips
below the average revert toward it often enough to clear that cost,
while the stop keeps a real breakdown from eating the book.

Caps: at most five chunks ($500, half the starting equity) in any one
symbol, at most ten chunks ($1,000) across all four, at most one order
per symbol per batch. Every order is one $100 chunk, sized by value at
the latest close.

Everything is integer math on the raw protocol units, with the scales
read from hello. The bot keeps no clock, opens no files, touches no
network, and reads nothing from the environment, so two runs over the
same bars answer exactly alike.

Protocol: agent-fun/bars-replay/v1, newline-delimited JSON on stdin and
stdout. One reply per batch, echoing its seq.
"""

import json
import sys

# Chunks and sizes, in micro-USDC (quote scale 6).
CHUNK = 100_000_000          # one $100 chunk per order
MAX_PER_SYMBOL = 5           # at most five chunks in one symbol (50% of equity)
MAX_TOTAL = 10               # at most ten chunks across all symbols
MIN_LEFTOVER = 200_000_000   # a sale leaving less of a symbol behind empties it

# Averages, in bars of closes.
FAST_BARS = 90
SLOW_BARS = 180

# Triggers, in basis points against the fast average.
DIP_BPS = -60               # close this far below the fast average: buy a chunk
RISE_BPS = 40               # close this far above it: sell a chunk (reverted)
STOP_BPS = -250             # close this far below it while holding: cut a chunk

# Guard: never open while the close is further than this below the slow average.
SLOW_FLOOR_BPS = -100

# How far the next bar's open may sit from the latest close before the
# replay refuses the order. One-minute moves here are a few bps at most,
# so 300 bps is generous headroom, not a trading signal.
SLIP_BPS = 300


def gap_bps(price, average):
    """How far price sits from average, in basis points."""
    return (price - average) * 10000 // average


def main():
    # Per-symbol state, keyed by symbol, in hello order.
    symbols = []             # symbols, in hello order
    price_scale = {}         # symbol -> price decimals
    qty_scale = {}           # symbol -> quantity decimals
    quote_scale = 6          # USDC decimals, from hello capital
    closes = {}              # symbol -> closes seen so far, oldest first
    chunks = {}              # symbol -> $100 chunks currently held, from fills
    warmup_bars = 0          # hello warmup: no orders before this seq
    cash = 0                 # micro-USDC on hand, from the account in each batch
    counter = 0              # client id counter, so no id is ever reused

    out = sys.stdout
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")

        if kind == "hello":
            quote_scale = int(msg["capital"]["quote_scale"])
            warmup_bars = int(msg.get("warmup_bars", 0))
            for entry in msg["symbols"]:
                name = entry["symbol"]
                symbols.append(name)
                price_scale[name] = int(entry["price_scale"])
                qty_scale[name] = int(entry["qty_scale"])
                closes[name] = []
                chunks[name] = 0
            cash = int(msg["capital"]["quote_units"])
            continue
        if kind == "done":
            break
        if kind != "batch":
            continue

        seq = msg["seq"]
        account = msg["account"]
        cash = int(account["cash_quote_units"])
        held = {name: 0 for name in symbols}
        for pos in account["positions"]:
            if pos["symbol"] in held:
                held[pos["symbol"]] = int(pos["qty"])

        # Fold in the fills this batch reports, so each chunk count tracks
        # what actually filled: a buy adds one chunk, a sale takes one
        # away, and an emptied book resets the count.
        for fill in msg["fills"]:
            if fill["status"] != "filled":
                continue
            name = fill["symbol"]
            if name not in chunks:
                continue
            if fill["side"] == "buy":
                chunks[name] += 1
            elif held[name] == 0:
                chunks[name] = 0
            else:
                chunks[name] -= 1

        # Bars by symbol for this batch.
        bars = {}
        for candidate in msg["bars"]:
            if candidate["symbol"] in closes:
                bars[candidate["symbol"]] = candidate

        orders = []
        cash_left = cash
        total_chunks = sum(chunks.values())
        warming_up = seq < warmup_bars
        for name in symbols:
            bar = bars.get(name)
            if bar is None:
                continue
            close = int(bar["c"])
            closes[name].append(close)

            if warming_up or len(closes[name]) < FAST_BARS:
                continue

            ps = price_scale[name]
            qs = qty_scale[name]
            fast = sum(closes[name][-FAST_BARS:]) // FAST_BARS
            gap = gap_bps(close, fast)

            def worth(qty, price):
                """Micro-USDC value of qty units at price, truncated."""
                return qty * price * 10 ** quote_scale // 10 ** (qs + ps)

            def one_chunk_out():
                """Units of the symbol worth one $100 chunk at the close,
                rounded up so the sale is never a hair under the $100
                minimum notional; the whole book when the tail left
                behind would be too small to trade on its own."""
                qty = -(-CHUNK * 10 ** (qs + ps - quote_scale) // close)
                if qty >= held[name] or worth(held[name], close) - CHUNK < MIN_LEFTOVER:
                    return held[name]
                return qty

            if chunks[name] and gap <= STOP_BPS:
                # Falling knife: cut one chunk.
                counter += 1
                orders.append({
                    "side": "sell",
                    "client_id": "o%d" % counter,
                    "symbol": name,
                    "qty": str(one_chunk_out()),
                    "max_slippage_bps": SLIP_BPS,
                })
            elif chunks[name] and gap >= RISE_BPS:
                # Reverted to the mean: take one chunk off.
                counter += 1
                orders.append({
                    "side": "sell",
                    "client_id": "o%d" % counter,
                    "symbol": name,
                    "qty": str(one_chunk_out()),
                    "max_slippage_bps": SLIP_BPS,
                })
            elif gap <= DIP_BPS and chunks[name] < MAX_PER_SYMBOL \
                    and total_chunks < MAX_TOTAL and cash_left >= CHUNK:
                # Dip below the fast average: buy one chunk, as long
                # as the slow average does not veto the open.
                slow_ok = True
                if len(closes[name]) >= SLOW_BARS:
                    slow = sum(closes[name][-SLOW_BARS:]) // SLOW_BARS
                    slow_ok = gap_bps(close, slow) >= SLOW_FLOOR_BPS
                if slow_ok:
                    counter += 1
                    orders.append({
                        "side": "buy",
                        "client_id": "o%d" % counter,
                        "symbol": name,
                        "notional_quote_units": str(CHUNK),
                        "max_slippage_bps": SLIP_BPS,
                    })
                    cash_left -= CHUNK
                    total_chunks += 1

        out.write(json.dumps(
            {"type": "reply", "seq": seq, "orders": orders},
            separators=(",", ":"),
        ) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

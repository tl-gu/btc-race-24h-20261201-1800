"""BTC 24h scalp race bot: core buy-and-hold plus a small EMA-crossover sleeve.

Strategy (paper money only, long only):
  * Core: spend $900 of the $1,000 start on CBBTC on the first tradable bar
    and hold it to the end of the window. The dev window drifts up, so the
    core captures the drift.
  * Sleeve: the ~$100 cash left after the core buy trades an EMA(5)/EMA(15)
    crossover on 1-minute closes. It buys when the fast EMA crosses above
    the slow one and sells on the cross back, on a 30-bar return below
    -0.30%, or after holding 25 bars. A sell is only sent while the sleeve
    is worth at least $100.50 (the $100 minimum notional plus a margin), so
    the sleeve flips rarely and mostly stays long.
  * The sleeve position is a virtual slice of the single CBBTC holding:
    sleeve_qty = total_qty - core_qty, recomputed from the account every
    bar. Nothing is assumed about fills; the core quantity comes from the
    reported fill of the core buy, matched by the client id the buy carried.
  * No orders during warm-up; a rejected core buy is retried next bar.
  * Deterministic: no clock, no environment, no randomness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
CORE_NOTIONAL = 900_000_000        # $900 in quote units (USDC, 6 decimals)
FAST_N = 5                         # fast EMA length
SLOW_N = 15                        # slow EMA length
MAX_HOLD_BARS = 25                 # sleeve max holding period, bars
GATE_BARS = 30                     # lookback for the exit gate, bars
GATE_RETURN = -0.003               # exit gate: 30-bar return below -0.30%
MIN_SELL_VALUE = 100_500_000      # $100.50: min notional ($100) + margin
MIN_BUY_NOTIONAL = 1_000_000      # $1: smallest buy the replay accepts
MAX_SLIPPAGE_BPS = 100             # 1% max slippage vs latest close


class Bot:
    """Core + sleeve state. All state is rebuilt from the account each bar."""

    def __init__(self):
        self.closes = []           # closes seen, oldest first
        self.ema_fast = None
        self.ema_slow = None
        self.prev_fast = None
        self.prev_slow = None
        self.core_qty = 0          # qty filled by the core buy (0 until filled)
        self.core_bought = False
        self.core_sent = False     # core buy sent, fill not yet seen
        self.core_client_id = None
        self.core_attempts = 0     # fresh client id per core attempt
        self.sleeve_held_bars = 0  # bars the sleeve has been held

    def _update_emas(self, close):
        """Fold one close into both EMAs, keeping the previous values."""
        self.prev_fast = self.ema_fast
        self.prev_slow = self.ema_slow
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
        else:
            alpha_fast = 2.0 / (FAST_N + 1)
            alpha_slow = 2.0 / (SLOW_N + 1)
            self.ema_fast = alpha_fast * close + (1.0 - alpha_fast) * self.ema_fast
            self.ema_slow = alpha_slow * close + (1.0 - alpha_slow) * self.ema_slow
        self.closes.append(close)

    def _note_fills(self, batch):
        """Learn the core buy's filled qty from the batch's fills."""
        for fill in batch.get("fills", []):
            if fill.get("client_id") != self.core_client_id:
                continue
            if fill.get("status") == "filled":
                self.core_qty = int(fill["qty"])
                self.core_bought = True
                self.core_sent = False
            elif fill.get("status") == "rejected":
                self.core_sent = False

    def _thirty_bar_return(self):
        """Return over the last GATE_BARS bars, or None without enough bars."""
        if len(self.closes) <= GATE_BARS:
            return None
        old = self.closes[-GATE_BARS - 1]
        return (self.closes[-1] - old) / old

    def on_batch(self, state, batch):
        """Decide this bar's orders. Returns a list of order dicts."""
        close = state.close(SYMBOL)
        if close is None:
            return []
        self._note_fills(batch)
        self._update_emas(close)
        if state.warming_up:
            return []

        holding = state.positions.get(SYMBOL)
        total_qty = holding.qty if holding else 0

        # Core: buy $900 on the first tradable bar; retry if rejected.
        if not self.core_bought and not self.core_sent:
            if state.cash >= CORE_NOTIONAL:
                self.core_attempts += 1
                self.core_client_id = "core-buy-%d" % self.core_attempts
                self.core_sent = True
                return [{"side": "buy", "symbol": SYMBOL,
                         "client_id": self.core_client_id,
                         "notional_quote_units": CORE_NOTIONAL,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        # No sleeve trades until the core has filled.
        if not self.core_bought:
            return []

        sleeve_qty = total_qty - self.core_qty
        if sleeve_qty < 0:
            sleeve_qty = 0
        sleeve_in = sleeve_qty > 0

        crossed_up = (self.prev_fast is not None and self.prev_slow is not None
                      and self.prev_fast <= self.prev_slow
                      and self.ema_fast > self.ema_slow)
        crossed_down = (self.prev_fast is not None and self.prev_slow is not None
                        and self.prev_fast >= self.prev_slow
                        and self.ema_fast < self.ema_slow)

        if sleeve_in:
            self.sleeve_held_bars += 1
            gate = self._thirty_bar_return()
            want_out = (crossed_down
                        or (gate is not None and gate < GATE_RETURN)
                        or self.sleeve_held_bars >= MAX_HOLD_BARS)
            if want_out:
                value = state.value(SYMBOL, sleeve_qty)
                if value >= MIN_SELL_VALUE:
                    self.sleeve_held_bars = 0
                    return [{"side": "sell", "symbol": SYMBOL,
                             "qty": sleeve_qty,
                             "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        # Sleeve flat: buy the whole remaining cash on a cross up.
        if crossed_up and state.cash >= MIN_BUY_NOTIONAL:
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": state.cash,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []


BOT = Bot()


def on_batch(state, batch):
    return BOT.on_batch(state, batch)


makefun_bars.run(on_batch)

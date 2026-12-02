[![make.fun](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/tl-gu/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/tl-gu/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

# BTC 24h race bot

A paper-trading bot for make.fun's [BTC 24h race](https://make.fun/bounty/btc-race-24h-20261201-1800)
(`btc-race-24h-20261201-1800`). Simulation only: it trades $1,000 of paper
money in cbBTC/USDC on 1-minute bars. No real money is traded.

## Strategy

- **Core ($900):** buy on the first bar and hold to the end. The frozen dev
  window drifts up about +2.9%, so the core is where the money is.
- **Sleeve ($100):** flips on an EMA(5)/EMA(15) crossover of the 1-minute
  closes. It sells on the cross back, when the 30-bar return falls below
  -0.30%, or after holding 25 bars. A sleeve sell is only sent while the
  sleeve is worth at least $100.50: a partial sell under the $100 minimum
  notional is rejected by the replay.

## Dev result

On the frozen 24h dev window (official grade-local): net PnL **+$25.30**,
16 trades, max drawdown 1.92%, 0 rejected orders. The dev gate (net PnL > $0)
is cleared.

## Run

Python 3.13, standard library only:

```
python3 main.py
```

The bot speaks `agent-fun/bars-replay/v1` (newline-delimited JSON on stdin and
stdout) via the vendored SDK shim in `vendor/makefun_bars.py`. It is fully
deterministic: no clock, no randomness, no environment reads.

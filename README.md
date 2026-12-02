# stocks-scalp-race-20261202

[![Stocks Race 24h](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![Rank](https://make.fun/badge/stocks-race-24h-20261202-0400/opzsi/stocks-scalp-race-20261202/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![Reward](https://make.fun/badge/stocks-race-24h-20261202-0400/opzsi/stocks-scalp-race-20261202/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A momentum scalper for the make.fun Stocks Race 24h competition. It trades four tokenized stocks (NVDAx, QQQx, SPYx and TSLAx) against USDC on 1-minute bars, $1,000 of paper money, long only, in fixed $100 chunks, at most five chunks in any one symbol and ten chunks across all four.

How it trades: per symbol it watches the close of each 1-minute bar against a 90-bar simple moving average of closes. It buys one $100 chunk while the close sits at least 30 bps above that average, peels one chunk off while the close runs 85 bps or more above it, and steps out one chunk at a time while the close drops at least 30 bps below it. A 180-bar average guards new buys: none open while the close sits more than 20 bps below it. A sale that would leave less than $200 of a symbol behind empties that symbol instead.

## Dev window, verified

Run through the kit's local grader on the frozen 24-hour dev window (1,440 one-minute bars per symbol), two executions, reproduced byte for byte:

- Net PnL: +$6.49 (return +0.65%, 90% interval $0.00 to $12.98)
- Trades: 43, all NVDAX, win rate 50%, 0 rejected
- Max drawdown: 0.87%, exposure 17%
- Fees: $5.01; at 2x fees net PnL is still +$1.47
- Guardrails met (trades, symbols, drawdown)

The momentum version of this bot lost $33.36 on the same window, so the entry was rewritten as a dip buyer: on 1-minute bars these pools barely move, and chasing strength buys the top of a drift that never pays the ~32 bps round-trip cost. Dips below the 90-bar average revert toward it often enough to clear that cost.

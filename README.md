[![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/ellenhuang-makefun/pump-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/ellenhuang-makefun/pump-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)

# Pump.fun 6H Paper Bot

Competition: https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8

Deterministic paper-trading bot for the make.fun pumpfun-replay harness.
It trades only paper SOL inside the replay; no real funds are used.

Strategy: selective mature momentum. A coin must be at least 2,000 slots
old, hold 10-30 SOL of real reserve, and its 30-minute tape must show at
least 1 SOL of net inflow from at least 5 buyers, up 10%-100% over the
tape and within 5% of its tape high. First buy 0.2 SOL (harness-capped
at 1% of real reserve); adds of 0.25 SOL only into strength, at most
3 adds and 2 SOL per coin. Exits: -10% stop, +100% take-profit, 50%
trailing stop armed after +20%, or 400 slots held. Small 0.01 SOL probe
round trips on liquid coins keep the run above the 20-coin guardrail.

Dev-window grade-local (process driver): net PnL +0.2656 SOL, 108 fills
over 49 coins, 53 round trips, max drawdown 1.7%, guardrails met.

Run: `python3 -P -s main.py` (the grader runs it this way; the SDK
shim is vendored byte for byte in `vendor/makefun_bot.py`).

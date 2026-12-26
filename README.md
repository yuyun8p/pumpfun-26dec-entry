# pumpfun-26dec-entry

[![make.fun · u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)
[![rank](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/yuyun8p/pumpfun-26dec-entry/rank.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)
[![reward](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/yuyun8p/pumpfun-26dec-entry/reward.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)


A paper-only pump.fun replay bot for the make.fun "Pump.fun 6H Paper Sprint": it speaks the agent-fun/replay/v2 protocol on stdin/stdout against frozen chain data and paper capital — no network, no wallet, no real funds. It buys young coins only after at least ten distinct buyers have pushed real SOL into the curve with buy flow dominating sells and the price up off its creation level but not vertical, in small 0.05 SOL tickets inside the size cap, and exits mechanically on take-profit, a trailing stop, stop-loss, flow reversal or a time stop, rotating across enough coins to meet the round-trip guardrail.

## Run

The grader runs it as `python3 -P -s main.py` and feeds it hello/batch/done JSON lines; it answers one reply line per batch. Locally, with the competition kit:

```bash
node cli/makefun.mjs grade-local --kit . --bot <this repo> --driver process --worktree
```

"""Paper-only pump.fun replay bot (agent-fun/replay/v2), single file, stdlib only.

Strategy: flow-confirmed young-coin momentum with mechanical exits.
A coin becomes buyable only after several distinct buyers have pushed real
SOL into its curve and the price has risen off its creation level without
going vertical. Positions are small tickets (well inside the size cap),
rotated across many coins so the 20-coin round-trip guardrail is met by
ordinary turnover, and every exit is rule-based: take-profit, trailing stop
after a real run, hard stop-loss, flow reversal, or a time stop. Nothing
here touches a network, a wallet, or real funds: the harness replays frozen
chain data against paper capital and this program only answers its batches.
"""

import json
import sys
from collections import deque

SOL = 1_000_000_000
TICKET = 50_000_000           # 0.05 paper SOL per entry, before the size cap
MIN_TICKET = 20_000_000       # never bother below 0.02 SOL (fees eat it)
FLOW_SLOTS = 300              # ~2 minutes of flow
MIN_REAL = 12 * SOL           # curve must already hold real SOL
MAX_REAL = 60 * SOL           # stay off near-graduation curves
MIN_BUYERS = 10               # distinct buyers inside the flow window
MIN_BUY_FLOW = 4_000_000_000  # 4 SOL of buys inside the window
BUY_DOMINANCE = 4.0           # buy SOL must be >= 4x sell SOL in window
MIN_RISE = 1.20               # price >= 20% above creation price
MAX_RISE = 2.0                # ...but not already vertical
MAX_AGE = 4500                # only young coins (~30 minutes)
TAKE_PROFIT = 1.18
TRAIL_ARM = 1.10              # trailing stop arms after +10%
TRAIL_GIVEBACK = 0.92         # sell if price falls to 92% of peak once armed
STOP_LOSS = 0.90
TIME_STOP = 450               # ~3 minutes: leave if not working
TIME_STOP_MIN = 1.08
HARD_HOLD = 3000              # ~20 minutes maximum hold
MAX_ENTRIES_PER_MINT = 1
COOLDOWN = 600                # slots before re-entering the same mint
SLIPPAGE_BPS = 2500


class Coin:
    __slots__ = ("born", "base_price", "price", "real", "complete", "flow",
                 "entries", "last_exit", "peak", "bought_slot")

    def __init__(self, slot, price, real):
        self.born = slot
        self.base_price = price
        self.price = price
        self.real = real
        self.complete = False
        self.flow = deque()
        self.entries = 0
        self.last_exit = -10**9
        self.peak = price
        self.bought_slot = slot


def reserves(e):
    vq = int(e.get("virtual_quote_reserves") or e.get("virtual_sol_reserves") or 0)
    vt = int(e.get("virtual_token_reserves") or 0)
    rq = int(e.get("real_quote_reserves") or e.get("real_sol_reserves") or 0)
    return vq, vt, rq


def main():
    coins = {}
    positions = {}       # mint -> (token_amount, cost_lamports)
    pending = {}         # client_id -> (side, mint)
    cash = 0
    caps = {"max_open_positions": 5, "max_order_bps_of_real_reserve": 100,
            "max_orders_per_batch": 16}
    tx_fee = 105_000
    seq_counter = 0
    out = sys.stdout

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            cash = int(msg["capital"]["lamports"])
            caps.update(msg.get("caps") or {})
            fees = msg.get("fees") or {}
            tx_fee = int(fees.get("base_fee_lamports") or 5000) + \
                int(fees.get("priority_fee_lamports") or 100000)
            continue
        if kind == "done":
            break
        if kind != "batch":
            continue

        slot = msg["slot"]
        for f in msg.get("fills") or []:
            pending.pop(f["client_id"], None)
        account = msg.get("account") or {}
        cash = int(account.get("cash_lamports") or cash)
        positions = {}
        for p in account.get("positions") or []:
            tokens = int(p["token_amount"])
            if tokens > 0:
                positions[p["mint"]] = (tokens, int(p["cost_lamports"]))

        touched = []
        for m in msg.get("marks") or []:
            mint = m["mint"]
            vq, vt, rq = reserves(m)
            c = coins.get(mint)
            if c is None:
                if vt:
                    coins[mint] = Coin(m["slot"], vq / vt, rq)
                continue
            if vt:
                c.price = vq / vt
            c.real = rq
        for e in msg.get("events") or []:
            mint = e["mint"]
            kind_e = e.get("event")
            vq, vt, rq = reserves(e)
            price = vq / vt if vt else 0.0
            c = coins.get(mint)
            if c is None:
                c = Coin(e.get("slot", slot), price, rq)
                coins[mint] = c
            if price:
                c.price = price
                if not c.base_price:
                    c.base_price = price
            c.real = rq
            if kind_e == "CreateEvent":
                c.born = e.get("slot", slot)
                if price:
                    c.base_price = price
            elif kind_e == "TradeEvent":
                amount = int(e.get("sol_amount") or 0)
                signed = amount if e.get("is_buy") else -amount
                c.flow.append((slot, signed, e.get("user") or ""))
                touched.append(mint)
            elif kind_e == "CompleteEvent":
                c.complete = True

        orders = []
        max_orders = caps["max_orders_per_batch"]

        def send(side, mint, amount_key, amount):
            nonlocal seq_counter
            seq_counter += 1
            cid = "d%d" % seq_counter
            orders.append({"side": side, "client_id": cid, "mint": mint,
                           amount_key: str(amount),
                           "max_slippage_bps": SLIPPAGE_BPS})
            pending[cid] = (side, mint)

        # --- exits first: they free slots and lock in round trips ---
        selling = {mint for side, mint in pending.values() if side == "sell"}
        for mint, (tokens, cost) in list(positions.items()):
            if len(orders) >= max_orders or mint in selling:
                continue
            c = coins.get(mint)
            if c is None or not c.price or not cost:
                continue
            if c.price > c.peak:
                c.peak = c.price
            value_ratio = tokens * c.price / cost
            peak_ratio = tokens * c.peak / cost
            held = slot - c.bought_slot
            while c.flow and c.flow[0][0] < slot - FLOW_SLOTS:
                c.flow.popleft()
            sell_flow = -sum(s for _, s, _ in c.flow if s < 0)
            buy_flow = sum(s for _, s, _ in c.flow if s > 0)
            reversal = sell_flow > 2 * max(buy_flow, 1) and value_ratio < peak_ratio * 0.9
            if (value_ratio >= TAKE_PROFIT
                    or value_ratio <= STOP_LOSS
                    or (peak_ratio >= TRAIL_ARM and value_ratio <= peak_ratio * TRAIL_GIVEBACK)
                    or reversal
                    or (held >= TIME_STOP and value_ratio < TIME_STOP_MIN)
                    or held >= HARD_HOLD):
                send("sell", mint, "token_amount", tokens)
                c.last_exit = slot
                c.peak = c.price

        # --- entries: score only coins touched this batch ---
        committed = set(positions) | {m for s, m in pending.values() if s == "buy"}
        free_slots = caps["max_open_positions"] - len(committed)
        pending_buys = sum(1 for s, _ in pending.values() if s == "buy")
        free_cash = cash - pending_buys * (TICKET + tx_fee)
        candidates = []
        seen = set()
        for mint in touched:
            if mint in seen or mint in committed:
                continue
            seen.add(mint)
            c = coins[mint]
            if (c.complete or not c.price or not c.base_price
                    or c.entries >= MAX_ENTRIES_PER_MINT
                    or slot - c.last_exit < COOLDOWN
                    or slot - c.born > MAX_AGE
                    or not (MIN_REAL <= c.real <= MAX_REAL)):
                continue
            rise = c.price / c.base_price
            if not (MIN_RISE <= rise <= MAX_RISE):
                continue
            while c.flow and c.flow[0][0] < slot - FLOW_SLOTS:
                c.flow.popleft()
            buy_flow = sum(s for _, s, _ in c.flow if s > 0)
            sell_flow = -sum(s for _, s, _ in c.flow if s < 0)
            buyers = {u for _, s, u in c.flow if s > 0}
            if (buy_flow < MIN_BUY_FLOW or len(buyers) < MIN_BUYERS
                    or buy_flow < BUY_DOMINANCE * max(sell_flow, 1)):
                continue
            cap = c.real * caps["max_order_bps_of_real_reserve"] // 10000
            amount = min(TICKET, cap * 9 // 10)
            if amount < MIN_TICKET:
                continue
            score = buy_flow / max(sell_flow, SOL // 10) * len(buyers)
            candidates.append((score, mint, amount))
        candidates.sort(key=lambda x: (-x[0], x[1]))
        for _, mint, amount in candidates:
            if free_slots <= 0 or len(orders) >= max_orders:
                break
            if free_cash < amount + tx_fee:
                break
            send("buy", mint, "quote_lamports", amount)
            c = coins[mint]
            c.entries += 1
            c.bought_slot = slot
            c.peak = c.price
            free_slots -= 1
            free_cash -= amount + tx_fee

        # prune stale coins so a 24h replay stays light
        if slot % 5000 < 2 and len(coins) > 4000:
            for mint in [m for m, c in coins.items()
                         if m not in positions and slot - c.born > 30000]:
                del coins[mint]

        out.write(json.dumps({"type": "reply", "seq": msg["seq"],
                              "orders": orders}, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

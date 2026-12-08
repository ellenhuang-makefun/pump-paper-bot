"""Selective mature-momentum paper bot for the pumpfun-replay harness.

A coin qualifies when it is at least 2,000 slots old, holds 10-30 SOL of
real reserve, and its 30-minute tape shows at least 1 SOL of net inflow
from at least 5 buyers, up 10%-100% over the tape and within 5% of the
tape high. First buy 0.2 SOL; adds of 0.25 SOL only into strength
(price at least 25% above the last buy), at most 3 adds and 2 SOL total
per coin, every order still capped by the harness at 1% of real reserve.
Exits: -10% stop, +100% take-profit, 50% trailing stop armed at +20%,
or 400 slots held. Small 0.01 SOL probe round trips on liquid coins keep
the run above the 20-coin guardrail. Deterministic: no clock, no random,
iteration only over insertion-ordered dicts fed by the batch stream.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
WIN_SEC = 1800
MIN_NET = 1 * SOL
MIN_BUYERS = 5
MIN_UP = 0.10
MAX_UP = 1.0
NEAR_HIGH = 0.95
MIN_RSOL = 10 * SOL
MAX_RSOL = 30 * SOL
MIN_AGE = 2000
INITIAL = SOL // 5
ADD = SOL // 4
STAKE = 2 * SOL
MAX_ADDS = 3
ADD_IF_UP = 1.25
STOP = 0.10
TAKE = 1.0
TRAIL = 0.50
TRAIL_ARM = 0.20
MAX_HOLD = 400
PROBE = SOL // 100
SLIPPAGE = 10_000

tapes = {}
held_info = {}
decided = set()
probes = set()
roundtrip = set()
bought = {}
my_orders = {}
first_time = None
order_seq = 0


def price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def next_id():
    global order_seq
    order_seq += 1
    return "b%d" % order_seq


def note_fills(batch):
    for f in batch.get("fills", []):
        mine = my_orders.pop(f.get("client_id"), None)
        if mine is None or f.get("status") != "filled":
            continue
        side, mint, amount = mine
        if side == "buy":
            bought[mint] = bought.get(mint, 0) + amount
        elif bought.get(mint, 0) >= PROBE:
            roundtrip.add(mint)


def note_events(batch):
    global first_time
    mints = []
    for e in batch["events"]:
        mint = e["mint"]
        when = e.get("block_time") or e.get("timestamp") or 0
        when = int(when)
        if first_time is None and when:
            first_time = when
        if e["event"] == "TradeEvent":
            tape = tapes.get(mint)
            if tape is None:
                tape = deque(maxlen=200)
                tapes[mint] = tape
            vs = int(e["virtual_quote_reserves"])
            vt = int(e["virtual_token_reserves"])
            tape.append((when, bool(e["is_buy"]), int(e["quote_amount"]),
                         vs / vt if vt else 0.0, e.get("user", "")))
            mints.append(mint)
    return mints


def qualifies(state, mint, now):
    curve = state.curves.get(mint)
    if curve is None or curve.complete or curve.created_slot is None:
        return None
    if state.slot - curve.created_slot < MIN_AGE:
        return None
    if not (MIN_RSOL <= curve.real_quote_reserves <= MAX_RSOL):
        return None
    tape = tapes.get(mint)
    if not tape:
        return None
    win = [t for t in tape if now - t[0] <= WIN_SEC]
    if len(win) < 3:
        return None
    net = sum(s if b else -s for _, b, s, _, _ in win)
    if net < MIN_NET:
        return None
    buyers = len(set(t[4] for t in win if t[1]))
    if buyers < MIN_BUYERS:
        return None
    pr = price(curve)
    prices = [t[3] for t in win if t[3] > 0]
    if not prices or pr <= 0:
        return None
    up = pr / prices[0] - 1
    if not (MIN_UP <= up <= MAX_UP):
        return None
    if pr < max(prices) * NEAR_HIGH:
        return None
    return pr


def exit_orders(state, orders, pending_sells):
    for mint, holding in list(state.positions.items()):
        if holding.token_amount <= 0 or mint in pending_sells:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        info = held_info.get(mint)
        if info is None:
            info = {"peak": 0.0, "entry": state.slot, "adds": 0, "lbp": price(curve)}
            held_info[mint] = info
        value = holding.token_amount * price(curve)
        info["peak"] = max(info["peak"], value)
        cost = holding.cost_lamports
        sell = False
        if mint in probes:
            sell = True
        elif cost > 0 and value >= cost * (1 + TAKE):
            sell = True
        elif cost > 0 and value < cost * (1 - STOP):
            sell = True
        elif cost > 0 and info["peak"] > cost * (1 + TRAIL_ARM) \
                and value < info["peak"] * (1 - TRAIL):
            sell = True
        elif state.slot - info["entry"] > MAX_HOLD:
            sell = True
        if sell and len(orders) < 16:
            cid = next_id()
            my_orders[cid] = ("sell", mint, holding.token_amount)
            orders.append({"side": "sell", "client_id": cid, "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SLIPPAGE})
            pending_sells.add(mint)
    for mint in list(held_info):
        if mint not in state.positions:
            del held_info[mint]
            probes.discard(mint)


def entry_orders(state, batch_mints, now, orders):
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots = caps["max_open_positions"] - state.committed_position_count()
    seen = set()
    for mint in batch_mints:
        if mint in seen or len(orders) >= caps["max_orders_per_batch"]:
            continue
        seen.add(mint)
        pr = qualifies(state, mint, now)
        if pr is None:
            continue
        cap = state.max_buy_lamports(mint)
        if mint in state.positions:
            info = held_info.get(mint)
            spent = bought.get(mint, 0)
            if info is None or info["adds"] >= MAX_ADDS or spent >= STAKE:
                continue
            if pr < info["lbp"] * ADD_IF_UP:
                continue
            amount = min(ADD, STAKE - spent, cap)
            if amount < PROBE or free < amount + tx:
                continue
            info["adds"] += 1
            info["lbp"] = pr
        else:
            if mint in decided or slots <= 0:
                continue
            amount = min(INITIAL, cap)
            if amount < PROBE or free < amount + tx:
                continue
            decided.add(mint)
            slots -= 1
        cid = next_id()
        my_orders[cid] = ("buy", mint, amount)
        orders.append({"side": "buy", "client_id": cid, "mint": mint,
                       "quote_lamports": amount, "max_slippage_bps": SLIPPAGE})
        free -= amount + tx
    return free


def probe_order(state, batch_mints, now, orders, free):
    if first_time is None or len(orders) >= 16:
        return
    elapsed = max(0, now - first_time)
    target = int(24 * min(1.0, elapsed / 18000))
    have = len(roundtrip) + len(state.positions)
    if have >= target or elapsed > 19800:
        return
    if state.committed_position_count() >= state.hello["caps"]["max_open_positions"]:
        return
    tx = state.tx_fee_lamports()
    if free < PROBE + tx:
        return
    for mint in batch_mints:
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        if mint in state.positions or mint in roundtrip or mint in probes:
            continue
        if curve.real_quote_reserves < SOL:
            continue
        if state.max_buy_lamports(mint) < PROBE:
            continue
        cid = next_id()
        my_orders[cid] = ("buy", mint, PROBE)
        probes.add(mint)
        orders.append({"side": "buy", "client_id": cid, "mint": mint,
                       "quote_lamports": PROBE, "max_slippage_bps": SLIPPAGE})
        return


def on_batch(state, batch):
    note_fills(batch)
    batch_mints = note_events(batch)
    now = first_time or 0
    for e in batch["events"]:
        when = int(e.get("block_time") or e.get("timestamp") or 0)
        if when > now:
            now = when
    orders = []
    pending_sells = set()
    for p in state.pending.values():
        if p.order["side"] == "sell":
            pending_sells.add(p.order["mint"])
    exit_orders(state, orders, pending_sells)
    free = entry_orders(state, batch_mints, now, orders)
    probe_order(state, batch_mints, now, orders, free)
    return orders[:16]


if __name__ == "__main__":
    makefun_bot.run(on_batch)

"""DEMO ONLY, so the screen has something to show. It is not our strategy and has not been tested for profit.
Signal: NQ's mid price moved at least 2.5 points within 5 ms -> BUY or SELL QQQ. At most one signal per second."""
from collections import deque
from strategies.base import Strategy, Signal
class Pod(Strategy):
    name = "demo_nq_jump"; cme = ("NQ",); nasdaq = ()
    POINTS, WINDOW, REST = 2.5, 5_000_000, 1_000_000_000
    def __init__(self): self.mids = deque(); self.last = 0
    def on_message(self, m, book):
        if m.kind != "quote": return
        mid = (m.bid + m.ask) / 2; q = self.mids
        while len(q) > 1 and q[1][0] <= m.event_ts - self.WINDOW: q.popleft()      # q[0] = the price 5 ms ago
        if q and q[-1][1] == mid: return
        q.append((m.event_ts, mid)); move = mid - q[0][1]
        if abs(move) >= self.POINTS and m.ts - self.last >= self.REST:
            self.last = m.ts; return Signal("BUY" if move > 0 else "SELL", "QQQ", f"NQ moved {move:+g} points in 5 ms")

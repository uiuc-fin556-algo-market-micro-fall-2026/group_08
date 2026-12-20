"""What a pod strategy looks like. Copy demo_nq_jump.py, change on_message, run run_strategy.py."""
from collections import namedtuple
# ts: when a trader in New Jersey sees the message (ns). event_ts: when it happened at the exchange (ns).
# venue: "CME", "NASDAQ", "IEX".  kind: "quote" or "trade".  side on a trade: +1 buyer hit the ask, -1 seller hit the bid, 0 unknown or hidden.
Message = namedtuple("Message", "ts event_ts venue symbol kind bid bid_size ask ask_size price size side")
Signal  = namedtuple("Signal", "side symbol note")            # side: "BUY", "SELL" or "EXIT"
class Strategy:
    name = "unnamed"
    cme = ("NQ",)                                             # any of "NQ", "ES"
    nasdaq = ("QQQ",)                                         # any of our 148 symbols
    iex = ()
    def on_message(self, m, book):
        """Called for every message in the order it reaches New Jersey. book[(venue, symbol)] is the latest quote Message.
        Return a Signal, or None."""
        return None

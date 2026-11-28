"""Deterministic market-data integrity tests; no real orders or network."""
import copy
import unittest
from trading_pro import BOTS, HOUR_MS, validate_market_snapshot

NOW = 20000 * HOUR_MS + 12345
LAST = 19999 * HOUR_MS


def snapshot():
    bars = [
        {"time": LAST - (119-i)*HOUR_MS, "open": 100.0,
         "high": 102.0, "low": 99.0, "close": 101.0}
        for i in range(120)
    ]
    return {
        symbol: {"bars": copy.deepcopy(bars), "last_candle": LAST, "price": 101.5}
        for symbol in {b["symbol"] for b in BOTS}
    }


class MarketIntegrityTests(unittest.TestCase):
    def test_current_complete_snapshot(self):
        self.assertEqual(validate_market_snapshot(snapshot(), NOW), LAST)

    def test_missing_symbol(self):
        data = snapshot()
        del data["BTCUSDT"]
        with self.assertRaises(ValueError):
            validate_market_snapshot(data, NOW)

    def test_stale_or_future_candle(self):
        for delta in (-HOUR_MS, HOUR_MS):
            data = snapshot()
            entry = data["BTCUSDT"]
            entry["last_candle"] += delta
            for bar in entry["bars"]:
                bar["time"] += delta
            with self.assertRaises(ValueError):
                validate_market_snapshot(data, NOW)

    def test_gap_duplicate_or_reversed_bar(self):
        for delta in (-HOUR_MS, HOUR_MS, -2*HOUR_MS):
            data = snapshot()
            data["ETHUSDT"]["bars"][50]["time"] += delta
            with self.assertRaises(ValueError):
                validate_market_snapshot(data, NOW)

    def test_invalid_ohlc(self):
        data = snapshot()
        data["SOLUSDT"]["bars"][20]["high"] = 98.0
        with self.assertRaises(ValueError):
            validate_market_snapshot(data, NOW)

    def test_invalid_quote(self):
        for price in (float("nan"), float("inf"), 0, -1):
            data = snapshot()
            data["BTCUSDT"]["price"] = price
            with self.assertRaises(ValueError):
                validate_market_snapshot(data, NOW)

    def test_short_history(self):
        data = snapshot()
        data["BTCUSDT"]["bars"] = data["BTCUSDT"]["bars"][-50:]
        with self.assertRaises(ValueError):
            validate_market_snapshot(data, NOW)


if __name__ == "__main__":
    unittest.main()

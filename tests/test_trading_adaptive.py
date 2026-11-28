import sqlite3
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from trading_adaptive import performance_report, init_adaptive_tables, enforce_guard, variant_signal, build_variant_report
from trading_pro import BOTS
from trading_backtest import WARMUP_BARS
from trading_intelligence import DAYS

class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE tp_forward_trades(id INTEGER PRIMARY KEY,user_id INTEGER,bot_id TEXT,side TEXT,pnl REAL)")
        init_adaptive_tables(self.conn)
    def tearDown(self):
        self.conn.close()
    def add(self,user,values):
        self.conn.executemany("INSERT INTO tp_forward_trades(user_id,bot_id,side,pnl) VALUES (?,'trend','SELL',?)",[(user,v) for v in values])
    def test_insufficient_sample(self):
        self.add(1,[1,-1])
        self.assertEqual(performance_report(self.conn,1)[0]["status"],"insufficient_sample")
    def test_persistent_block_and_isolation(self):
        self.add(1,[-1]*4)
        now=datetime.now(timezone.utc)
        self.assertIn("trend",enforce_guard(self.conn,1,now))
        self.assertNotIn("trend",enforce_guard(self.conn,2,now))
        self.add(1,[2]*20)
        self.assertIn("trend",enforce_guard(self.conn,1,now))
    def test_negative_sample(self):
        self.add(1,[-3,1]*4)
        self.assertEqual(performance_report(self.conn,1)[0]["status"],"blocked")
    @patch("trading_adaptive.strategy_signal",return_value=("SELL","exit"))
    def test_filters_preserve_exits(self,_):
        self.assertEqual(variant_signal("trend_filter")("trend",[])[0],"SELL")
    @patch("trading_adaptive.strategy_signal",return_value=("BUY","entry"))
    def test_trend_filter_blocks_decline(self,_):
        bars=[{"close":200-i} for i in range(100)]
        self.assertEqual(variant_signal("trend_filter")("trend",bars)[0],"HOLD")
        self.assertEqual(variant_signal("baseline")("trend",bars)[0],"BUY")
    def test_small_capital_no_promotion(self):
        count=WARMUP_BARS+DAYS*24
        bars=[{"time":i*3600000,"open":100+i*.01,"high":101+i*.01,
               "low":99+i*.01,"close":100+i*.01} for i in range(count)]
        symbols={b["symbol"] for b in BOTS}
        report=build_variant_report({s:bars for s in symbols},5,{s:5 for s in symbols},50)
        self.assertFalse(report["automatic_promotion"])
        for row in report["strategies"]:
            self.assertIsNone(row["selected_from_first_window"])
            self.assertFalse(row["review_candidate"])

if __name__=="__main__":
    unittest.main()

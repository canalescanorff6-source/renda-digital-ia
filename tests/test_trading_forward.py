import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from trading_pro import BOTS, HOUR_MS
from trading_forward import init_forward_tables,start_wallet,set_enabled,state,execute_forward

NOW=datetime(2026,1,1,12,15,tzinfo=timezone.utc)
SYMBOLS={b["symbol"] for b in BOTS}

def markets(now=NOW,price=100.0):
    last=(int(now.timestamp()*1000)//HOUR_MS-1)*HOUR_MS
    bars=[{"time":last-(159-i)*HOUR_MS,"open":100.0,"high":101.0,"low":99.0,"close":100.0} for i in range(160)]
    return {s:{"bars":bars,"last_candle":last,"price":price} for s in SYMBOLS}

PLAN={"decisions":[{"id":"trend","symbol":"BTCUSDT","status":"paper_candidate","stop_distance_pct":2,"budget_usdt":20}]}

class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=os.path.join(self.temp.name,"test.sqlite")
        def connect():
            conn=sqlite3.connect(path)
            conn.row_factory=sqlite3.Row
            return conn
        self.connect=connect
        init_forward_tables(connect)
    def tearDown(self):
        self.temp.cleanup()
    def start(self,capital=1000):
        start_wallet(self.connect,1,capital,5)
        set_enabled(self.connect,1,True)
    def cycle(self,now=NOW,price=100.0,report=None):
        return execute_forward(self.connect,1,markets(now,price),5,{s:5 for s in SYMBOLS},report,now)
    def test_no_reset_and_isolation(self):
        self.start()
        start_wallet(self.connect,1,50,5)
        self.assertEqual(state(self.connect,1)["wallet"]["initial_usdt"],200)
        self.assertFalse(state(self.connect,2)["exists"])
    def test_disabled_default_and_pause(self):
        start_wallet(self.connect,1,50,5)
        self.assertEqual(self.cycle(),"disabled")
        set_enabled(self.connect,1,True)
        set_enabled(self.connect,1,False)
        self.assertEqual(self.cycle(),"disabled")
        self.assertEqual(state(self.connect,1)["cycles"],[])
    def test_no_evidence_no_purchase(self):
        self.start()
        self.cycle()
        self.assertEqual(state(self.connect,1)["trades"],[])
        self.assertEqual(self.cycle(),"duplicate")
    @patch("trading_forward.plan_allocations",return_value=PLAN)
    @patch("trading_forward.strategy_signal",return_value=("BUY","fixture"))
    def test_buy_stop_no_reentry_and_idempotency(self,*_):
        self.start()
        self.cycle(report={"capital_brl":1000})
        before=state(self.connect,1)
        self.assertEqual(len(before["positions"]),1)
        self.assertEqual(len(before["trades"]),1)
        self.assertEqual(self.cycle(report={"capital_brl":1000}),"duplicate")
        self.cycle(NOW+timedelta(hours=1),96,{"capital_brl":1000})
        after=state(self.connect,1)
        self.assertEqual(after["positions"],[])
        self.assertEqual(len(after["trades"]),2)
        self.assertEqual(after["trades"][0]["side"],"SELL")
        self.assertLess(after["pnl_usdt"],0)
    @patch("trading_forward.plan_allocations",return_value=PLAN)
    def test_small_capital_never_forced(self,_):
        self.start(50)
        self.cycle(report={"capital_brl":50})
        self.assertEqual(state(self.connect,1)["equity_usdt"],10)
        self.assertEqual(state(self.connect,1)["trades"],[])
    @patch("trading_forward.plan_allocations",return_value=PLAN)
    @patch("trading_forward.strategy_signal",return_value=("BUY","fixture"))
    def test_risk_halt(self,*_):
        self.start()
        self.cycle(report={"capital_brl":1000})
        self.cycle(NOW+timedelta(hours=1),20)
        self.assertTrue(state(self.connect,1)["wallet"]["halted"])
        with self.assertRaises(ValueError):
            set_enabled(self.connect,1,True)

if __name__=="__main__":
    unittest.main()

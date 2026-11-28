import unittest
from unittest.mock import patch
from trading_pro import BOTS, FEE_RATE
from trading_backtest import WARMUP_BARS
from trading_small_capital import small_order_budget, build_small_report

class SmallCapitalTests(unittest.TestCase):
    def test_small_banca_does_not_override_risk(self):
        self.assertEqual(small_order_budget(10,10,0,.02,5),0)
    def test_exposure_cap(self):
        budget=small_order_budget(1000,1000,0,.02,5)
        self.assertGreater(budget,0)
        self.assertLessEqual(budget,100)
    def test_no_cash_or_exposure(self):
        self.assertEqual(small_order_budget(1000,0,0,.02,5),0)
        self.assertEqual(small_order_budget(1000,1000,400,.02,5),0)
    def test_invalid_data(self):
        self.assertEqual(small_order_budget(float("nan"),1000,0,.02,5),0)
        self.assertEqual(small_order_budget(1000,1000,0,1,5),0)
    def test_cash_and_exit_minimum(self):
        self.assertEqual(small_order_budget(1000,5.05,0,.04,5),0)
        budget=small_order_budget(1000,20,0,.02,5)
        self.assertLessEqual(budget*(1+FEE_RATE),20)
    def test_50_brl_blocked_without_fake_profit(self):
        count=WARMUP_BARS+14*24
        bars=[{"time":i*3600000,"open":100+i*.1,"high":101+i*.1,
               "low":99+i*.1,"close":100+i*.1} for i in range(count)]
        symbols={bot["symbol"] for bot in BOTS}
        with patch("trading_backtest.strategy_signal",return_value=("BUY","fixture")):
            r=build_small_report(14,{s:bars for s in symbols},5,{s:5 for s in symbols})
        self.assertEqual(r["initial_usdt"],10)
        for row in r["strategies"]:
            self.assertTrue(row["initially_blocked_by_exposure"])
            self.assertGreater(row["blocked_signals_validation"],0)
            self.assertEqual(row["validation"]["closed_trades"],0)
            self.assertEqual(row["validation"]["return_pct"],0)
            self.assertEqual(row["validation_ending_brl_fixed_rate"],50)

if __name__=="__main__":
    unittest.main()

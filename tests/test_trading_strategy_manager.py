import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from trading_pro import BOTS, HOUR_MS
from trading_strategy_manager import plan_allocations

NOW = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
SYMBOLS = {b["symbol"] for b in BOTS}


def fixture(capital=1000):
    end=(int(NOW.timestamp()*1000)//HOUR_MS-1)*HOUR_MS
    bars=[{"time":end-(159-i)*HOUR_MS,"open":100.0,"high":101.0,
           "low":99.0,"close":100.0} for i in range(160)]
    markets={s:{"bars":bars,"last_candle":end,"price":100.0} for s in SYMBOLS}
    metrics={"closed_trades":24,"positive_windows":3,"mean_return_pct":2.0,
             "mean_benchmark_pct":0.0,"risk_halts":0,"worst_drawdown_pct":1.0,
             "windows":3}
    report={"execution_mode":"BACKTEST_ONLY","created_at":NOW.isoformat(),
            "capital_brl":capital,"initial_usdt":capital/5,
            "minimums_current_usdt":{s:5 for s in SYMBOLS},
            "strategies":[{"id":b["id"],"symbol":b["symbol"],"gate":"revisao_paper",
                           "reasons":[],"validation":dict(metrics),
                           "by_regime_validation":{"lateral":dict(metrics)}} for b in BOTS]}
    return report,markets,5,{s:5 for s in SYMBOLS}


class ManagerTests(unittest.TestCase):
    @patch("trading_strategy_manager.strategy_signal",return_value=("BUY","test"))
    def test_shared_cash_and_unique_symbols(self,_):
        p=plan_allocations(*fixture(),now=NOW)
        selected=[d for d in p["decisions"] if d["status"]=="paper_candidate"]
        self.assertTrue(selected)
        self.assertEqual(len({d["symbol"] for d in selected}),len(selected))
        self.assertLessEqual(p["reserved_notional_usdt"],p["initial_usdt"]*.4)
        self.assertAlmostEqual(p["unallocated_cash_usdt"]+p["reserved_notional_usdt"]+
                               p["reserved_fees_usdt"],p["initial_usdt"])
        self.assertEqual(p["orders_executed"],0)

    @patch("trading_strategy_manager.strategy_signal",return_value=("BUY","test"))
    def test_small_capital_not_forced(self,_):
        p=plan_allocations(*fixture(50),now=NOW)
        self.assertEqual(p["reserved_notional_usdt"],0)
        self.assertEqual(p["unallocated_cash_usdt"],10)

    @patch("trading_strategy_manager.strategy_signal",return_value=("BUY","test"))
    def test_missing_regime_blocks(self,_):
        args=fixture()
        for row in args[0]["strategies"]:
            row["by_regime_validation"]={}
        self.assertEqual(plan_allocations(*args,now=NOW)["reserved_notional_usdt"],0)

    def test_stale_evidence_rejected(self):
        args=fixture()
        args[0]["created_at"]=(NOW-timedelta(days=2)).isoformat()
        with self.assertRaises(ValueError):
            plan_allocations(*args,now=NOW)

    def test_changed_filters_rejected(self):
        args=fixture()
        args[3]["BTCUSDT"]=6
        with self.assertRaises(ValueError):
            plan_allocations(*args,now=NOW)


if __name__=="__main__":
    unittest.main()

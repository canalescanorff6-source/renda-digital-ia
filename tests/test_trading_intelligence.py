import unittest
from unittest.mock import patch
from trading_pro import BOTS
from trading_backtest import WARMUP_BARS
from trading_intelligence import (
    DAYS, WINDOW_HOURS, classify_regime, research_gate, build_intelligence_report,
)


class IntelligenceTests(unittest.TestCase):
    def test_regimes(self):
        for change, expected in ((.03,"alta"),(-.03,"baixa"),(.005,"lateral")):
            history=[{"close":100.0} for _ in range(73)]
            history[-1]["close"]=100*(1+change)
            self.assertEqual(classify_regime(history),expected)

    def test_gate_requires_evidence(self):
        summary={"closed_trades":20,"positive_windows":2,"mean_return_pct":1,
                 "mean_benchmark_pct":.5,"risk_halts":0,"worst_drawdown_pct":2}
        self.assertEqual(research_gate(summary,False)[0],"revisao_paper")
        self.assertEqual(research_gate(summary,True)[0],"capital_insuficiente")
        for key,value in (("closed_trades",19),("positive_windows",1),
                          ("mean_return_pct",0),("mean_benchmark_pct",2),
                          ("risk_halts",1),("worst_drawdown_pct",8)):
            self.assertEqual(research_gate(dict(summary,**{key:value}),False)[0],"sem_evidencia")

    def test_small_capital_windows_no_fabricated_profit(self):
        count=WARMUP_BARS+DAYS*24
        bars=[{"time":i*3600000,"open":100+i*.01,"high":101+i*.01,
               "low":99+i*.01,"close":100+i*.01} for i in range(count)]
        symbols={b["symbol"] for b in BOTS}
        with patch("trading_backtest.strategy_signal",return_value=("BUY","fixture")):
            report=build_intelligence_report({s:bars for s in symbols},5,{s:5 for s in symbols},50)
        self.assertFalse(report["automatic_promotion"])
        for bot in report["strategies"]:
            self.assertEqual(bot["gate"],"capital_insuficiente")
            self.assertEqual(len(bot["windows"]),6)
            self.assertEqual(bot["validation"]["closed_trades"],0)
            self.assertEqual(bot["validation"]["mean_return_pct"],0)
            self.assertEqual(bot["validation"]["blocked_signals"],3*WINDOW_HOURS)
            for left,right in zip(bot["windows"],bot["windows"][1:]):
                self.assertEqual(right["start_ms"]-left["end_ms"],3600000)
            self.assertEqual([w["phase"] for w in bot["windows"]],
                             ["evaluation"]*3+["validation"]*3)

    def test_incomplete_markets_fail_closed(self):
        with self.assertRaises(ValueError):
            build_intelligence_report({},5,{},50)


if __name__=="__main__":
    unittest.main()

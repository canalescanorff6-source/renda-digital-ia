"""Fixed-rule chronological research; never promotes bots or sends orders."""
import hashlib
import json
from datetime import datetime, timezone
from statistics import mean

from trading_pro import BOTS, DRAWDOWN_LIMIT
from trading_backtest import WARMUP_BARS, validate_bars, simulate_strategy, buy_and_hold, fetch_historical_bars
from trading_small_capital import positive, fetch_constraints, small_order_budget

DAYS = 60
WINDOW_DAYS = 10
WINDOW_HOURS = WINDOW_DAYS * 24
MIN_VALIDATION_TRADES = 20
REGIME_LOOKBACK = 72
REGIME_THRESHOLD = .02


def classify_regime(history):
    """Use only the 72 hours of price change prior to window start."""
    if len(history) < REGIME_LOOKBACK + 1:
        raise ValueError("Histórico insuficiente para regime")
    change = history[-1]["close"] / history[-REGIME_LOOKBACK-1]["close"] - 1
    return "alta" if change > REGIME_THRESHOLD else "baixa" if change < -REGIME_THRESHOLD else "lateral"


def summarize(windows):
    if not windows:
        return None
    return {
        "windows": len(windows),
        "positive_windows": sum(w["metrics"]["return_pct"] > 0 for w in windows),
        "closed_trades": sum(w["metrics"]["closed_trades"] for w in windows),
        "blocked_signals": sum(w["blocked_signals"] for w in windows),
        "mean_return_pct": round(mean(w["metrics"]["return_pct"] for w in windows), 4),
        "mean_benchmark_pct": round(mean(w["benchmark"]["return_pct"] for w in windows), 4),
        "worst_drawdown_pct": max(w["metrics"]["max_drawdown_pct"] for w in windows),
        "risk_halts": sum(bool(w["metrics"]["halted_by_risk"]) for w in windows),
        "fees_usdt": round(sum(w["metrics"]["fees_usdt"] for w in windows), 6),
    }


def research_gate(summary, initially_blocked):
    """Predeclared conservative review criteria, not a live-trading approval."""
    if initially_blocked:
        return "capital_insuficiente", ["Limite de exposição inferior ao mínimo atual de ordem"]
    reasons = []
    if summary["closed_trades"] < MIN_VALIDATION_TRADES:
        reasons.append("Amostra inferior a 20 operações encerradas")
    if summary["positive_windows"] < 2:
        reasons.append("Menos de duas janelas positivas entre as três finais")
    if summary["mean_return_pct"] <= 0:
        reasons.append("Retorno líquido médio não positivo")
    if summary["mean_return_pct"] <= summary["mean_benchmark_pct"]:
        reasons.append("Não superou o benchmark teórico de comprar e manter")
    if summary["risk_halts"] or summary["worst_drawdown_pct"] >= DRAWDOWN_LIMIT*100:
        reasons.append("Limite de risco atingido")
    return ("revisao_paper", []) if not reasons else ("sem_evidencia", reasons)


def build_intelligence_report(markets, brl_per_usdt, minimums, capital_brl=50):
    rate = positive(brl_per_usdt)
    capital = positive(capital_brl)
    if capital > 10000:
        raise ValueError("Capital acima do limite de pesquisa")
    initial = capital / rate
    expected = {b["symbol"] for b in BOTS}
    if set(markets) != expected or set(minimums) != expected:
        raise ValueError("Ativos ou mínimos incompletos")
    count = WARMUP_BARS + DAYS*24
    for symbol in expected:
        bars = validate_bars(markets[symbol], min_count=count)
        if len(bars) != count:
            raise ValueError("Período incorreto")
        positive(minimums[symbol])
    if len({bars[-1]["time"] for bars in markets.values()}) != 1:
        raise ValueError("Históricos não sincronizados")
    rows = []
    for bot in BOTS:
        symbol = bot["symbol"]
        bars = markets[symbol]
        minimum = positive(minimums[symbol])
        windows = []
        for index in range(6):
            start = WARMUP_BARS + index*WINDOW_HOURS
            stop = start + WINDOW_HOURS
            blocked = 0
            def budget(e, c, x, s):
                nonlocal blocked
                value = small_order_budget(e, c, x, s, minimum)
                if not value:
                    blocked += 1
                return value
            metrics = simulate_strategy(bot, bars, start, stop,
                                        initial_cash=initial, budget_fn=budget)
            windows.append({
                "index": index+1, "phase": "evaluation" if index < 3 else "validation",
                "start_ms": bars[start]["time"], "end_ms": bars[stop-1]["time"],
                "regime_at_start": classify_regime(bars[:start]),
                "metrics": metrics, "blocked_signals": blocked,
                "benchmark": buy_and_hold(bars, start, stop, initial_cash=initial),
            })
        validation = summarize(windows[3:])
        from trading_pro import PER_BOT_EXPOSURE
        gate, reasons = research_gate(validation, initial*PER_BOT_EXPOSURE < minimum)
        rows.append({
            "id": bot["id"], "name": bot["name"], "symbol": symbol,
            "evaluation": summarize(windows[:3]), "validation": validation,
            "by_regime_validation": {r: summarize([w for w in windows[3:] if w["regime_at_start"] == r])
                                     for r in ("alta", "baixa", "lateral")},
            "gate": gate, "reasons": reasons, "windows": windows,
        })
    return {
        "execution_mode": "BACKTEST_ONLY", "days": DAYS, "window_days": WINDOW_DAYS,
        "capital_brl": capital, "initial_usdt": initial, "brl_per_usdt": rate,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "minimums_current_usdt": minimums,
        "fingerprints": {s: hashlib.sha256(json.dumps(markets[s], sort_keys=True,
                           separators=(",", ":")).encode()).hexdigest() for s in sorted(expected)},
        "strategies": rows, "automatic_promotion": False,
        "limitations": "Seis janelas não sobrepostas de 10 dias com saldos reiniciados; "
        "três finais reservadas para avaliação cronológica sem ajuste de parâmetros. "
        "Regime determinado pelos 72h anteriores ao início, não pela janela futura. "
        "Médias não são retornos acumulados; benchmark teórico sem filtros de ordem. "
        "Câmbio e mínimos atuais, não históricos; quantidade, liquidez e gaps não plenamente modelados. "
        "Custos estimados. Regime ausente significa amostra indisponível. "
        "Janela final retrospectiva não substitui forward testing; nenhuma autorização real.",
    }


def run_intelligence_report(capital_brl=50):
    capital_brl = positive(capital_brl)
    if capital_brl > 10000:
        raise ValueError("Capital acima do limite")
    rate, minimums = fetch_constraints()
    now = int(datetime.now(timezone.utc).timestamp()*1000)
    markets = {s: fetch_historical_bars(s, DAYS, now_ms=now) for s in sorted(minimums)}
    return build_intelligence_report(markets, rate, minimums, capital_brl)

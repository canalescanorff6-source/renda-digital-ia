"""Paper allocation planner. No orders, no credentials, no legacy wallet writes."""
import math
from datetime import datetime, timezone

from trading_pro import (
    BOTS, FEE_RATE, TOTAL_EXPOSURE, RISK_PER_TRADE, SLIPPAGE_RATE,
    fetch_markets, validate_market_snapshot, strategy_signal, stop_distance,
)
from trading_intelligence import run_intelligence_report, classify_regime, research_gate
from trading_small_capital import fetch_constraints, small_order_budget, positive

MAX_EVIDENCE_AGE_SECONDS = 24*3600
MAX_REGIME_DRAWDOWN_PCT = 8.0


def plan_allocations(report, markets, rate, minimums, now=None):
    """Return a single shared cash allocation, not five independent accounts."""
    now = now or datetime.now(timezone.utc)
    validate_market_snapshot(markets, int(now.timestamp()*1000))
    if report["execution_mode"] != "BACKTEST_ONLY":
        raise ValueError("Relatório incompatível")
    created = datetime.fromisoformat(report["created_at"])
    age = (now-created).total_seconds()
    if not 0 <= age <= MAX_EVIDENCE_AGE_SECONDS:
        raise ValueError("Evidência histórica vencida ou futura")
    capital_brl = positive(report["capital_brl"])
    if capital_brl > 10000:
        raise ValueError("Capital acima do limite")
    rate = positive(rate)
    cash = initial = capital_brl/rate
    expected = {b["symbol"] for b in BOTS}
    if set(minimums) != expected:
        raise ValueError("Filtros incompletos")
    for minimum in minimums.values():
        positive(minimum)
    rows = {r["id"]: r for r in report["strategies"]}
    if len(report["strategies"]) != len(BOTS) or set(rows) != {b["id"] for b in BOTS}:
        raise ValueError("Estratégias incompletas")
    # Historical evidence at a materially different capital level is not transferable.
    if not math.isclose(initial, positive(report["initial_usdt"]), rel_tol=.01):
        raise ValueError("Câmbio mudou mais de 1%; refaça a validação")
    if any(not math.isclose(float(minimums[s]), float(report["minimums_current_usdt"][s]), rel_tol=1e-9)
           for s in expected):
        raise ValueError("Filtros mudaram; refaça a validação")
    candidates = []
    decisions = []
    for bot in BOTS:
        symbol = bot["symbol"]
        row = rows[bot["id"]]
        if row["symbol"] != symbol:
            raise ValueError("Ativo divergente")
        bars = markets[symbol]["bars"]
        regime = classify_regime(bars)
        signal, signal_reason = strategy_signal(bot["id"], bars)
        item = {"id": bot["id"], "name": bot["name"], "symbol": symbol,
                "regime": regime, "signal": signal, "signal_reason": signal_reason,
                "status": "blocked", "reason": "", "budget_usdt": 0.0, "fee_usdt": 0.0}
        decisions.append(item)
        gate, reasons = research_gate(row["validation"], False)
        if row["gate"] != "revisao_paper" or gate != "revisao_paper":
            item["reason"] = "Evidência insuficiente: " + "; ".join(row["reasons"] or reasons or ["revisão necessária"])
            continue
        regime_data = row["by_regime_validation"].get(regime)
        if (not regime_data or regime_data["windows"] < 2 or regime_data["closed_trades"] < 5
                or regime_data["mean_return_pct"] <= 0 or regime_data["risk_halts"]
                or regime_data["worst_drawdown_pct"] >= MAX_REGIME_DRAWDOWN_PCT):
            item["reason"] = "Sem evidência suficiente no regime atual"
            continue
        if signal != "BUY":
            item["status"] = "waiting"
            item["reason"] = "Aguardando sinal de compra"
            continue
        distance = stop_distance([b["close"] for b in bars])
        score = row["validation"]["mean_return_pct"] - row["validation"]["mean_benchmark_pct"]
        candidates.append((score, bot["id"], distance, item))
    exposure = 0.0
    used_symbols = set()
    for _, _, distance, item in sorted(candidates, key=lambda x: (-x[0], x[1])):
        symbol = item["symbol"]
        if symbol in used_symbols:
            item["reason"] = "Outro robô priorizado no mesmo ativo"
            continue
        budget = small_order_budget(initial, cash, exposure, distance, float(minimums[symbol]))
        if not budget:
            item["reason"] = "Capital ou limite de risco insuficiente"
            continue
        fee = budget*FEE_RATE
        cash -= budget + fee
        exposure += budget
        used_symbols.add(symbol)
        item.update(status="paper_candidate", reason="Candidato para revisão em simulação; ordem não executada",
                    budget_usdt=budget, fee_usdt=fee, stop_distance_pct=distance*100)
    return {
        "execution_mode": "PLAN_ONLY", "orders_executed": 0,
        "capital_brl": capital_brl, "initial_usdt": initial,
        "reserved_notional_usdt": exposure, "reserved_fees_usdt": sum(x["fee_usdt"] for x in decisions),
        "unallocated_cash_usdt": cash, "exposure_limit_pct": TOTAL_EXPOSURE*100,
        "risk_per_trade_pct": RISK_PER_TRADE*100,
        "created_at": now.isoformat(), "evidence_at": created.isoformat(),
        "decisions": decisions, "limitations": "Planejamento virtual de carteira inicialmente vazia; "
        "não executa ordens, não altera saldos ou ativa robôs. Seleção por regras fixas, "
        "não modelo de IA treinado. Custos estimados; não representa aprovação para operar dinheiro real.",
    }


def run_strategy_manager(capital_brl=50):
    report = run_intelligence_report(capital_brl)
    rate, minimums = fetch_constraints()
    markets = fetch_markets()
    return plan_allocations(report, markets, rate, minimums)

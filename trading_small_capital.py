"""Independent small-capital historical research. Public GET requests only."""
import math
from datetime import datetime, timezone
import requests
from trading_pro import (
    BOTS, BINANCE_PUBLIC_API, FEE_RATE, PER_BOT_EXPOSURE,
    TOTAL_EXPOSURE, RISK_PER_TRADE, SLIPPAGE_RATE,
)
from trading_backtest import (
    WARMUP_BARS, SUPPORTED_DAYS, validate_bars, fetch_historical_bars,
    simulate_strategy,
)


def positive(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Valor positivo finito obrigatório")
    return value


def fetch_constraints(http_get=None):
    """Current notional filters, not a historical reconstruction of rules."""
    get = http_get or requests.get
    symbols = sorted({b["symbol"] for b in BOTS})
    import json
    response = get(BINANCE_PUBLIC_API + "/exchangeInfo",
                   params={"symbols": json.dumps(symbols)}, timeout=10)
    response.raise_for_status()
    result = {}
    for item in response.json()["symbols"]:
        symbol = item["symbol"]
        if symbol not in symbols or item["status"] != "TRADING":
            raise ValueError("Par indisponível")
        if not item.get("isSpotTradingAllowed") or "MARKET" not in item["orderTypes"]:
            raise ValueError("Negociação spot indisponível")
        minima = [positive(f["minNotional"]) for f in item["filters"]
                  if f["filterType"] in ("MIN_NOTIONAL", "NOTIONAL")]
        if not minima:
            raise ValueError("Valor mínimo de ordem não confirmado")
        result[symbol] = max(minima)
    if set(result) != set(symbols):
        raise ValueError("Filtros incompletos")
    response = get(BINANCE_PUBLIC_API + "/ticker/price",
                   params={"symbol": "USDTBRL"}, timeout=10)
    response.raise_for_status()
    quote = response.json()
    if quote["symbol"] != "USDTBRL":
        raise ValueError("Cotação de conversão inválida")
    return positive(quote["price"]), result


def small_order_budget(equity, cash, exposure, stop_pct, minimum):
    """Keep legacy risk limits; never increase risk to satisfy a minimum."""
    if not all(math.isfinite(v) for v in (equity, cash, exposure, stop_pct, minimum)):
        return 0.0
    if min(equity, cash, stop_pct, minimum) <= 0 or exposure < 0 or stop_pct >= 1:
        return 0.0
    effective_loss = 1 - (1-stop_pct)*(1-SLIPPAGE_RATE)*(1-FEE_RATE)/(1+FEE_RATE)
    budget = min(equity * PER_BOT_EXPOSURE,
                 equity * RISK_PER_TRADE / effective_loss,
                 max(0.0, equity * TOTAL_EXPOSURE - exposure),
                 cash / (1+FEE_RATE))
    # Buffer for exit at modeled stop, including sale slippage.
    required = minimum / ((1-stop_pct)*(1-SLIPPAGE_RATE))
    # Round downward so floating precision cannot exceed available cash.
    budget = math.floor(budget * 1e8) / 1e8
    return budget if budget >= required else 0.0


def build_small_report(days, markets, brl_per_usdt, minimums, capital_brl=50):
    if days not in SUPPORTED_DAYS:
        raise ValueError("Período inválido")
    capital_brl = positive(capital_brl)
    if capital_brl > 10000:
        raise ValueError("Capital acima do limite de pesquisa")
    rate = positive(brl_per_usdt)
    cash = capital_brl / rate
    symbols = {b["symbol"] for b in BOTS}
    if set(markets) != symbols or set(minimums) != symbols:
        raise ValueError("Mercados ou filtros incompletos")
    count = WARMUP_BARS + days * 24
    for symbol in symbols:
        validate_bars(markets[symbol], min_count=count)
        if len(markets[symbol]) != count:
            raise ValueError("Histórico fora do período")
        positive(minimums[symbol])
    if len({bars[-1]["time"] for bars in markets.values()}) != 1:
        raise ValueError("Históricos não sincronizados")
    split = WARMUP_BARS + int(days*24*.7)
    results = []
    for bot in BOTS:
        symbol = bot["symbol"]
        minimum = float(minimums[symbol])
        blocked = 0
        def budget(e, c, x, stop):
            nonlocal blocked
            value = small_order_budget(e, c, x, stop, minimum)
            if not value:
                blocked += 1
            return value
        evaluation = simulate_strategy(bot, markets[symbol], WARMUP_BARS, split,
                                       initial_cash=cash, budget_fn=budget)
        blocked_eval = blocked
        blocked = 0
        validation = simulate_strategy(bot, markets[symbol], split, count,
                                       initial_cash=cash, budget_fn=budget)
        results.append({
            "id": bot["id"], "name": bot["name"], "symbol": symbol,
            "minimum_notional_usdt": minimum,
            "maximum_initial_order_usdt": cash * PER_BOT_EXPOSURE,
            "minimum_capital_brl_by_exposure": minimum / PER_BOT_EXPOSURE * rate,
            "initially_blocked_by_exposure": cash * PER_BOT_EXPOSURE < minimum,
            "evaluation": evaluation, "validation": validation,
            "blocked_signals_evaluation": blocked_eval,
            "blocked_signals_validation": blocked,
            "validation_ending_brl_fixed_rate": validation["ending_equity"] * rate,
        })
    return {
        "execution_mode": "BACKTEST_ONLY", "capital_brl": capital_brl,
        "initial_usdt": cash, "brl_per_usdt": rate,
        "days": days, "created_at": datetime.now(timezone.utc).isoformat(),
        "strategies": results,
        "limitations": "Carteiras independentes por estratégia e janela; não somar. "
        "Conversão BRL fixa pela cotação consultada no momento, não retorno histórico em reais. "
        "Mínimos atuais, não históricos; não modela todos os filtros de quantidade, spread, "
        "liquidez ou taxas de conversão. Saídas fictícias podem ficar abaixo do mínimo em gaps. "
        "Sem ordens reais e sem garantia de retorno.",
    }


def run_small_report(days=30, capital_brl=50):
    if days not in SUPPORTED_DAYS:
        raise ValueError("Período inválido")
    rate, minimums = fetch_constraints()
    now = int(datetime.now(timezone.utc).timestamp()*1000)
    markets = {symbol: fetch_historical_bars(symbol, days, now_ms=now)
               for symbol in sorted(minimums)}
    return build_small_report(days, markets, rate, minimums, capital_brl)

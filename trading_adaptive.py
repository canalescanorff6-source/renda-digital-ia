"""Forward performance guard and isolated parameter research; PAPER ONLY."""
from datetime import datetime, timezone
from statistics import mean
from trading_pro import BOTS, ema, strategy_signal, volatility
from trading_backtest import WARMUP_BARS, simulate_strategy, validate_bars, fetch_historical_bars
from trading_small_capital import positive, small_order_budget, fetch_constraints
from trading_intelligence import DAYS

RECENT_TRADES=20
MIN_SAMPLE=8
LOSS_STREAK=4
MIN_REVIEW_TRADES=10

def performance_report(conn,user_id):
    result=[]
    for bot in BOTS:
        rows=conn.execute("""SELECT pnl FROM tp_forward_trades
            WHERE user_id=? AND bot_id=? AND side='SELL' ORDER BY id DESC LIMIT ?""",
            (user_id,bot["id"],RECENT_TRADES)).fetchall()
        pnl=[float(r[0]) for r in rows]
        streak=0
        for value in pnl:
            if value>=0:
                break
            streak+=1
        gains=sum(v for v in pnl if v>0)
        losses=-sum(v for v in pnl if v<0)
        factor=gains/losses if losses else None
        reasons=[]
        if streak>=LOSS_STREAK:
            reasons.append("Quatro ou mais perdas consecutivas")
        if len(pnl)>=MIN_SAMPLE and sum(pnl)<0:
            reasons.append("Resultado líquido negativo na amostra recente")
        if len(pnl)>=MIN_SAMPLE and factor is not None and factor<1:
            reasons.append("Fator de lucro inferior a 1")
        result.append({"id":bot["id"],"name":bot["name"],"closed_trades":len(pnl),
            "pnl_usdt":sum(pnl),"loss_streak":streak,"profit_factor":factor,
            "win_rate_pct":100*sum(v>0 for v in pnl)/len(pnl) if pnl else None,
            "status":"blocked" if reasons else "insufficient_sample" if len(pnl)<MIN_SAMPLE else "monitoring",
            "reasons":reasons})
    return result

def init_adaptive_tables(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS tp_forward_bot_blocks (
        user_id INTEGER NOT NULL, bot_id TEXT NOT NULL, reason TEXT NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY(user_id,bot_id))""")

def enforce_guard(conn,user_id,now):
    """Latch deterioration blocks; exits remain unaffected. No auto-unlock."""
    for row in performance_report(conn,user_id):
        if row["status"]=="blocked":
            conn.execute("INSERT OR IGNORE INTO tp_forward_bot_blocks VALUES (?,?,?,?)",
                         (user_id,row["id"],"; ".join(row["reasons"]),now.isoformat()))
    return {r[0] for r in conn.execute("SELECT bot_id FROM tp_forward_bot_blocks WHERE user_id=?",(user_id,))}

def adaptive_status(db_conn,user_id):
    conn=db_conn()
    try:
        rows=performance_report(conn,user_id)
        blocks={r["bot_id"]:dict(r) for r in conn.execute(
            "SELECT bot_id,reason,created_at FROM tp_forward_bot_blocks WHERE user_id=?",(user_id,))}
        for row in rows:
            row["latched_block"]=blocks.get(row["id"])
        return {"execution_mode":"PAPER_ONLY","strategies":rows,
                "automatic_unblock":False,"sample_limit":RECENT_TRADES,
                "limitations":"Resultados das saídas virtuais registradas, líquidos de custos simulados. "
                "Amostra pequena não confirma desempenho. Bloqueios não impedem saídas de posições abertas."}
    finally:
        conn.close()

VARIANTS=("baseline","trend_filter","low_volatility")
def variant_signal(variant):
    if variant not in VARIANTS:
        raise ValueError("Variante inválida")
    def signal(bot_id,bars):
        action,reason=strategy_signal(bot_id,bars)
        if action!="BUY" or variant=="baseline":
            return action,reason
        closes=[b["close"] for b in bars]
        if variant=="trend_filter" and closes[-1]<ema(closes,50):
            return "HOLD","Filtro EMA50"
        if variant=="low_volatility" and volatility(closes)>.015:
            return "HOLD","Filtro volatilidade"
        return action,reason
    return signal

def build_variant_report(markets,rate,minimums,capital_brl=50):
    rate=positive(rate)
    capital=positive(capital_brl)
    if capital>10000:
        raise ValueError("Capital acima do limite")
    initial=positive(capital/rate)
    symbols={b["symbol"] for b in BOTS}
    count=WARMUP_BARS+DAYS*24
    if set(markets)!=symbols or set(minimums)!=symbols:
        raise ValueError("Mercados incompletos")
    for s in symbols:
        validate_bars(markets[s],min_count=count)
        if len(markets[s])!=count:
            raise ValueError("Período incorreto")
        positive(minimums[s])
    if len({bars[-1]["time"] for bars in markets.values()})!=1:
        raise ValueError("Histórico dessincronizado")
    split=WARMUP_BARS+30*24
    results=[]
    for bot in BOTS:
        s=bot["symbol"]
        bars=markets[s]
        def budget(e,c,x,stop):
            return small_order_budget(e,c,x,stop,float(minimums[s]))
        def test(variant,start,end):
            return simulate_strategy(bot,bars,start,end,initial_cash=initial,
                budget_fn=budget,signal_fn=variant_signal(variant))
        evaluated=[{"variant":v,"metrics":test(v,WARMUP_BARS,split)} for v in VARIANTS]
        eligible=[r for r in evaluated if r["metrics"]["closed_trades"]>=MIN_REVIEW_TRADES
            and r["metrics"]["return_pct"]>0 and not r["metrics"]["halted_by_risk"]]
        best=max(eligible,key=lambda r:r["metrics"]["return_pct"],default=None)
        # Only the chosen alternative and baseline go to the final window.
        baseline=test("baseline",split,count)
        selected=best["variant"] if best else None
        final=(baseline if selected=="baseline" else test(selected,split,count)) if selected else None
        review=bool(selected and selected!="baseline" and final["closed_trades"]>=MIN_REVIEW_TRADES
            and final["return_pct"]>max(0,baseline["return_pct"])
            and final["max_drawdown_pct"]<=baseline["max_drawdown_pct"]
            and not final["halted_by_risk"])
        results.append({"id":bot["id"],"name":bot["name"],"evaluation":evaluated,
            "selected_from_first_window":selected,"validation":final,"baseline_validation":baseline,
            "review_candidate":review})
    return {"execution_mode":"RESEARCH_ONLY","automatic_promotion":False,"capital_brl":capital,
            "days":DAYS,"strategies":results,
            "limitations":"Seleção somente nos primeiros 30 dias; avaliação nos 30 finais. "
            "Resultados retrospectivos, janelas independentes, custos estimados. "
            "Mínimos atuais e câmbio fixo; não modela todos os filtros da corretora. "
            "Nenhum ajuste é ativado automaticamente; repetição de testes pode causar sobreajuste."}

def run_variant_report(capital_brl=50):
    capital_brl=positive(capital_brl)
    if capital_brl>10000:
        raise ValueError("Capital acima do limite")
    rate,minimums=fetch_constraints()
    now=int(datetime.now(timezone.utc).timestamp()*1000)
    markets={s:fetch_historical_bars(s,DAYS,now_ms=now) for s in sorted(minimums)}
    return build_variant_report(markets,rate,minimums,capital_brl)

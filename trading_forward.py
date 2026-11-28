"""Persistent, isolated forward-testing wallet. No authenticated exchange calls."""
import json
from datetime import datetime, timezone
from trading_pro import (BOTS, FEE_RATE, SLIPPAGE_RATE, DAILY_LOSS_LIMIT,
    DRAWDOWN_LIMIT, fetch_markets, validate_market_snapshot, strategy_signal)
from trading_small_capital import positive, fetch_constraints, small_order_budget
from trading_intelligence import run_intelligence_report
from trading_strategy_manager import plan_allocations

def init_forward_tables(db_conn):
    conn = db_conn()
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tp_forward_wallet (
            user_id INTEGER PRIMARY KEY, initial_brl REAL NOT NULL,
            initial_usdt REAL NOT NULL, cash REAL NOT NULL, peak REAL NOT NULL,
            day_start REAL NOT NULL, day_utc TEXT NOT NULL,
            rate REAL NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
            halted INTEGER NOT NULL DEFAULT 0, last_candle INTEGER,
            last_run TEXT, evidence_json TEXT
        );
        CREATE TABLE IF NOT EXISTS tp_forward_positions (
            user_id INTEGER NOT NULL, bot_id TEXT NOT NULL, symbol TEXT NOT NULL,
            qty REAL NOT NULL, cost REAL NOT NULL, stop REAL NOT NULL,
            target REAL NOT NULL, mark REAL NOT NULL,
            PRIMARY KEY(user_id,symbol)
        );
        CREATE TABLE IF NOT EXISTS tp_forward_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            bot_id TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
            qty REAL NOT NULL, price REAL NOT NULL, fee REAL NOT NULL,
            pnl REAL NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tp_forward_cycles (
            user_id INTEGER NOT NULL, candle INTEGER NOT NULL, equity REAL NOT NULL,
            cash REAL NOT NULL, created_at TEXT NOT NULL, note TEXT NOT NULL,
            PRIMARY KEY(user_id,candle)
        );
        """)
        conn.commit()
    finally:
        conn.close()


def stamp(now=None):
    return (now or datetime.now(timezone.utc)).isoformat()


def start_wallet(db_conn, user_id, capital_brl, rate):
    capital_brl, rate = positive(capital_brl), positive(rate)
    if capital_brl > 10000:
        raise ValueError("Capital acima do limite de pesquisa")
    initial = positive(capital_brl/rate)
    conn = db_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""INSERT OR IGNORE INTO tp_forward_wallet
            (user_id,initial_brl,initial_usdt,cash,peak,day_start,day_utc,rate)
            VALUES (?,?,?,?,?,?,?,?)""",
            (user_id,capital_brl,initial,initial,initial,initial,
             datetime.now(timezone.utc).date().isoformat(),rate))
        conn.commit()
    finally:
        conn.close()


def set_enabled(db_conn, user_id, enabled):
    if type(enabled) is not bool:
        raise ValueError("Habilitação inválida")
    conn = db_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT halted FROM tp_forward_wallet WHERE user_id=?", (user_id,)).fetchone()
        if not row or (enabled and row["halted"]):
            raise ValueError("Carteira ausente ou bloqueada por risco")
        conn.execute("UPDATE tp_forward_wallet SET enabled=? WHERE user_id=?", (int(enabled),user_id))
        conn.commit()
    finally:
        conn.close()


def state(db_conn,user_id):
    conn=db_conn()
    try:
        row=conn.execute("SELECT * FROM tp_forward_wallet WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return {"exists":False,"execution_mode":"PAPER_ONLY"}
        w=dict(row)
        w.pop("evidence_json")
        positions=[dict(p) for p in conn.execute("SELECT * FROM tp_forward_positions WHERE user_id=?", (user_id,))]
        equity=w["cash"]+sum(p["qty"]*p["mark"] for p in positions)
        return {"exists":True,"execution_mode":"PAPER_ONLY","wallet":w,"positions":positions,
                "equity_usdt":equity,"equity_brl_reference":equity*w["rate"],
                "pnl_usdt":equity-w["initial_usdt"],
                "trades":[dict(t) for t in conn.execute("SELECT * FROM tp_forward_trades WHERE user_id=? ORDER BY id DESC LIMIT 30",(user_id,))],
                "cycles":[dict(t) for t in conn.execute("SELECT * FROM tp_forward_cycles WHERE user_id=? ORDER BY candle DESC LIMIT 30",(user_id,))]}
    finally:
        conn.close()


def execute_forward(db_conn,user_id,markets,rate,minimums,report=None,now=None):
    """One transaction per closed hour, with fresh prices; stops sampled hourly only."""
    now=now or datetime.now(timezone.utc)
    candle=validate_market_snapshot(markets,int(now.timestamp()*1000))
    rate=positive(rate)
    day=now.date().isoformat()
    conn=db_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        w=conn.execute("SELECT * FROM tp_forward_wallet WHERE user_id=?",(user_id,)).fetchone()
        if not w or not w["enabled"] or w["halted"]:
            return "disabled"
        if w["last_candle"] is not None and candle <= w["last_candle"]:
            return "duplicate"
        cash=w["cash"]
        positions=[dict(p) for p in conn.execute("SELECT * FROM tp_forward_positions WHERE user_id=?",(user_id,))]
        old_equity=cash+sum(p["qty"]*p["mark"] for p in positions)
        prices={s:d["price"] for s,d in markets.items()}
        equity=cash+sum(p["qty"]*prices[p["symbol"]] for p in positions)
        peak=max(w["peak"],equity)
        day_start=old_equity if day!=w["day_utc"] else w["day_start"]
        def risk_hit(value):
            return value <= peak*(1-DRAWDOWN_LIMIT) or value <= day_start*(1-DAILY_LOSS_LIMIT)
        halted=risk_hit(equity)
        def record(bot,symbol,side,qty,price,fee,pnl,reason):
            conn.execute("""INSERT INTO tp_forward_trades
                (user_id,bot_id,symbol,side,qty,price,fee,pnl,reason,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (user_id,bot,symbol,side,qty,price,fee,pnl,reason,stamp(now)))
        def sell(p,reason):
            nonlocal cash
            fill=prices[p["symbol"]]*(1-SLIPPAGE_RATE)
            gross=p["qty"]*fill
            fee=gross*FEE_RATE
            cash+=gross-fee
            record(p["bot_id"],p["symbol"],"SELL",p["qty"],fill,fee,gross-fee-p["cost"],reason)
            conn.execute("DELETE FROM tp_forward_positions WHERE user_id=? AND symbol=?",(user_id,p["symbol"]))
            positions.remove(p)
        for p in positions[:]:
            spot=prices[p["symbol"]]
            signal,_=strategy_signal(p["bot_id"],markets[p["symbol"]]["bars"])
            if halted or spot<=p["stop"] or spot>=p["target"] or signal=="SELL":
                sell(p,"Limite de risco" if halted else "Stop" if spot<=p["stop"] else "Alvo" if spot>=p["target"] else "Sinal de saída")
            else:
                conn.execute("UPDATE tp_forward_positions SET mark=? WHERE user_id=? AND symbol=?",(spot,user_id,p["symbol"]))
        equity=cash+sum(p["qty"]*prices[p["symbol"]] for p in positions)
        halted=halted or risk_hit(equity)
        note="Sem entrada: evidência ausente ou inválida"
        if not halted and report is not None:
            try:
                if report["capital_brl"]!=w["initial_brl"]:
                    raise ValueError("Capital divergente")
                plan=plan_allocations(report,markets,rate,minimums,now)
                note="Plano avaliado; nenhuma entrada elegível"
            except (ValueError,KeyError,TypeError,OverflowError):
                plan=None
            if plan:
                conn.execute("UPDATE tp_forward_wallet SET evidence_json=? WHERE user_id=?",(json.dumps(report),user_id))
                exposure=sum(p["qty"]*prices[p["symbol"]] for p in positions)
                used={p["symbol"] for p in positions}
                for item in plan["decisions"]:
                    s=item["symbol"]
                    if item["status"]!="paper_candidate" or s in used:
                        continue
                    stop=item["stop_distance_pct"]/100
                    # Re-size from actual shared equity/cash, never from a hypothetical empty wallet.
                    budget=small_order_budget(equity,cash,exposure,stop,float(minimums[s]))
                    budget=min(budget,item["budget_usdt"])
                    if budget < float(minimums[s])/((1-stop)*(1-SLIPPAGE_RATE)):
                        continue
                    fee=budget*FEE_RATE
                    fill=prices[s]*(1+SLIPPAGE_RATE)
                    qty=budget/fill
                    cash-=budget+fee
                    exposure+=budget
                    used.add(s)
                    p={"symbol":s,"bot_id":item["id"],"qty":qty,"cost":budget+fee,
                       "stop":fill*(1-stop),"target":fill*(1+2*stop)}
                    positions.append(p)
                    conn.execute("""INSERT INTO tp_forward_positions
                        (user_id,bot_id,symbol,qty,cost,stop,target,mark) VALUES (?,?,?,?,?,?,?,?)""",
                        (user_id,p["bot_id"],s,qty,p["cost"],p["stop"],p["target"],prices[s]))
                    record(p["bot_id"],s,"BUY",qty,fill,fee,0,"Entrada virtual aprovada pelo gerenciador")
                    note="Entrada virtual registrada"
                    equity=cash+sum(p["qty"]*prices[p["symbol"]] for p in positions)
                    if risk_hit(equity):
                        halted=True
                        break
        if halted:
            for p in positions[:]:
                sell(p,"Circuit breaker")
            note="Carteira bloqueada por risco"
        equity=cash+sum(p["qty"]*prices[p["symbol"]] for p in positions)
        conn.execute("""UPDATE tp_forward_wallet SET cash=?,peak=?,day_start=?,day_utc=?,
            halted=?,enabled=?,last_candle=?,last_run=?,rate=? WHERE user_id=?""",
            (cash,max(peak,equity),day_start,day,int(halted),int(not halted),candle,stamp(now),rate,user_id))
        conn.execute("INSERT INTO tp_forward_cycles VALUES (?,?,?,?,?,?)",
                     (user_id,candle,equity,cash,stamp(now),note))
        conn.commit()
        return note
    finally:
        conn.close()


def run_forward_cycle(db_conn,user_id):
    conn=db_conn()
    try:
        w=conn.execute("SELECT * FROM tp_forward_wallet WHERE user_id=?",(user_id,)).fetchone()
        if not w or not w["enabled"] or w["halted"]:
            return "disabled"
        report=json.loads(w["evidence_json"]) if w["evidence_json"] else None
        capital=w["initial_brl"]
    finally:
        conn.close()
    # A failed refresh does not prevent exits when public prices remain available.
    try:
        if not report or (datetime.now(timezone.utc)-datetime.fromisoformat(report["created_at"])).total_seconds()>20*3600:
            report=run_intelligence_report(capital)
    except Exception:
        report=None
    markets=fetch_markets()
    try:
        rate,minimums=fetch_constraints()
    except Exception:
        rate,minimums,report=w["rate"],{},None
    return execute_forward(db_conn,user_id,markets,rate,minimums,report)

"""Exercise the integrated Flask routes and persistent database without network."""
import os
import sqlite3
import tempfile
import unittest
from functools import wraps
from unittest.mock import patch
from flask import Flask, session, jsonify
from trading_pro import register_trading_pro
from trading_forward import state


class TradingIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=os.path.join(self.tmp.name,"integration.sqlite")
        self.app=Flask(__name__)
        self.app.secret_key="isolated-integration-test"
        def login_required(fn):
            @wraps(fn)
            def wrapped(*args,**kwargs):
                if not session.get("user_id"):
                    return jsonify({"ok":False}),401
                return fn(*args,**kwargs)
            return wrapped
        register_trading_pro(self.app,login_required,self.connect)
        self.client=self.app.test_client()
    def tearDown(self):
        self.tmp.cleanup()
    def connect(self):
        conn=sqlite3.connect(self.path)
        conn.row_factory=sqlite3.Row
        return conn
    def login(self,uid=1):
        with self.client.session_transaction() as sess:
            sess["user_id"]=uid
            sess["trading_pro_csrf"]="token"
    def post(self,path,body):
        return self.client.post("/trading-pro/api/"+path,json=body,headers={"X-Trading-CSRF":"token"})
    def test_all_new_routes_require_login(self):
        for path in ("forward/status","adaptive/status"):
            self.assertEqual(self.client.get("/trading-pro/api/"+path).status_code,401)
        for path in ("forward/start","forward/settings","forward/cycle","adaptive/research","small-capital/run","intelligence/run","strategy-manager/run"):
            self.assertEqual(self.post(path,{}).status_code,401)
    def test_all_mutating_routes_require_csrf(self):
        self.login()
        for path in ("forward/start","forward/settings","forward/cycle","adaptive/research","small-capital/run","intelligence/run","strategy-manager/run"):
            self.assertEqual(self.client.post("/trading-pro/api/"+path,json={}).status_code,403)
    @patch("trading_forward.fetch_constraints",return_value=(5,{}))
    def test_wallet_lifecycle_and_user_isolation(self,_):
        self.login()
        self.assertFalse(self.client.get("/trading-pro/api/forward/status").json["state"]["exists"])
        response=self.post("forward/start",{"capital_brl":50})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json["state"]["equity_usdt"],10)
        self.assertFalse(response.json["state"]["wallet"]["enabled"])
        self.assertEqual(self.post("forward/settings",{"enabled":True}).status_code,200)
        self.assertEqual(self.post("forward/settings",{"enabled":False}).status_code,200)
        self.assertEqual(self.post("forward/cycle",{}).json["result"],"disabled")
        self.assertEqual(state(self.connect,1)["equity_usdt"],10)
        self.login(2)
        self.assertFalse(self.client.get("/trading-pro/api/forward/status").json["state"]["exists"])
    def test_forward_cron_requires_explicit_configuration_and_secret(self):
        url="/internal/trading-pro/forward-cron"
        with patch.dict(os.environ,{"TRADING_FORWARD_CRON_ENABLED":"0","TRADING_FORWARD_CRON_SECRET":""}):
            self.assertEqual(self.client.post(url).status_code,404)
        token="test-only-"+"x"*32
        with patch.dict(os.environ,{"TRADING_FORWARD_CRON_ENABLED":"1","TRADING_FORWARD_CRON_SECRET":token}):
            with patch("trading_forward.run_forward_batch") as batch:
                self.assertEqual(self.client.post(url).status_code,401)
                batch.assert_not_called()
                batch.return_value={"processed":0,"errors":0,"disabled_or_duplicate":0}
                response=self.client.post(url,headers={"Authorization":"Bearer "+token})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json["execution_mode"],"PAPER_ONLY")
                batch.assert_called_once_with(self.connect,limit=1)
    def test_forward_cron_no_opt_in_no_market_requests(self):
        token="test-only-"+"x"*32
        with patch.dict(os.environ,{"TRADING_FORWARD_CRON_ENABLED":"1","TRADING_FORWARD_CRON_SECRET":token}):
            with patch("trading_forward.fetch_markets") as fetch:
                response=self.client.post("/internal/trading-pro/forward-cron",headers={"Authorization":"Bearer "+token})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json["job"]["processed"],0)
                fetch.assert_not_called()
    def test_release_marker(self):
        from scripts.verify_trading_deployment import REQUIRED_VERSION
        result=self.client.get("/trading-pro/ping").json
        self.assertEqual(result["version"],REQUIRED_VERSION)
        self.assertEqual(result["execution_mode"],"PAPER_ONLY")

if __name__=="__main__":
    unittest.main()

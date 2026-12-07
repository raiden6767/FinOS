import random
import secrets
import unittest

import tests.test_finos as base
from finos.content import ASSETS
from finos.db import get_db
from finos.ledger import reconcile


TOUCHED = {}


class FuzzTest(unittest.TestCase):
    """Random trading sessions must never 500, overdraw cash, or unbalance the ledger."""
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def check(self, label):
        with self.app.app_context():
            db = get_db()
            self.assertTrue(all(not e for e in reconcile(db)), label)
            self.assertGreaterEqual(db.execute("SELECT MIN(cash) FROM users").fetchone()[0], 0, label)
            from finos.spot import available_cash  # noqa: PLC0415
            for row in db.execute("SELECT id, cash FROM users"):
                self.assertGreaterEqual(available_cash(db, row["id"], row["cash"]), 0, f"reserved more than cash: {label}")

    def test_random_sessions(self):
        syms = list(ASSETS)
        for seed in range(8):
            rnd = random.Random(seed)
            self.register(f"fuzz{seed}x")
            for step in range(150):
                s = rnd.choice(syms)
                stage = str(rnd.randint(0, 3))
                kind = rnd.choice(("buy", "sell", "limit", "stop", "depth", "short", "cover", "opt", "write", "spread",
                                   "strat", "adv", "ipo", "alert", "fund", "advance", "advance", "close"))
                u = rnd.choice(("1", "2", "0.5", "10", "100", "0", "-1", "abc", "9999999"))
                if kind in ("opt", "write"):
                    from finos.derivs import VOL, strikes  # noqa: PLC0415
                    s = rnd.choice([a for a in ASSETS if ASSETS[a].kind in VOL])
                    strike = str(rnd.choice(strikes(ASSETS[s], int(stage)) + [1234]))
                if kind in ("buy", "sell"):
                    r = self.post(f"/markets/{s}", side=kind, order_type="market", units=u, stage=stage, order_id=secrets.token_hex(16))
                elif kind in ("limit", "stop"):
                    r = self.post(f"/markets/{s}", side=rnd.choice(("buy", "sell")), order_type="limit" if kind == "limit" else "stop_market",
                                  limit_price=rnd.choice(("100.00", "5.00", "x")), stop_price="100.00", units=u, stage=stage,
                                  order_id=secrets.token_hex(16), tif=rnd.choice(("gtc", "day", "ioc")))
                elif kind == "depth":
                    r = self.post(f"/markets/{s}/depth", side=rnd.choice(("buy", "sell")), units=u, stage=stage,
                                  tif=rnd.choice(("IOC", "FOK")), order_key=secrets.token_hex(16))
                elif kind in ("short", "cover"):
                    r = self.post("/shorts", action=kind, symbol=s, units=u)
                elif kind == "opt":
                    r = self.post("/options/trade", underlying=s, kind=rnd.choice(("call", "put")), strike=strike,
                                  expiry=str(rnd.randint(1, 3)), contracts=rnd.choice(("1", "5", "0", "500")), action=rnd.choice(("buy", "sell")))
                elif kind == "write":
                    r = self.post("/options/write", underlying=s, kind=rnd.choice(("call", "put")), strike=strike,
                                  expiry=str(rnd.randint(1, 3)), contracts=rnd.choice(("1", "5", "0", "500")), action=rnd.choice(("open", "close")))
                elif kind == "spread":
                    r = self.post("/options/spread", underlying=s, kind=rnd.choice(("call|0", "put|0", "call|1", "put|1")),
                                  expiry=str(rnd.randint(0, 4)), contracts=rnd.choice(("1", "3", "0")), width=rnd.choice(("1", "2", "9")),
                                  action=rnd.choice(("open", "close")), id=str(rnd.randint(0, 5)))
                elif kind == "strat":
                    r = self.post("/options/strategy", underlying=s, strategy=rnd.choice(("straddle", "strangle", "x")),
                                  expiry=str(rnd.randint(0, 4)), contracts=rnd.choice(("1", "50")))
                elif kind == "adv":
                    r = self.post(f"/markets/{s}/advanced", kind=rnd.choice(("trailing", "oco")), units=u, trail="5", take="999", stop="1")
                elif kind == "ipo":
                    r = self.post(f"/ipo/{rnd.choice(('NVRA', 'ORBT', 'LUMA', 'QBIT'))}", shares=u, action=rnd.choice(("subscribe", "cancel")))
                elif kind == "alert":
                    r = self.post("/alerts", symbol=s, direction=rnd.choice(("above", "below")), price=rnd.choice(("100.00", "0", "q")))
                elif kind == "fund":
                    r = self.post("/funding", action=rnd.choice(("deposit", "withdraw")), amount=rnd.choice(("100", "5000", "0", "-5", "99999999")))
                elif kind == "close":
                    r = self.post("/portfolio/close-session")
                else:
                    r = self.post("/portfolio/advance", stage=stage)
                self.assertLess(r.status_code, 500, f"seed {seed} step {step} {kind} {s} {u}")
                self.check(f"seed {seed} step {step} {kind} {s} {u}")
            with self.app.app_context():
                for t in ("positions", "short_positions", "option_positions", "option_spreads", "option_writes", "spot_limits", "ipo_subscriptions"):
                    try:
                        TOUCHED[t] = TOUCHED.get(t, 0) + get_db().execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    except Exception:
                        pass
        print("rows at end of sessions:", TOUCHED)


if __name__ == "__main__":
    unittest.main()

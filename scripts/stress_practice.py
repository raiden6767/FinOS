"""Exercise a temporary, populated wallet and verify recovery. Run via python -m scripts.stress_practice."""

import secrets
from statistics import median
from time import perf_counter
from finos.backup import verify_recovery
from finos.content import ASSETS
from finos.db import get_db
from finos.equity import mark_equity
from finos.spot import execute_fill, wallet, total_cents
from tests.test_finos import FinOSTest


def run():
    fixture = FinOSTest()
    fixture.setUp()
    try:
        fixture.register()
        with fixture.app.app_context():
            db = get_db()
            uid = db.execute("SELECT id FROM users").fetchone()[0]
            assets = [
                asset for asset in ASSETS.values() if asset.listed(0) and total_cents(asset.price(0), 1) > 0
            ]
            with db:
                for i in range(1000):
                    asset = assets[i] if i < len(assets) else ASSETS["AAPL"]
                    execute_fill(
                        db,
                        wallet(db, uid),
                        uid,
                        secrets.token_hex(16),
                        asset,
                        "buy",
                        1,
                        asset.price(0),
                        0,
                        False,
                        immediate_order_type="market",
                    )
                    mark_equity(db, uid, "fill")
            print(f"1000 fills, {len(assets)} positions")
        for path in ["/portfolio", "/orders", "/practice-hub", "/agent"]:
            times = []
            for _ in range(25):
                start = perf_counter()
                response = fixture.client.get(path)
                assert response.status_code == 200
                times.append((perf_counter() - start) * 1000)
            print(f"{path} median {median(times):.1f} ms, max {max(times):.1f} ms")
        verify_recovery(fixture.path)
        print("Reconciliation and recovery passed")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    run()

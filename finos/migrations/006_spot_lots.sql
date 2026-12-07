CREATE TABLE spot_lot_matches (
    sell_id INTEGER NOT NULL REFERENCES trades(id),
    buy_id INTEGER NOT NULL REFERENCES trades(id),
    units INTEGER NOT NULL CHECK (units > 0),
    cost INTEGER NOT NULL CHECK (cost >= 0),
    proceeds INTEGER NOT NULL CHECK (proceeds >= 0),
    PRIMARY KEY (sell_id, buy_id),
    CHECK (buy_id < sell_id)
);

CREATE INDEX spot_lots_by_purchase ON spot_lot_matches (buy_id);
CREATE INDEX spot_trade_lot_order ON trades (user_id, symbol, side, id);

CREATE TRIGGER spot_lots_scope BEFORE INSERT ON spot_lot_matches
WHEN NOT EXISTS (
    SELECT 1 FROM trades b JOIN trades s ON s.user_id = b.user_id AND s.symbol = b.symbol
    WHERE b.id = NEW.buy_id AND s.id = NEW.sell_id AND b.side = 'buy' AND s.side = 'sell'
)
BEGIN
    SELECT RAISE(ABORT, 'Lot allocations must use purchases and sales for the same user and instrument');
END;

CREATE TRIGGER spot_lots_immutable_update BEFORE UPDATE ON spot_lot_matches
BEGIN
    SELECT RAISE(ABORT, 'Settled lot allocations are immutable');
END;

CREATE TRIGGER spot_lots_immutable_delete BEFORE DELETE ON spot_lot_matches
BEGIN
    SELECT RAISE(ABORT, 'Settled lot allocations are immutable');
END;

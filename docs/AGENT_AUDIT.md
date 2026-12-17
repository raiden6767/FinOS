# FinOS agent audit

Baseline is the working tree through migration 52, including the uncommitted tutor and trading changes. Inventory covers the Flask factory and blueprints, 52 SQL migrations, 34 test modules, Jinja, JavaScript and React islands. The prior passing suite did not verify autonomous execution.

| Area | Finding before this change | Decision |
|---|---|---|
| Sessions, CSRF, virtual wallet | Working account checks and cent ledger. Signed confirmations expire. | Reuse handlers and revalidate inside transactions. |
| Spot, options, historical data | Spot matching, FIFO, settlement and replay services exist. Derivatives and exchange coverage differ by mode. | Isolate demos. No brokerage access. |
| Replay, labs, calculators, learning | Working services and local fixtures. Limited help coverage. | Derive routes from Flask and bind tutorial targets. |
| Tutor dock and lesson prompts | Duplicated knowledge, eager account snapshots, DOM capture, full tool lists, stale conversation after navigation | Centralize selection, minimize before transmission. |
| API credentials | Plaintext in SQLite and old backups. | Authenticated encryption and a separate local key. |
| Activity and memory | Partial event history, no retention control or deletion boundary | Explicit preferences and separate memory. |
| Model loop | Bounded rounds but missing scoped tool validation, usage and diagnostics | Typed allowlists and request budgets. |
| Actions | Signed manual proposals. No isolated agent demo or constrained delegation. | Separate recipes, grants and audit records. |
| UI | Same-page positional walkthroughs fragile across navigation. Automatic tick updates independent of tutor. | Route-bound guides and task status. |
| Provider availability | Public data connectivity and credentials vary. | Test with local mocks and bundled observations. Never substitute simulated quotes for missing sourced quotes. |

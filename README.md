# Destila Plan Readiness

How much of this month's plan will really get built, and what to chase first.

## Run

1. Copy the take-home `data/` folder (with `tables/`) into this folder. It is git-ignored.
2. `docker compose up --build`
3. Open http://localhost:8000 straight away.

**What happens at start, and how long it takes.** The website opens as soon as the data is
loaded. Until a month is worked out it shows a "Calculating, please wait" page with a
progress bar per month, and it opens the month by itself when it is ready. December is worked
out first, alone, so it gets the whole machine; then January, November and October are worked
out side by side. Each month is saved in the database, so after that every screen opens in
under a second and the what-if takes about 0.2 seconds.

Measured times, from an empty database:

| How it was run | Website opens | December ready | All months ready |
|---|---|---|---|
| `docker compose up --build`, Windows laptop | 22 s | about 3.5 min | about 8.5 min |
| Postgres, the same steps the Docker image runs (load, then the server), 4-core Linux | about 1 s after the data load | 32 s | 80 s |
| `python run_local.py`, 4-core Linux, SQLite | 11 s (includes install and tests) | 41 s | 90 s |

The speed-ups change no result: every number of every month (plan lines, all 200 simulated
months, chase list, start-now list, parts) was compared with the saved numbers from before
the change and is identical. What changed: parts and arrival tables are grouped with numpy
instead of pandas, tables learned from history are worked out once and reused, the day-by-day
loop skips order lines that cannot change, and random numbers are drawn in batches (the
random stream is rewound so each draw gets exactly the same number as before).

Without Docker (no Postgres needed, uses a SQLite file):
`python run_local.py` (or `python run_local.py C:\path\to\data`). Works on Windows too.
It installs the Python packages, builds the screens if Node.js is installed, loads the data,
runs the tests, then serves http://localhost:8000 at once and works out the months in the
background, the same way as Docker.
Add `--backtest` to also print the back-tests (several minutes more).
On a fresh start the 7 screen tests are skipped because no month is saved yet; once all
months show, run `cd backend` and `python -m pytest -q` again and all 26 pass.

## Screens

Month -> day -> order -> product (parts) -> PO -> supplier. Click a day bar, an order
row, a product row, a PO or a supplier to go one level down; the breadcrumb goes back.
Screenshots are in `docs/screenshots/`.

Every screen reads the same saved forecast (`app/snapshot.py`): units are rounded once
per plan line, and a day, an order, a product and the month are sums of those lines, so
the same number is the same everywhere (checked in `tests/test_screens.py`).

**Chase list.** For each order that will miss units, every blocking part becomes a job
(approve a PO, chase a supplier, raise a PO, finish a quality check). The order is re-run
in all 200 saved simulated months with the job done today; "gain N units" is the average
extra units built by month end. "Done today" is realistic (`app/actions.py`):
- approve a PO: the parts then take the supplier's usual time from approval to usable parts;
- chase a supplier: the parts arrive in 7 days, then the usual quality check;
- raise a PO: the usual time from raising a PO to usable parts, for the shortfall only;
- finish a quality check: usable today.
A job never makes parts later than the forecast already had them. If no single job gains
even half of what doing them all would, the jobs needed together (at most 3) are one item:
the order and units gained as the title, then one job per line with its owner, most
important first. Plan lines for a product the order never asked for (SO-128) are listed
separately as plan mistakes, not chased.

**What-if.** The order screen's button runs the same jobs. The What-if screen lets you pick
an order, then a PO, a part in QC or a part with no PO, and the day it could be usable,
and shows the month score and the order before and after. Only that order is re-run
(about 0.2 s): orders never share parts in the simulation.

**Can we trust this?** The back-test on five dates (only data known on each date), the
orders we got most wrong on 1 Nov and why, whether the chances are honest, and errors by
product. It usually runs about 5 points low. Calculated by `python -m app.trust`
(about 8 minutes) into `backend/app/results/trust.json`, which ships with the code.

**Months.** The picker shows October to January, all as of 15 Dec. October and November
are over: their numbers are what was really built by month end (48.7% and 52.8%, the same
as the back-test). January's plan is a DRAFT and is marked so. Its screen adds "Start now":
for each January order and part, approve the parts list, approve a waiting PO, or raise a
PO for what stock, open POs and QC don't cover, with the last safe day = first January
build that needs it minus the time 8 in 10 past POs beat (that supplier if it has 10+
deliveries, else its lane, else all).

**If you chase only one thing.** Above the top 3: the single job that gains the most units
on its own.

**Data problems.** Each kind of problem found while loading, how many rows, two examples
and what we did (from the `data_issues` table).

**Inbox (bonus).** `data/bonus/value_chain_inbox.csv`, grouped customer › order › product ›
part, with stage / owner / supplier / severity filters, search, counts per stage and owner,
a CEO view (value at risk by customer and owner) and a buyer view (mine, most urgent, which
supplier to call first). value_at_risk is repeated on every part row of a product, so every
total counts it once per order and product. Each row is checked against our own tables
(`app/inbox.py`); 68 rows don't match (44 usable quantities, 12 rows on cancelled SO-113,
12 on SO-128's plan mistake) and are marked.

## API

- `/api/status`   which months are worked out (the "Calculating" page reads this); a month not ready yet answers 503
- `/api/month?month=2026-12&as_of=2026-12-15`   month screen
- `/api/day/2026-12-16`, `/api/order/SO-170`, `/api/order/SO-170/product/CH-75-AS`,
  `/api/po/PO-5247`, `/api/supplier/V05`   drill-down
- `POST /api/whatif` `{"so_id": "SO-170", "actions": [{"kind": "approve", "po_id": "PO-5247"}]}`
  or `{"kind": "date", "source": "PO-5247-1", "date": "2026-12-20"}`; `/api/whatif/orders`, `/api/whatif/options/SO-170`
- `/api/trust`   the back-test results
- `/api/months`, `/api/data-problems`, `/api/inbox`
- `/api/score?month=2026-12&as_of=2026-12-15&model=F`   fresh calculation (about 30 seconds)
- `/api/backtest?month=2026-11&model=F`   score as of 1 Nov using only data known then, vs real builds
- `/api/data-issues`

## How the score works

A product can only be built from parts that passed quality check. The engine
simulates the rest of the month day by day: parts usable today, plus parts as the
supply model expects them; each working day it builds every due plan line (oldest
first, never early) as far as its scarcest part allows. Score = planned units of the
month built by month end, with "built on the planned day" beside it and the rupee
value at risk next to both.

- `app/load.py`     CSV -> Postgres (`raw` as delivered, `core` cleaned) + `core.data_issues`
- `app/asof.py`     what was known on a date (PO status and qty received rebuilt from dated rows)
- `app/allocate.py` builds go to the oldest open plan line, across months
- `app/engine.py`   the day-by-day simulation; model A = trust promised dates
- `app/supply.py`   learned supply models: L = supplier lead times, G = L + approval gate,
                    H = G with daily arrival chances learned from all POs (open ones included),
                    F = H + POs not raised yet
- `app/forecast.py` 200 simulated months, each on a resampled history -> expected units
                    per line and a 10-90% range
- `app/backtest.py` forecast vs actual, plus a hindsight check of the simulation
- `app/snapshot.py` calculate the frozen forecast (model F, 200 months, seed 0) once and save it;
                    what-if re-runs one order
- `app/chase.py`    the chase list: units gained if an action is done today; joint actions; plan mistakes
- `app/actions.py`  what "done today" means for each job (shared by chase list and what-if)
- `app/trust.py`    the "can we trust this" back-test results
- `app/startnow.py` January (draft): what to start now and the last safe day
- `app/inbox.py`    the Value Chain Inbox, checked against our data
- `app/drill.py`    month / day / order / product-parts / PO / supplier screens from the snapshot

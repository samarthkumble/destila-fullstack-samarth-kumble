# Ideas tried and dropped

Each was tested on the back-test dates (1 Oct, 15 Oct, 1 Nov, 15 Nov) using only data known at the time.

## Missing parts of one order arrive together — not proven
Idea: when an order waits on several open POs, they tend to arrive together, so treating
each PO separately underestimates the chance the whole order can be built.

Test: 246 cases of an order waiting on 2+ open PO lines.
- All missing parts arrived within the month: 16% observed vs 9% expected by score F.
  But F is a little pessimistic on every PO (61% of open lines arrived vs 55% expected),
  which explains part of this gap on its own.
- Direct test with no model: how often two open lines of the same order agree (both arrive
  or both don't) vs random pairs. Observed 0.552, expected if independent 0.544
  (95% of shuffles reach up to 0.555; p = 0.11).
Result: not proven. Dropped.

## Parts arrive faster just before the build date — not proven
Idea: buyers chase harder in the week before a build, so a PO speeds up near its build date.

Test: share of open PO lines that arrived in the next 7 days, by days until the first build that needs them.
| Days to build | Lines | Arrived in 7 days | F expected |
|---|---|---|---|
| Build date passed | 81 | 25% | 20% |
| 1-7 days | 48 | 35% | 20% |
| 8-14 days | 76 | 22% | 19% |
| 15-30 days | 225 | 21% | 20% |
| 30+ days | 909 | 25% | 20% |
The 1-7 day group looks faster, but it is only 48 lines, the pattern reverses for POs under
30 days old, and over the whole month there is no difference (50% arrived vs 52% expected).
Result: not proven. Dropped.

## Earlier versions replaced by F
- A (trust promised dates): reads 10-38 points too high.
- L, G (lead times learned only from POs that arrived): too high on every date; old stuck POs looked about to arrive.
- H (daily arrival chance, open POs counted): kept inside F.

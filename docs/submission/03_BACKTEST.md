# Back-test

**Main result: as of 1 November, using only data known then, the score said 46.4% (likely
38% to 55%) of November's plan would be built by 30 Nov. Actually 52.8% was built (11,520 of
21,800 units). That is 6.5 points low, and inside the range.**

## How it was tested

- On each as-of date, every table is rebuilt as it was that day: PO status, quantity received
  and quality checks come from the dated rows. Supplier history is learned only from rows dated
  before that day.
- "Actual" = units built for the month's plan lines by month end. Builds go to the oldest plan
  line first, so leftovers from last month don't count.
- Product error = sum over products of |forecast − actual|, divided by planned units. Too high
  and too low can't cancel out in this number.
- Nothing was tuned to match the actuals. Every version uses the same settings: 200 runs,
  each learned on a resampled history, seed 0.

## How the score changed from A to F (as of 1 Nov, actual 52.8%)

| Version | What it adds | November forecast | Range | Error | Product error | October forecast (actual 48.7%) |
|---|---|---|---|---|---|---|
| A | Trust the supplier's promised date | 74.3% | (one number) | +21.4 pts | 28.7% | 59.1% |
| L | Supplier lead times from past POs that arrived | 66.2% | 60% to 71% | +13.4 pts | 21.5% | 52.9% |
| G | L + approval works as a gate | 63.5% | 56% to 71% | +10.7 pts | 18.3% | 49.5% |
| H | Daily arrival chance learned from all POs, open ones too | 45.2% | 38% to 53% | −7.7 pts | 19.0% | 35.7% |
| **F** | H + POs not raised yet | **46.4%** | **38% to 55%** | **−6.5 pts** | **17.5%** | 36.6% |

## What each step fixed

- **A → L.** A believed every promise, but 81% of arrived PO lines came after their promised
  date. L uses each supplier's real times. November dropped from 74.3% to 66.2%.
- **L → G.** POs that waited over 14 days for approval arrived a median of 1 day after
  approval. So the wait doesn't start at approval; approval is a gate. November dropped to 63.5%
  and the product error fell from 21.5% to 18.3%.
- **G → H.** G learned only from POs that had arrived, so an old stuck PO looked about to
  arrive. Example: CH-60-BB in November. SO-126 waited on PO-4217 (approved 17 Aug, still not
  received). A said 786 units and G said 719; 0 were built. H asks: for a PO already this old,
  what is the chance it comes today? Open POs count too. H says 173 for CH-60-BB, F says 189.
  This was the biggest single fix, but it overshot: the month went from too high to too low.
- **H → F.** Adds the chance that a missing PO gets raised. It is a small effect: only 14
  (Oct) and 4 (Nov) PO lines were raised in-month for plan orders. November rose from 45.2%
  to 46.4% and the product error fell to 17.5%. F was frozen here.

The first range (H, 200 runs on one history) was too narrow: October's real 48.7% was outside
31% to 40%. Learning each run on a resampled history widened it to 29% to 44%.

## Two months are too few, so F was also tested on three more dates

| As of | Forecast F | Range | Actual | Error | Inside range | Product error | Promised dates (A) |
|---|---|---|---|---|---|---|---|
| 1 Oct | 36.6% | 29% to 44% | 48.7% | −12.0 pts | no | 18.5% | 59.1% |
| 15 Oct | 48.3% | 44% to 53% | 48.7% | −0.4 pts | yes | 8.8% | 76.4% |
| 1 Nov | 46.4% | 38% to 55% | 52.8% | −6.5 pts | yes | 17.5% | 74.3% |
| 15 Nov | 45.0% | 38% to 52% | 52.8% | −7.8 pts | no | 16.7% | 76.0% |
| 1 Dec (builds up to 14 Dec) | 30.4% | 25% to 37% | 30.9% | −0.5 pts | yes | 7.9% | 69.3% |

Built on the planned day, as of 1 Nov: F 35.3% vs actual 34.4%.

## Where it is still wrong

- **It runs low.** It was below the actual on all 5 dates, by 5.4 points on average. A was too
  high on all 5 dates, by 10 to 38 points.
- **The range is too narrow.** It should hold 8 times in 10. It held 3 times in 5.
- **Some products miss by a lot** (as of 1 Nov):

  | Product | Planned | Forecast F | Actual |
  |---|---|---|---|
  | CH-75-AB | 3,600 | 1,074 | 2,130 |
  | CH-75-BS | 2,150 | 816 | 1,520 |
  | CH-75-AS | 1,000 | 132 | 850 |
  | CH-60-BB | 950 | 189 | 0 |

- **October from the 1st is the worst date (−12 points).** CH-60-BB: forecast 101, actual 1,330.
  The stuck POs for SO-101 and SO-107 all came in October. F treats each PO on its own. We
  tested whether missing parts of one order arrive together, and it was not proven: two open
  lines of one order agree 55.2% of the time vs 54.4% if they were independent (p = 0.11).
  So we did not add it.
- **What we changed because of all this:** the app says on the "Can we trust this?" page that
  the score usually runs about 5 points low and that the range held 3 of 5 times.

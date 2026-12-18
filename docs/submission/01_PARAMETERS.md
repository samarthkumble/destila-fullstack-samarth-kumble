# Score parameters

**The score:** the share of the month's planned units we expect to be built by month end.
December as of 15 Dec: **39%** (likely 33% to 45%), which is 9,765 of 24,950 planned units.
"Built on the planned day" is shown smaller, on the day page.

How it is calculated: the app steps through the rest of the month one day at a time. Each
working day it builds every plan line that is due, as far as its parts allow. Parts arrive on
days drawn from supplier history. This is done 200 times (200 possible months), and the score
is the average.

All of the following parameters together are the final version, called **F**. It is frozen,
and every number in the app comes from the same run (200 runs, seed 0).

## Parameters used

| # | Parameter | What it is and why it matters | How it is calculated | Data used |
|---|---|---|---|---|
| 1 | Plan frozen on day 1 | The month is judged against the plan as it was on the 1st, so the target does not move. | Final plan lines with a build date in the month. January uses the draft plan and is marked DRAFT. | production_plan |
| 2 | Units, not rupees | Units are the headline because SO-128 has 800 planned units with no price; a rupee score would hide them. | Sum of units per plan line. Rupees at risk = units we expect to miss × sales price, shown beside the score. | production_plan, sales_order_lines |
| 3 | Usable stock today | Only parts that passed quality check can be built with. | Parts that passed QC, minus parts already used by builds, kept per order and part. | receipts, production_actuals, bom |
| 4 | All parts together | A product can only be built when every part is there. One missing part blocks it. | In each run, a line is built only up to its scarcest part (no "weakest part" shortcut). | bom |
| 5 | Build rules | Matches how the factory works in the data. | Monday to Saturday (no Sunday builds in the data); oldest plan line first; never earlier than its plan date. | production_actuals |
| 6 | Small parts always there | 10 small parts (for example RM-CRD-0001) were never bought on a PO, so there is no history for them. | Assumed always available. | bom, purchase_order_lines |
| 7 | Only ordered quantity comes | 302 order-part pairs were ordered at 80% of what the order needs. | Only the open quantity on POs counts as coming. The rest shows on the chase list. | purchase_order_lines |
| 8 | Approval wait | Most deliveries wait for approval, but not all: 104 of 2,196 deliveries were booked before their PO was approved, and 8 came on POs never approved. The model treats approval as a gate: POs that waited over 14 days for approval arrived a median of 1 day after it. It does not predict deliveries before approval (see Limits). | Daily chance of approval for a PO of this age, learned from all POs. | purchase_orders |
| 9 | Delivery wait | The main driver: 81% of arrived PO lines came after their promised date. | Parts are usable at the later of (PO date + supplier time) and (approval + usual gap). Each wait is a daily chance for a PO already this old, learned from all POs, open ones included. That way a very old PO does not look about to arrive. For each age it uses the supplier's own POs if at least 20 of them got that old, else the lane (domestic/import), else all POs. Where fewer than 20 POs ever got that old, one long-run chance is used. | purchase_orders, purchase_order_lines, receipts |
| 10 | Quality check wait | Delivered parts wait for QC before use. | Days from booking to QC, from past receipts. Waiting receipts pass in full. | receipts |
| 11 | POs not raised yet | Some needed parts have no PO yet. In the back-test only 14 (Oct) and 4 (Nov) PO lines were raised in the month for plan orders, so this is small. | Daily chance that a buyer raises the PO, counted from the sales order date, then the same waits as #8 to #10. | sales_orders, purchase_order_lines |
| 12 | Range | One number hides the risk. | Each of the 200 runs learns from a resampled history (POs drawn again with replacement). Range = 10th to 90th percentile. | same as above |
| 13 | Leftovers kept apart | Builds for last month's plan should not make this month look better. | Builds go to the oldest open plan line first, across months. Units built for earlier plans are shown separately: 3,954 for December. | production_plan, production_actuals |
| 14 | Data known at the as-of date only | A fair back-test. | Every table is rebuilt from dated rows: PO status, quantity received and QC as they were on that day. | all tables |

## Our own ideas (not in the brief)

The brief asks the questions (how fast suppliers really deliver, whether an old PO is stuck,
whether parts on one truck arrive together). These answers and additions are ours:

- **Only the ordered quantity counts.** 302 order-part pairs were ordered at 80% of need; the
  missing 20% is never assumed to come, and becomes a chase job.
- **Stuck POs get a daily chance by age**, learned from all POs including the ones still open.
  An old PO is not "about to arrive". This was the biggest single fix in the back-test.
- **Approval is a gate**, not the start of the supplier's clock.
- **POs not raised yet** get a chance of being raised, then the normal waits.
- **Jobs needed together** become one chase item (for example SO-170 needs two POs), ranked by
  units really gained, with realistic waits (approve, chase = 7 days, new PO).
- **Last safe day** for January: first build that needs the part minus the wait that 8 in 10
  POs beat.
- **Repeated build rows are kept** as real batches, and **builds go to the oldest plan line
  first**, so last month's leftovers don't inflate this month.
- **Range from a resampled history**, so the range includes "history could have been different".

## Limits

- **It runs low:** below the actual on all 5 back-test dates, by 5.4 points on average.
- **The range is too narrow:** it should hold 8 times in 10, it held 3 times in 5.
- **Rejected parts in new deliveries are not predicted.** Open PO quantity is assumed to arrive
  in full and pass quality check; deliveries already waiting for QC also pass in full.
- **Small parts are assumed always there** (10 parts never bought on a PO).
- **Deliveries before approval are not predicted** (104 in the data happened that way).
- **Each PO is treated on its own.** If the stuck parts of one order are released together, the
  model misses it (October as of 1 Oct, −12 points). We tested this and it was not proven.
- **Plan changes after the 1st are not predicted.** The month is scored against the plan as it
  was on day 1.

## Chase list and what-if (same engine)

| Parameter | Value | Why |
|---|---|---|
| Units gained | Extra units built by month end if the job is done today, averaged over the same 200 runs | Ranks jobs by real effect |
| Approve a PO | Parts usable after the supplier's usual wait after approval | Approval alone doesn't deliver parts |
| Chase a supplier | Parts arrive in 7 days, then the usual QC wait (written on screen) | A simple, stated assumption |
| Raise a new PO | The usual new-PO time, for the shortfall only | Same history as #9 |
| Jobs needed together | If the best single job gains under 50% of "do all jobs", jobs are grouped into one item, up to 3 | For example, SO-170 needs two POs |
| Plan mistakes | SO-128 builds CH-60-BB but ordered CH-75-AB; shown separately, not as a chase item | Fix the plan, not the parts |
| January "start now" | Last safe day = first January build − the wait that 8 in 10 POs beat (supplier if 10+ POs, else lane, else all) | 224 jobs, 97 already past their safe day |

## Tried and dropped

Each was back-tested with data known at the time only, and nothing was tuned to match the actuals.

| Idea | Result | Why dropped |
|---|---|---|
| A: trust the promised dates | Nov as of 1 Nov: 74.3% vs actual 52.8% | 81% of arrived lines came late. 10 to 38 points too high. |
| Rupee score as the headline | Not built | SO-128's 800 units have no price and would disappear. |
| Remove repeated build rows as duplicates | Was wrong | They are real batches. The stock drops match for 168 of 168 order-part pairs only when they are kept. |
| "The clock starts at approval" | Tested | Approval works as a gate instead (#8). |
| L: supplier lead times learned only from POs that arrived | Nov 66.2% (range 60% to 71%) | Old stuck POs looked about to arrive. |
| G: L + approval gate | Nov 63.5% (range 56% to 71%) | Too high on all 5 test dates (by 0.8 to 10.9 points), for the same reason. |
| Missing parts of one order arrive together | Not proven | 2 open lines of one order agree 55.2% of the time vs 54.4% if independent (p = 0.11). |
| Parts arrive faster near the build date | Not proven | 1 to 7 days before the build, 35% arrived in a week vs 20% expected, but that is only 48 lines. Over the month: 50% arrived vs 52% expected. |

H (daily arrival chances, open POs counted) was kept and is part of F.

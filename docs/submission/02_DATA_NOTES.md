# Data notes

The app checks all of these when it loads the data. The **Data problems** page shows each one
with its row count, examples and what we did.

| # | Problem | Where | Rows | Example | What we did |
|---|---|---|---|---|---|
| 1 | The same build appears more than once on a day. **It looks like a duplicate but isn't.** | production_actuals | 44 | 2026-10-15, SO-101, CH-60-BB, 150 appears twice (rows 32, 33) | Kept. They are separate batches on the same day. SO-144 CH-75-AB adds up to 1,200 (= plan) only with them, and 950 without. The stock drops match the builds for 168 of 168 order-part pairs only when they are kept. |
| 2 | PO lines copied twice | purchase_order_lines | 5 | PO-4266-1, PO-4250-1, PO-4184-1: exact copies | Second copy dropped |
| 3 | Plan still builds for a cancelled order | production_plan | 3 | PL-00823 to PL-00825: SO-113 is cancelled, but 100 × CH-60-AB is planned on each of 28, 29 and 30 Dec | Left out of the score; shown as a plan error |
| 4 | Plan builds a product the order never asked for | production_plan | 4 | PL-00819 to PL-00821: SO-128 ordered CH-75-AB, the plan builds CH-60-BB (800 units, no price) | Kept in the units score as missed; value shown as "no price"; listed as a plan mistake, not a chase item |
| 5 | Parts list (BOM) not approved | bom | 2 | CH-90-BC, HB-4B-BR still pending approval | Plan lines for these products score 0, with reason "BOM not approved" |
| 6 | POs order less than the order needs | purchase_order_lines | 302 order-part pairs | SO-101 / RM-BAF-60: needs 2,400, POs total 1,920 (80%) | Only the ordered quantity counts as coming; the chase list asks for the rest |
| 7 | More received than ordered | purchase_order_lines | 7 | PO-4421-1: ordered 255, received 256 | Kept as received |
| 8 | Delivered but not quality checked | receipts | 24 | GRN-01173: booked 13 Dec, no quality check yet | Counted as "in quality check", not usable yet |
| 9 | Delivery has no gate-entry date | receipts | 346 | GRN-00003, GRN-00004: gate_date empty | Booking (GRN) date used as the arrival date |
| 10 | Delivery booked before it reached the gate | receipts | 6 | GRN-00708: gate 16 Oct, booked 15 Oct | Booking date used |
| 11 | Delivery against a PO that was never approved | receipts | 8 | GRN-01295: PO-4800 never approved, stock booked 9 Dec | Stock counted; PO flagged |
| 12 | Delivery booked before its PO was approved | receipts | 104 | GRN-00003: booked 8 Aug, PO-4003 approved 10 Aug | Stock counted; flag only |
| 13 | Part price far below its usual price | purchase_order_lines | 156 | PO-4018-1: RM-VLV-0001 at Rs 233.60, under a fifth of its usual price | Part prices not used; value at risk uses sales prices |
| 14 | Part used but missing from stock snapshots | inventory_snapshots | 3 parts | RM-BKP-60, RM-ICH-0001, RM-MTB-75 | Usable stock worked out from receipts, QC and builds instead |
| 15 | Small parts never bought on a PO | bom | 10 parts | RM-CRD-0001, RM-DCT-0150, RM-KNB-0001 | Assumed always available |
| 16 | Order due before it was created | sales_orders | 2 | SO-145: created 7 Sep, due 29 Aug | Flag only |
| 17 | `qty_received` and PO `status` show today's values, not the values on the as-of date | purchase_order_lines, purchase_orders | all | In a back-test as of 1 Nov, a PO delivered in November must still look open, but the file already shows it received | For every as-of date, quantity received, status and QC are rebuilt from the dated rows |

## Bonus inbox (value_chain_inbox.csv, 518 rows)

- `value_at_risk` is the product's value repeated on every part row. Adding every row double
  counts, so every total counts it once per order and product: **Rs 34.8 crore** for 99 products.
- It is not the same as the month screen's Rs 13.5 crore. The inbox counts the full value of
  every planned unit from 15 Dec to 30 Jan of any product with a part problem. The month screen
  counts only December units that the forecast says will be missed.
- `planned_qty` is the plan from 15 Dec onward, and `build_date` is the next planned day.
- 68 rows don't match our own tables on the same date. Each is shown in the inbox:
  - 44: the usable quantity is different
  - 12: on cancelled order SO-113
  - 12: on SO-128, whose product is not on the order

## Checked and fine

- Builds versus parts: we fed the simulation the parts that really passed QC, on the days they passed. It
  reproduced actual builds within half a point: 49.0% vs 48.7% for October and 52.3% vs 52.8%
  for November. So the data is consistent, and the hard part is predicting when parts arrive.

// Types and formatting. Every number on every screen comes from the backend's ONE saved
// forecast (calculated once, 200 simulated months), so the same number is the same everywhere.

export type Totals = {
  planned: number; built: number; still_expected: number; will_miss: number; expected: number;
  score: number | null; rupees_at_risk: number; unpriced_units_at_risk: number;
};
export type Day = Totals & { build_date: string };
export type Action = {
  action: string; owner: string | null; reason: string; kind: string; assumes: string; po_id: string | null;
  supplier: string | null; supplier_id: string | null; parts: string[]; part_names: string[];
};
/** What the what-if re-run is told: an action from the chase list, or parts usable on a date. */
export type WhatIfAction =
  | { kind: "approve" | "chase"; po_id: string }
  | { kind: "new_po" | "qc"; parts: string[] }
  | { kind: "date"; source?: string; rm_code?: string; qty?: number; date: string };
export type ChaseItem = {
  so_id: string; title: string; together: boolean; units_gained: number; units_if_all_done: number;
  owners: string[]; actions: Action[];
};
export type PlanMistake = {
  so_id: string; fg_code: string; ordered: string; planned: number; will_miss: number; action: string; owner: string;
};
export type MonthView = Totals & {
  month: string; as_of: string; draws: number; score_low: number; score_high: number; catch_up_units: number;
  days: Day[]; chase: ChaseItem[]; plan_mistakes: PlanMistake[];
  best_single: ChaseItem | null; draft: boolean; past: boolean; start_now: StartNow[];
};
export type StartNow = {
  so_id: string; kind: "bom" | "approve" | "raise"; action: string; po_id?: string; owner: string; need_day: string;
  last_safe_day: string; products: string[]; units: number; wait_days: number; late: boolean; days_left: number;
};
export type DataProblem = { code: string; title: string; table: string; rows: number; action: string;
  examples: { record: string; detail: string }[] };
export type DayRow = Totals & { so_id: string; fg_code: string; product: string; why: string | null };
export type DayView = Totals & { date: string; as_of: string; month: string; past: boolean; on_day: number; rows: (DayRow & { on_day: number })[] };
export type ProductRow = Totals & { fg_code: string; product: string; ordered: boolean };
export type OrderView = Totals & {
  so_id: string; month: string; as_of: string; customer?: string; due_date?: string; salesperson?: string;
  days: Day[]; products: ProductRow[]; chase: ChaseItem[]; plan_mistakes: PlanMistake[];
};
export type PartRow = {
  rm_code: string; part: string; qty_per_unit: number; consumable: boolean; needed: number; usable_now: number;
  waiting_qc: number; on_open_po: number; expected_by_month_end: number | null; chance_enough: number | null;
  reason: string | null; units_held: number; units_short: number;
  pos: { po_id: string; po_line_id: string; supplier: string; supplier_id: string }[];
};
export type ProductView = Totals & {
  so_id: string; fg_code: string; product: string; month: string; as_of: string; bom_status: string;
  days: Day[]; parts: PartRow[];
};
export type POView = {
  po_id: string; so_id: string; supplier: string; supplier_id: string; lane: string; buyer: string;
  created: string; approved: string | null; status: string; approver: string | null; month: string; as_of: string;
  lines: { po_line_id: string; rm_code: string; part: string; qty: number; received: number; passed_qc: number;
    waiting_qc: number; promised_date: string; chance_by_month_end: number | null; units_held: number }[];
  receipts: { receipt_id: string; po_line_id: string; arrived: string; qty: number; checked: string | null;
    passed: number | null; rejected: number | null }[];
  chase: ChaseItem[];
};
export type SupplierView = {
  supplier_id: string; supplier: string; lane: string; country: string; as_of: string; month: string; po_lines: number;
  history: { lines_arrived: number; share_late: number | null; median_days_late: number; median_lead_days: number | null;
    share_passed_qc: number | null };
  open_lines: { po_id: string; po_line_id: string; so_id: string; part: string; open_qty: number; promised_date: string;
    approved: boolean; chance_by_month_end: number; units_held: number; this_month: boolean }[];
};
export type WhatIfResult = {
  still_short?: { rm_code: string; part: string; short: number; reason: string }[];
  so_id: string; order_planned: number; order_expected_before: number; order_expected_after: number;
  month_expected_before: number; month_expected_after: number;
  score_before: number; score_after: number; score_low_before: number; score_high_before: number;
  score_low_after: number; score_high_after: number;
};
export type WhatIfOrder = Totals & { so_id: string };
export type WhatIfOptions = Totals & {
  so_id: string; as_of: string; month: string;
  pos: { po_id: string; supplier: string; approved: boolean;
    lines: { po_line_id: string; part: string; open_qty: number; promised: string; forecast_date: string | null; chance: number }[] }[];
  qc: { receipt_id: string; part: string; qty: number; forecast_date: string | null; chance: number }[];
  missing: { rm_code: string; part: string; qty: number }[];
};
export type TrustRow = {
  month: string; as_of: string; until: string | null; planned: number; forecast: number; low: number; high: number;
  actual: number; in_range: boolean; error_pts: number; promised_dates: number; product_error: number; order_error: number;
};
export type Surprise = { po_id: string; part: string; supplier: string; approved_then: boolean; chance: number;
  arrived: string | null; surprise: number };
export type Trust = {
  model: string; draws: number; dates: TrustRow[]; main: { month: string; as_of: string };
  mean_error_pts: number; times_low: number; times_in_range: number;
  by_product: { fg_code: string; product: string; planned: number; forecast: number; actual: number }[];
  calibration: { bucket: string; lines: number; planned: number; forecast: number; actual: number }[];
  wrong_orders: { so_id: string; planned: number; forecast: number; actual: number; error: number; surprises: Surprise[] }[];
};

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (r.status === 503) throw new Error("calculating");
  if (!r.ok) throw new Error(r.status === 404 ? "Not found" : `Server said ${r.status}`);
  return r.json();
}

export async function whatIf(so_id: string, actions: WhatIfAction[], month?: string): Promise<WhatIfResult> {
  month = month ?? new URLSearchParams(location.search).get("month") ?? "2026-12";
  const r = await fetch("/api/whatif", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ so_id, actions, month }),
  });
  if (!r.ok) throw new Error(`Server said ${r.status}`);
  return r.json();
}

const units = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
export const fmtUnits = (n: number) => units.format(Math.round(n));
export const fmtPct = (x: number | null) => (x === null ? "–" : `${Math.round(x * 100)}%`);

/** Rupees the way an Indian plant head reads them: crore / lakh. */
export function fmtRupees(n: number): string {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(1)} crore`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} lakh`;
  return `₹${units.format(n)}`;
}

const d = (s: string) => new Date(s + "T00:00:00");
export const monthName = (m: string) => d(m + "-01").toLocaleDateString("en-GB", { month: "long" });
export const monthEnd = (m: string) => {
  const x = d(m + "-01"); x.setMonth(x.getMonth() + 1); x.setDate(0);
  return x.toLocaleDateString("en-GB", { day: "numeric", month: "short" }).replace(" ", "\u00a0");
};
export const longDate = (s: string) =>
  d(s).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
export const shortDate = (s: string) => d(s).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
export const dayNum = (s: string) => d(s).getDate();

export type Status = { months: { month: string; ready: boolean; step: string; done: number; total: number }[]; all_ready: boolean; failed: boolean };

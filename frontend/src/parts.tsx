// Small pieces shared by every screen, so a number looks the same wherever it appears.
import { ReactNode, useEffect, useState } from "react";
import type { Go } from "./App";
import { Action, ChaseItem, Status, Totals, WhatIfAction, WhatIfResult, fmtPct, fmtRupees, fmtUnits, get, monthName, whatIf } from "./api";

export function useGet<T>(path: string): [T | null, string | null] {
  const [v, setV] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { get<T>(path).then(setV).catch((e) => setErr(String(e.message ?? e))); }, [path]);
  return [v, err];
}

export function Loading({ err }: { err: string | null }) {
  if (err === "calculating") return <Calculating />;
  return <main className="page"><p className="big muted">{err ? `Could not load: ${err}` : "Loading…"}</p></main>;
}

/** Shown while the months are worked out after a start; reloads when the month you asked for is ready. */
export function Calculating() {
  const [s, setS] = useState<Status | null>(null);
  const want = new URLSearchParams(location.search).get("month") ?? "2026-12";
  useEffect(() => {
    let stop = false;
    const tick = () => get<Status>("/api/status").then((x) => {
      if (stop) return;
      setS(x);
      if (x.months.find((m) => m.month === want)?.ready) location.reload();
      else setTimeout(tick, 2000);
    }).catch(() => !stop && setTimeout(tick, 2000));
    tick();
    return () => { stop = true; };
  }, []);
  return (
    <main className="page">
      <section className="hero small">
        <div className="kicker">Plan readiness</div>
        <h1>Calculating, please wait.</h1>
        <p className="range">After each start the app works out every month once (200 possible months each) and saves it.
          December comes first; this page opens it by itself as soon as it is ready.</p>
      </section>
      <section className="panel">
        {(s?.months ?? []).map((m) => (
          <div key={m.month} className="prog">
            <div className="prog-label"><b>{monthName(m.month)} {m.month.slice(0, 4)}</b>
              <span>{m.ready ? "Ready" : m.total > 1 ? `${m.step}: ${m.done} of ${m.total}` : m.step}</span></div>
            <div className="prog-bar"><span style={{ width: `${m.ready ? 100 : (100 * m.done) / Math.max(1, m.total)}%` }} /></div>
          </div>
        ))}
        {s?.failed && <p className="miss">The calculation stopped with an error. Check the server window.</p>}
        {!s && <p className="muted">Asking the server…</p>}
      </section>
    </main>
  );
}

export function Tile({ label, value, unit, note, cls }: { label: string; value: string; unit?: string; note?: ReactNode; cls?: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{cls && <i className={`sw ${cls}`} />}{label}</div>
      <div className="tile-value">{value}{unit && <span className="unit"> {unit}</span>}</div>
      {note && <div className="tile-note">{note}</div>}
    </div>
  );
}

/** Built / still expected / will miss: the same four tiles on month, day, order and product. */
export function UnitTiles({ t, riskNote }: { t: Totals; riskNote?: string }) {
  return (
    <section className="tiles">
      <Tile label="Already built" value={fmtUnits(t.built)} unit="units" cls="seg-built" />
      <Tile label="Still expected" value={fmtUnits(t.still_expected)} unit="units" cls="seg-expected" />
      <Tile label="Will miss" value={fmtUnits(t.will_miss)} unit="units" cls="seg-miss" />
      <Tile label="Sales value at risk" value={fmtRupees(t.rupees_at_risk)}
        note={[riskNote, t.unpriced_units_at_risk > 0 ? `plus ${fmtUnits(t.unpriced_units_at_risk)} units with no price` : ""].filter(Boolean).join("; ") || undefined} />
    </section>
  );
}

/** One thin stacked bar for a table row: the three parts add up to the row's planned units. */
export function SplitBar({ t, max }: { t: Totals; max: number }) {
  const w = (v: number) => `${(100 * v) / max}%`;
  return (
    <div className="split" title={`Built ${t.built} · still expected ${t.still_expected} · will miss ${t.will_miss}`}>
      {t.built > 0 && <span className="seg-built" style={{ width: w(t.built) }} />}
      {t.still_expected > 0 && <span className="seg-expected" style={{ width: w(t.still_expected) }} />}
      {t.will_miss > 0 && <span className="seg-miss" style={{ width: w(t.will_miss) }} />}
    </div>
  );
}

export function Legend() {
  return (
    <div className="legend">
      <span><i className="sw seg-built" />Built</span>
      <span><i className="sw seg-expected" />Still expected</span>
      <span><i className="sw seg-miss" />Will miss</span>
    </div>
  );
}

/** Header cells for the unit columns, and the matching row cells. */
export const unitHeads = (
  <>
    <th className="n">Planned</th><th className="n">Built</th><th className="n">Still expected</th>
    <th className="n">Will miss</th><th className="barcol"></th>
  </>
);
export function UnitCells({ t, max }: { t: Totals; max: number }) {
  return (
    <>
      <td className="n">{fmtUnits(t.planned)}</td><td className="n">{fmtUnits(t.built)}</td>
      <td className="n">{fmtUnits(t.still_expected)}</td><td className="n miss">{fmtUnits(t.will_miss)}</td>
      <td className="barcol"><SplitBar t={t} max={max} /></td>
    </>
  );
}

export const toWhatIf = (a: Action): WhatIfAction =>
  a.kind === "approve" || a.kind === "chase" ? { kind: a.kind, po_id: a.po_id! } : { kind: a.kind as "new_po" | "qc", parts: a.parts };

/** Before -> after of a what-if, in the same words everywhere. */
export function WhatIfLine({ r }: { r: WhatIfResult }) {
  return (
    <span>
      Order {r.so_id}: <b>{fmtUnits(r.order_expected_before)}</b> → <b>{fmtUnits(r.order_expected_after)}</b> of {fmtUnits(r.order_planned)} units.
      {" "}Month: <b>{fmtPct(r.score_before)}</b> → <b>{fmtPct(r.score_after)}</b> (likely {fmtPct(r.score_low_after)}–{fmtPct(r.score_high_after)}).
    </span>
  );
}

/** A chase item. Title = the order and the units gained; then one job per line, most important first,
 * each with its one owner and what we assumed about timing. */
export function ChaseRow({ c, rank, go, whatif }: { c: ChaseItem; rank?: number; go: Go; whatif?: boolean }) {
  const [res, setRes] = useState<WhatIfResult | null>(null);
  const [busy, setBusy] = useState(false);
  const run = () => { setBusy(true); whatIf(c.so_id, c.actions.map(toWhatIf)).then(setRes).finally(() => setBusy(false)); };
  return (
    <li>
      {rank !== undefined && <span className="rank">{rank}</span>}
      <div className="grow">
        <div className="action">
          <a onClick={() => go({ kind: "order", id: c.so_id })}>{c.so_id}</a>: gain {fmtUnits(c.units_gained)} units
          {c.actions.length > 1 && <span className="together"> · {c.actions.length} jobs, all needed</span>}
        </div>
        <ol className="jobs">
          {c.actions.map((a, i) => (
            <li key={i}>
              <span className="job">{a.po_id && a.action.includes(a.po_id)
                ? a.action.split(a.po_id).flatMap((t, j) => j === 0 ? [t] : [<a key={j} onClick={() => go({ kind: "po", id: a.po_id! })}>{a.po_id}</a>, t])
                : a.action}</span>
              <span className="owner"> — {a.owner}</span>
              <div className="assumes">{a.assumes}</div>
            </li>
          ))}
        </ol>
        {whatif && (
          <div className="whatif">
            {!res && <button onClick={run} disabled={busy}>{busy ? "Working…" : "What if we do this today?"}</button>}
            {res && <WhatIfLine r={res} />}
          </div>
        )}
      </div>
    </li>
  );
}

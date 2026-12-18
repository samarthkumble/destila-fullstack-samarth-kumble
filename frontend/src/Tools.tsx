// Two screens beside the drill-down: what-if (move one PO or part to a date) and
// "can we trust this" (the back-test). Both read the same saved forecast / results.
import { useEffect, useMemo, useState } from "react";
import type { Go } from "./App";
import {
  DataProblem, MonthView, Trust, WhatIfAction, WhatIfOptions, WhatIfOrder, WhatIfResult, fmtPct, fmtUnits, get, longDate, monthEnd,
  monthName, shortDate, whatIf,
} from "./api";
import { Loading, Tile, WhatIfLine, useGet } from "./parts";

const MONTH = new URLSearchParams(location.search).get("month") ?? "2026-12";

// --------------------------------------------------------------------------- what-if
// a what-if can be shared as a link: #/whatif?so=SO-170&pick=po:PO-5247&date=2026-12-20&run=1
const linkArgs = () => new URLSearchParams(location.hash.split("?")[1] ?? "");

export function WhatIfScreen({ go }: { go: Go }) {
  const [orders, err] = useGet<WhatIfOrder[]>(`/api/whatif/orders?month=${MONTH}`);
  const args = useMemo(linkArgs, []);
  const [so, setSo] = useState(args.get("so") ?? "");
  const [opt, setOpt] = useState<WhatIfOptions | null>(null);
  const [pick, setPick] = useState("");
  const [date, setDate] = useState(args.get("date") ?? "2026-12-22");
  const [res, setRes] = useState<WhatIfResult | null>(null);
  const [busy, setBusy] = useState(false);

  // start on an example that really moves the score: the month's "do this first" job
  const [example, setExample] = useState<{ so: string; pick: string } | null>(null);
  useEffect(() => {
    if (args.get("so")) return;
    get<MonthView>(`/api/month?month=${MONTH}`).then((m) => {
      const a = m.best_single?.actions[0];
      if (a?.po_id) setExample({ so: m.best_single!.so_id, pick: `po:${a.po_id}` });
      else setExample({ so: "", pick: "" });
    }).catch(() => setExample({ so: "", pick: "" }));
  }, []);
  useEffect(() => {
    if (!orders?.length || so) return;
    if (args.get("so")) return;
    if (example) setSo(example.so || orders[0].so_id);
  }, [orders, example]);
  useEffect(() => {
    if (!so) return;
    setOpt(null); setRes(null); setPick("");
    get<WhatIfOptions>(`/api/whatif/options/${so}?month=${MONTH}`).then((o) => {
      setOpt(o);
      const first = o.pos[0] ? `po:${o.pos[0].po_id}` : o.missing[0] ? `rm:${o.missing[0].rm_code}` : "";
      const wanted = o.so_id === args.get("so") ? args.get("pick") : o.so_id === example?.so ? example.pick : null;
      setPick(wanted ?? first);
    });
  }, [so]);

  // every choice in one list: whole POs, parts in QC, parts with no (or too little) PO
  const choices = useMemo(() => {
    if (!opt) return [];
    const c: { key: string; label: string; note: string; actions: (d: string) => WhatIfAction[] }[] = [];
    for (const p of opt.pos) {
      const parts = p.lines.map((l) => l.part).join(", ");
      const l0 = p.lines[0];
      c.push({
        key: `po:${p.po_id}`, label: `${p.po_id} · ${p.supplier} · ${parts}${p.approved ? "" : " (not approved)"}`,
        note: `Promised ${shortDate(l0.promised)}. Forecast now: ${l0.forecast_date ? `usable around ${shortDate(l0.forecast_date)}` : "not usable this month in most simulated months"}, ${fmtPct(l0.chance)} chance by ${monthEnd(opt.month)}.`,
        actions: (d) => p.lines.map((l) => ({ kind: "date", source: l.po_line_id, date: d })),
      });
    }
    for (const q of opt.qc) {
      c.push({ key: `qc:${q.receipt_id}`, label: `${q.part} waiting in quality check (${fmtUnits(q.qty)})`,
        note: `Delivered, not yet checked.`, actions: (d) => [{ kind: "date", source: q.receipt_id, date: d }] });
    }
    for (const m of opt.missing) {
      c.push({ key: `rm:${m.rm_code}`, label: `${m.part}: ${fmtUnits(m.qty)} more needed, no PO for them`,
        note: `Stock, open POs and QC together are ${fmtUnits(m.qty)} short of what this order still needs.`,
        actions: (d) => [{ kind: "date", rm_code: m.rm_code, qty: m.qty, date: d }] });
    }
    return c;
  }, [opt]);
  const chosen = choices.find((c) => c.key === pick);
  useEffect(() => {
    if (!chosen || res) return;
    if ((args.get("run") && so === args.get("so")) || (example?.so === so && chosen.key === example.pick)) run();
  }, [chosen]);

  const run = () => {
    if (!chosen) return;
    setBusy(true);
    whatIf(so, chosen.actions(date), MONTH).then(setRes).finally(() => setBusy(false));
  };

  if (!orders) return <Loading err={err} />;
  return (
    <main className="page">
      <section className="hero small">
        <div className="kicker">What-if</div>
        <h1>Pick a PO or a part and the day it could be usable. See the score before and after.</h1>
      </section>
      <section className="panel">
        <div className="form">
          <label>Order (biggest miss first)
            <select value={so} onChange={(e) => setSo(e.target.value)}>
              {orders.map((o) => <option key={o.so_id} value={o.so_id}>{o.so_id}: will miss {fmtUnits(o.will_miss)} of {fmtUnits(o.planned)}</option>)}
            </select>
          </label>
          <label>Parts usable from (date)
            <input type="date" value={date} min="2026-12-15" onChange={(e) => { setDate(e.target.value); setRes(null); }} />
          </label>
          <label style={{ gridColumn: "1 / 3" }}>PO or part
            <select value={pick} onChange={(e) => { setPick(e.target.value); setRes(null); }} disabled={!opt}>
              {choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
          </label>
        </div>
        {chosen && <p className="note">{chosen.note}</p>}
        <p style={{ marginTop: 14 }}>
          <button className="btn" onClick={run} disabled={!chosen || busy}>{busy ? "Working…" : "Show before and after"}</button>
          {" "}<span className="note">Only this order is re-run, in the same 200 simulated months; every other order stays as it is.</span>
        </p>
      </section>
      {res && (
        <>
          <section className="compare">
            <Tile label={`${monthName(opt!.month)} score now`} value={fmtPct(res.score_before)}
              note={`likely ${fmtPct(res.score_low_before)}–${fmtPct(res.score_high_before)} · ${fmtUnits(res.month_expected_before)} units`} />
            <Tile label={`If usable from ${shortDate(date)}`} value={fmtPct(res.score_after)}
              note={`likely ${fmtPct(res.score_low_after)}–${fmtPct(res.score_high_after)} · ${fmtUnits(res.month_expected_after)} units`} />
          </section>
          <section className="panel" style={{ marginTop: 16 }}>
            <div className="big-meta"><WhatIfLine r={res} /></div>
            {res.order_expected_after - res.order_expected_before < 5 ? (
              <p className="note">Little or no change: {so} is also short of other parts, so these alone can't be built.
                {res.still_short?.length ? <> Still missing: {res.still_short.map((p) => `${p.part} (${fmtUnits(p.short)} short, ${p.reason.toLowerCase()})`).join("; ")}.</> : ""}
                {" "}Open <a onClick={() => go({ kind: "order", id: so })}>{so}</a> for details.</p>
            ) : res.still_short?.length ? (
              <p className="note">To gain more, {so} also needs: {res.still_short.slice(0, 3).map((p) => `${p.part} (${fmtUnits(p.short)} short)`).join("; ")}.</p>
            ) : null}
          </section>
        </>
      )}
    </main>
  );
}

// --------------------------------------------------------------------------- can we trust this
export function TrustScreen({ go }: { go: Go }) {
  const [v, err] = useGet<Trust>("/api/trust");
  if (!v) return <Loading err={err} />;
  const main = v.dates.find((d) => d.as_of === v.main.as_of)!;
  const under = v.wrong_orders.filter((o) => o.actual > o.forecast).length;
  const promisedErr = v.dates.reduce((s, d) => s + 100 * (d.promised_dates - d.actual), 0) / v.dates.length;
  return (
    <main className="page">
      <section className="hero small">
        <div className="kicker">Can we trust this score?</div>
        <h1>We tested it on {v.dates.length} past dates. It usually runs a bit <span className="num">low</span>: on average {Math.abs(v.mean_error_pts).toFixed(0)} points under what was really built.</h1>
        <p className="range">Each test used only what was known on that date. Our "likely" range should hold 8 times out of 10; it held {v.times_in_range} times out of {v.dates.length}, so it is a bit too narrow.
          Trusting the suppliers' promised dates instead would have been {promisedErr.toFixed(0)} points too high on average.</p>
      </section>

      <section className="panel">
        <h2>Forecast vs what was really built</h2>
        <table className="tbl">
          <thead><tr><th>Forecast made on</th><th>Month</th><th className="n">We said</th><th className="n">Likely range</th>
            <th className="n">Really built</th><th className="n">Off by</th><th>Inside range?</th><th className="n">Promised dates would say</th></tr></thead>
          <tbody>
            {v.dates.map((d) => (
              <tr key={d.as_of}>
                <td><b>{longDate(d.as_of)}</b></td>
                <td>{monthName(d.month)}{d.until ? ` (to ${shortDate(d.until)})` : ""}</td>
                <td className="n">{fmtPct(d.forecast)}</td><td className="n">{fmtPct(d.low)}–{fmtPct(d.high)}</td>
                <td className="n"><b>{fmtPct(d.actual)}</b></td>
                <td className={`n ${d.error_pts < -2 ? "miss" : ""}`}>{Math.round(d.error_pts) > 0 ? "+" : ""}{Math.round(d.error_pts) === 0 ? "0" : Math.round(d.error_pts)} pts</td>
                <td>{d.in_range ? <span className="ok">yes</span> : <span className="miss">no</span>}</td>
                <td className="n muted">{fmtPct(d.promised_dates)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="foot">The main test is {longDate(v.main.as_of)} for {monthName(v.main.month)}: we said {fmtPct(main.forecast)}, {fmtPct(main.actual)} was built.
          December is checked only up to {main && v.dates[v.dates.length - 1].until ? shortDate(v.dates[v.dates.length - 1].until!) : ""}, the last day with real builds.</p>
      </section>

      <section className="panel">
        <h2>Where we were wrong ({monthName(v.main.month)}, forecast made {shortDate(v.main.as_of)})</h2>
        <table className="tbl">
          <thead><tr><th>Order</th><th className="n">Planned</th><th className="n">We said</th><th className="n">Built</th><th>What surprised us</th></tr></thead>
          <tbody>
            {v.wrong_orders.map((o) => (
              <tr key={o.so_id}>
                <td><b>{o.so_id}</b></td><td className="n">{fmtUnits(o.planned)}</td>
                <td className="n">{fmtUnits(o.forecast)}</td><td className="n"><b>{fmtUnits(o.actual)}</b></td>
                <td className="why"><Why o={o} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="foot">In {under} of these {v.wrong_orders.length} orders more parts came in time than we expected, so we said too little.
          In the other {v.wrong_orders.length - under}, POs we expected did not come. On all {v.dates.length} dates the forecast was below or equal to what was built
          ({v.dates.map((d) => `${Math.round(d.error_pts) || 0}`).join(", ")} points).</p>
      </section>

      <section className="panel">
        <h2>Are the chances honest? <span className="hint">plan lines of {monthName(v.main.month)}, grouped by what we forecast</span></h2>
        <table className="tbl">
          <thead><tr><th>We expected this share of the line built</th><th className="n">Lines</th><th className="n">Planned units</th>
            <th className="n">We said</th><th className="n">Really built</th></tr></thead>
          <tbody>{v.calibration.map((c) => (
            <tr key={c.bucket}><td>{c.bucket}</td><td className="n">{c.lines}</td><td className="n">{fmtUnits(c.planned)}</td>
              <td className="n">{fmtPct(c.forecast)}</td><td className="n"><b>{fmtPct(c.actual)}</b></td></tr>
          ))}</tbody>
        </table>
      </section>

      <section className="panel">
        <h2>By product ({monthName(v.main.month)})</h2>
        <table className="tbl">
          <thead><tr><th>Product</th><th className="n">Planned</th><th className="n">We said</th><th className="n">Built</th><th className="n">Off by</th></tr></thead>
          <tbody>{v.by_product.map((p) => (
            <tr key={p.fg_code}><td><b>{p.fg_code}</b> {p.product}</td><td className="n">{fmtUnits(p.planned)}</td>
              <td className="n">{fmtUnits(p.forecast)}</td><td className="n"><b>{fmtUnits(p.actual)}</b></td>
              <td className={`n ${Math.abs(p.forecast - p.actual) > 0.2 * p.planned ? "miss" : ""}`}>{p.forecast - p.actual > 0 ? "+" : ""}{fmtUnits(p.forecast - p.actual)}</td></tr>
          ))}</tbody>
        </table>
        <p className="foot">Model {v.model}, {v.draws} simulated months per forecast, same settings as every other screen.</p>
      </section>
    </main>
  );
}

/** Plain words for one order we got wrong, from its open POs on the forecast date. */
function Why({ o }: { o: Trust["wrong_orders"][number] }) {
  const s = o.surprises, came = s.filter((x) => x.arrived);
  if (!s.length) return <>No open POs on the forecast date; the miss came from the build itself.</>;
  if (o.actual > o.forecast) {
    const lo = Math.min(...s.map((x) => x.chance)), hi = Math.max(...s.map((x) => x.chance));
    const each = `${fmtPct(lo)}${hi > lo ? `–${fmtPct(hi)}` : ""}`;
    if (came.length === s.length && s.length > 1) {
      const all = s.reduce((p, x) => p * x.chance, 1);
      return <>All {s.length} open POs came in time. We gave each {each}; the order needs all of them, and all together looked like about {fmtPct(all)}.</>;
    }
    return <>{came.length} of {s.length} open PO{s.length > 1 ? "s" : ""} came in time (we gave {s.length > 1 ? "each " : "it "}{each}), and earlier in the month than we expected.</>;
  }
  const missed = s.filter((x) => !x.arrived).sort((a, b) => b.chance - a.chance)[0];
  return missed
    ? <>{missed.po_id} ({missed.part}, {missed.supplier}) did not come in time; we gave it {fmtPct(missed.chance)}.{" "}
        {s.length - came.length > 1 && `${s.length - came.length} of ${s.length} open POs were late.`}</>
    : <>Parts came, but later in the month than we expected.</>;
}

// --------------------------------------------------------------------------- data problems
export function DataProblemsScreen() {
  const [v, err] = useGet<DataProblem[]>("/api/data-problems");
  if (!v) return <Loading err={err} />;
  const total = v.reduce((s, p) => s + p.rows, 0);
  return (
    <main className="page">
      <section className="hero small">
        <div className="kicker">Data problems</div>
        <h1>We found {v.length} kinds of problem in the data, on {fmtUnits(total)} rows. Nothing was changed silently.</h1>
        <p className="range">Each row is logged in the database (table data_issues) with what we did about it.</p>
      </section>
      <section className="panel">
        <table className="tbl">
          <thead><tr><th>Problem</th><th className="n">Rows</th><th>Example</th><th>What we did</th></tr></thead>
          <tbody>{v.map((p) => (
            <tr key={p.code}>
              <td><b>{p.title}</b><div className="sub">{p.table}</div></td>
              <td className="n">{fmtUnits(p.rows)}</td>
              <td className="why">{p.examples.slice(0, 2).map((e, i) => <div key={i}><b>{e.record}</b>: {e.detail}</div>)}</td>
              <td className="why">{p.action}</td>
            </tr>
          ))}</tbody>
        </table>
      </section>
    </main>
  );
}

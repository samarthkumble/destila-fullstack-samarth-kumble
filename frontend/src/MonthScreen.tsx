import { useState } from "react";
import type { Go } from "./App";
import DayBars from "./DayBars";
import { MonthView, fmtPct, fmtUnits, longDate, monthEnd, monthName, shortDate } from "./api";
import { ChaseRow, Legend, Loading, UnitTiles, useGet } from "./parts";

function MonthPicker({ month }: { month: string }) {
  const [m] = useGet<{ months: string[] }>("/api/months");
  if (!m) return null;
  return (
    <select className="picker" value={month} aria-label="Month"
      onChange={(e) => { location.href = `${location.pathname}?month=${e.target.value}#/`; }}>
      {m.months.map((x) => <option key={x} value={x}>{monthName(x)} {x.slice(0, 4)}</option>)}
    </select>
  );
}

const params = new URLSearchParams(location.search);
const MONTH = params.get("month") ?? "2026-12";
const AS_OF = params.get("as_of") ?? "2026-12-15";

export default function MonthScreen({ go }: { go: Go }) {
  const [v, err] = useGet<MonthView>(`/api/month?month=${MONTH}&as_of=${AS_OF}`);
  if (!v) return <Loading err={err} />;

  const m = monthName(v.month);
  return (
    <main className="page">
      <header className="top">
        <span>Plan readiness · <MonthPicker month={v.month} />{v.draft && <span className="draft">DRAFT PLAN</span>}</span>
        <span>As of {longDate(v.as_of)}</span>
      </header>

      <section className="hero">
        {v.past ? (
          <>
            <h1>We built <span className="num">{fmtPct(v.score)}</span> of {m}'s plan by {monthEnd(v.month)}.</h1>
            <p className="range">{fmtUnits(v.built)} of {fmtUnits(v.planned)} planned units · the month is over, these are real builds</p>
          </>
        ) : (
          <>
            <h1>We expect to build <span className="num">{fmtPct(v.score)}</span> of {m}'s {v.draft ? "draft " : ""}plan by {monthEnd(v.month)}.</h1>
            <p className="range">Likely between <b>{fmtPct(v.score_low)}</b> and <b>{fmtPct(v.score_high)}</b>
              {" "}· {fmtUnits(v.expected)} of {fmtUnits(v.planned)} planned units{v.draft ? " · the plan is still a draft and may change" : ""}</p>
          </>
        )}
      </section>

      {v.best_single && (
        <section className="first">
          <div className="kicker" style={{ marginTop: 0 }}>Do this first</div>
          <div className="action">{v.best_single.actions[0].action}: gains {fmtUnits(v.best_single.units_gained)} units by {monthEnd(v.month)}</div>
          <div className="meta">Owner <b>{v.best_single.actions[0].owner}</b> · order <a onClick={() => go({ kind: "order", id: v.best_single!.so_id })}>{v.best_single.so_id}</a>
            {" "}· {v.best_single.actions[0].assumes}</div>
        </section>
      )}

      <UnitTiles t={v} riskNote={`price × the units we expect to miss by ${monthEnd(v.month)}`} />

      <section className="panel">
        <h2>Each day of the plan <span className="hint">click a day to open it</span></h2>
        <Legend />
        <DayBars days={v.days} asOf={v.as_of} onPick={(d) => go({ kind: "day", id: d })} />
      </section>

      {v.draft && v.start_now.length > 0 && <StartNowPanel v={v} go={go} />}


      {v.chase.length > 0 && <section className="panel">
        <h2>Top 3 things to chase</h2>
        <ol className="chase">
          {v.chase.slice(0, 3).map((c, i) => <ChaseRow key={i} c={c} rank={i + 1} go={go} />)}
        </ol>
      </section>}

      {v.plan_mistakes.length > 0 && (
        <section className="panel mistake">
          <h2>Plan mistakes (fix the plan, not the parts)</h2>
          {v.plan_mistakes.map((p) => (
            <div key={p.so_id + p.fg_code} className="meta big-meta">
              <b>{p.action}.</b> {fmtUnits(p.planned)} units planned, counted as missed. Owner <b>{p.owner}</b>
              {" "}· order <a onClick={() => go({ kind: "order", id: p.so_id })}>{p.so_id}</a>
            </div>
          ))}
        </section>
      )}

      <footer className="foot">
        {v.past ? <>Units are allocated to the oldest plan line first; builds after {monthEnd(v.month)} do not count for {m}.</> : <>
        "Gains" = extra units built by {monthEnd(v.month)} if that job were done today, averaged over {v.draws} simulated months.
        "Likely between" covers 8 in 10 of them.
        "Sales value at risk" is the price × the units we expect to miss by {monthEnd(v.month)}. The Inbox shows a bigger value because it counts
        the full value of every planned unit (December and January) of every product with any part problem, whether or not we expect it to be missed.</>} Not in the score: {fmtUnits(v.catch_up_units)} units of earlier months' plans {v.past ? "built" : "built or expected"} this month.
      </footer>
    </main>
  );
}

function StartNowPanel({ v, go }: { v: MonthView; go: Go }) {
  const [all, setAll] = useState(false);
  const late = v.start_now.filter((s) => s.late).length;
  const shown = all ? v.start_now : v.start_now.slice(0, 5);
  return (
    <section className="panel">
      <h2>Start now for {monthName(v.month)} <span className="hint">draft plan · {v.start_now.length} jobs · {late} already past the safe day</span></h2>
      <table className="tbl">
        <thead><tr><th>Last safe day</th><th>Job</th><th>Owner</th><th>Order</th><th>First build</th><th className="n">{monthName(v.month)} units</th></tr></thead>
        <tbody>{shown.map((s, i) => (
          <tr key={i}>
            <td className={s.late ? "miss" : ""}><b>{s.late ? "Today (late)" : shortDate(s.last_safe_day)}</b>
              <div className="sub">{s.late ? `safe day was ${shortDate(s.last_safe_day)}` : `${s.days_left} days left`}</div></td>
            <td><b>{s.action}</b><div className="sub">usually takes {s.wait_days} days (8 in 10 POs are faster)</div></td>
            <td>{s.owner}</td>
            <td><a onClick={() => go({ kind: "order", id: s.so_id })}>{s.so_id}</a></td>
            <td>{shortDate(s.need_day)}</td><td className="n">{fmtUnits(s.units)}</td>
          </tr>
        ))}</tbody>
      </table>
      {v.start_now.length > 5 && (
        <button className="linkbtn" onClick={() => setAll(!all)}>
          {all ? "Show only the first 5" : `Show all ${v.start_now.length} jobs (sorted by last safe day)`}
        </button>
      )}
    </section>
  );
}

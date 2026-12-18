// Bonus: the Value Chain Inbox. 518 open problems, one row per part per product per order.
// value_at_risk is the PRODUCT's value repeated on each of its part rows: every total here
// counts it once per (order, product). Rows that disagree with our own data are marked.
import { useEffect, useMemo, useState } from "react";
import { fmtRupees, fmtUnits, get, shortDate } from "./api";
import { Loading, Tile } from "./parts";

type Row = {
  id: number; customer: string; so_id: string; so_due_date: string; so_value: number | null; fg_code: string; fg_name: string;
  build_date: string; planned_qty: number; value_at_risk: number | null; rm_code: string; rm_name: string;
  qty_needed: number; qty_usable: number; stage: string; owner: string; days_in_stage: number; root_cause: string;
  severity: string; vendor: string | null; po_id: string | null; mismatches: string[];
};
type Data = { available: boolean; as_of: string; stages: string[]; severities: string[]; rows: Row[] };

const SEV_RANK: Record<string, number> = { Critical: 0, Warning: 1, Watch: 2 };
const prodKey = (r: Row) => `${r.so_id}|${r.fg_code}`;
/** Value at risk counted once per order-product, whatever rows are passed in. */
export function valueOnce(rows: Row[]) {
  const seen = new Map<string, number>();
  rows.forEach((r) => seen.set(prodKey(r), r.value_at_risk ?? 0));
  return [...seen.values()].reduce((a, b) => a + b, 0);
}
const unpricedOnce = (rows: Row[]) => new Set(rows.filter((r) => r.value_at_risk === null).map(prodKey)).size;
const uniq = (xs: (string | null)[]) => [...new Set(xs.filter(Boolean) as string[])].sort();

export default function InboxScreen() {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { get<Data>("/api/inbox").then(setD).catch((e) => setErr(String(e.message ?? e))); }, []);
  const [view, setView] = useState<"ceo" | "buyer">(
    new URLSearchParams(location.hash.split("?")[1] ?? "").get("view") === "buyer" ? "buyer" : "ceo");
  const [stage, setStage] = useState(""); const [owner, setOwner] = useState("");
  const [vendor, setVendor] = useState(""); const [sev, setSev] = useState("");
  const [q, setQ] = useState(""); const [onlyOdd, setOnlyOdd] = useState(false);

  const all = d?.rows ?? [];
  const busiest = useMemo(() => {
    const c = new Map<string, number>(); all.forEach((r) => c.set(r.owner, (c.get(r.owner) ?? 0) + 1));
    return [...c.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
  }, [all]);
  useEffect(() => { if (view === "buyer" && !owner) setOwner(busiest); if (view === "ceo") setOwner(""); }, [view, busiest]);

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase();
    return all.filter((r) =>
      (!stage || r.stage === stage) && (!owner || r.owner === owner) && (!vendor || r.vendor === vendor) &&
      (!sev || r.severity === sev) && (!onlyOdd || r.mismatches.length > 0) &&
      (!s || [r.customer, r.so_id, r.fg_code, r.fg_name, r.rm_code, r.rm_name, r.vendor, r.po_id, r.owner, r.root_cause]
        .some((x) => x?.toLowerCase().includes(s))));
  }, [all, stage, owner, vendor, sev, q, onlyOdd]);

  if (!d) return <Loading err={err} />;
  if (!d.available) return <main className="page"><p className="big">The inbox file (data/bonus/value_chain_inbox.csv) was not loaded.</p></main>;
  const odd = all.filter((r) => r.mismatches.length).length;

  return (
    <main className="page">
      <section className="hero small">
        <div className="kicker">Value Chain Inbox · {all.length} open problems · as of {shortDate(d.as_of)}</div>
        <h1>{view === "ceo" ? ceoTitle(rows) : `${owner || "Buyer"}: what is mine, what is most urgent, who to call first`}</h1>
        <div className="seg">
          <button className={view === "ceo" ? "on" : ""} onClick={() => setView("ceo")}>CEO view</button>
          <button className={view === "buyer" ? "on" : ""} onClick={() => setView("buyer")}>Buyer view</button>
        </div>
      </section>

      <section className="panel filters">
        <Pick label="Stage" value={stage} set={setStage} options={d.stages} />
        <Pick label={view === "buyer" ? "Buyer" : "Owner"} value={owner} set={setOwner} options={uniq(all.map((r) => r.owner))} all={view === "ceo"} />
        <Pick label="Supplier" value={vendor} set={setVendor} options={uniq(all.map((r) => r.vendor))} />
        <Pick label="Severity" value={sev} set={setSev} options={d.severities} />
        <label className="search">Search<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="customer, order, product, part, PO…" /></label>
        <label className="check"><input type="checkbox" checked={onlyOdd} onChange={(e) => setOnlyOdd(e.target.checked)} />
          Only rows that don't match our data ({odd})</label>
      </section>

      <Counts rows={rows} stages={d.stages} stage={stage} setStage={setStage} owner={owner} setOwner={view === "ceo" ? setOwner : undefined} />

      {view === "ceo" ? <Ceo rows={rows} /> : <Buyer rows={rows} />}

      <section className="panel">
        <h2>All {rows.length} problems, grouped <span className="hint">customer › order › product › part; click to open or close</span></h2>
        <Tree rows={rows} openAll={rows.length <= 40} />
      </section>
      <p className="foot"><b>Why this is bigger than the month screen's "Sales value at risk":</b> the Inbox counts the full sales value of every planned unit,
        December and January, of every product with at least one part problem, whether or not our forecast says it will be missed.
        The month screen counts only the units of that month that the forecast says will be missed, times their price.<br />
        Value at risk is the product's sales value; the export repeats it on every part row, so every total here counts it once per order and product
        (adding every row would wrongly give {fmtRupees(all.reduce((a, r) => a + (r.value_at_risk ?? 0), 0))}).
        "Doesn't match" compares each row with our own tables as of the same date: {mismatchSummary(all)}.</p>
    </main>
  );
}

function Pick({ label, value, set, options, all = true }: { label: string; value: string; set: (v: string) => void; options: string[]; all?: boolean }) {
  return (
    <label>{label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        {all && <option value="">All</option>}
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </label>
  );
}

function Counts({ rows, stages, stage, setStage, owner, setOwner }: {
  rows: Row[]; stages: string[]; stage: string; setStage: (s: string) => void; owner: string; setOwner?: (s: string) => void;
}) {
  const byStage = stages.map((s) => [s, rows.filter((r) => r.stage === s).length] as const);
  const owners = uniq(rows.map((r) => r.owner)).map((o) => [o, rows.filter((r) => r.owner === o).length] as const).sort((a, b) => b[1] - a[1]);
  return (
    <section className="panel">
      <h2>Where problems are stuck <span className="hint">stages in order; click to filter</span></h2>
      <div className="stages">
        {byStage.map(([s, n]) => (
          <button key={s} className={`stage ${stage === s ? "on" : ""}`} onClick={() => setStage(stage === s ? "" : s)}>
            <b>{n}</b><span>{s}</span>
          </button>
        ))}
      </div>
      {setOwner && (
        <div className="owners">
          {owners.map(([o, n]) => (
            <button key={o} className={`chip ${owner === o ? "on" : ""}`} onClick={() => setOwner(owner === o ? "" : o)}>{o} <b>{n}</b></button>
          ))}
        </div>
      )}
    </section>
  );
}

/** The CEO view's title is the answer: the customer with the most value at risk, and how much. */
function ceoTitle(rows: Row[]) {
  if (!rows.length) return "No open problems match these filters.";
  const top = uniq(rows.map((r) => r.customer)).map((c) => ({ c, v: valueOnce(rows.filter((r) => r.customer === c)) }))
    .sort((a, b) => b.v - a.v)[0];
  return `${top.c} has the most value at risk: ${fmtRupees(top.v)} of ${fmtRupees(valueOnce(rows))}.`;
}

function Ceo({ rows }: { rows: Row[] }) {
  const customers = uniq(rows.map((r) => r.customer)).map((c) => {
    const rs = rows.filter((r) => r.customer === c);
    return { c, value: valueOnce(rs), orders: new Set(rs.map((r) => r.so_id)).size, critical: rs.filter((r) => r.severity === "Critical").length, n: rs.length };
  }).sort((a, b) => b.value - a.value);
  const owners = uniq(rows.map((r) => r.owner)).map((o) => {
    const rs = rows.filter((r) => r.owner === o);
    return { o, value: valueOnce(rs), critical: rs.filter((r) => r.severity === "Critical").length, n: rs.length,
      oldest: Math.max(...rs.map((r) => r.days_in_stage)) };
  }).sort((a, b) => b.value - a.value);
  const max = Math.max(1, ...customers.map((c) => c.value));
  const unpriced = unpricedOnce(rows);
  return (
    <>
      <section className="tiles">
        <Tile label="Value at risk" value={fmtRupees(valueOnce(rows))} note={`full value of all planned units, 15 Dec to 30 Jan, of products with a part problem (not a forecast)${unpriced ? `; plus ${unpriced} product with no price` : ""}`} />
        <Tile label="Customers affected" value={String(customers.length)} />
        <Tile label="Problems" value={fmtUnits(rows.length)} note={`${new Set(rows.map(prodKey)).size} products on ${new Set(rows.map((r) => r.so_id)).size} orders`} />
        <Tile label="Critical" value={fmtUnits(rows.filter((r) => r.severity === "Critical").length)} />
      </section>
      <div className="two">
        <section className="panel">
          <h2>Customers by value at risk</h2>
          <table className="tbl">
            <thead><tr><th>Customer</th><th className="n">Value at risk</th><th className="barcol"></th><th className="n">Orders</th><th className="n">Critical</th></tr></thead>
            <tbody>{customers.map((c) => (
              <tr key={c.c}><td><b>{c.c}</b></td><td className="n">{fmtRupees(c.value)}</td>
                <td className="barcol"><div className="split"><span className="seg-miss" style={{ width: `${(100 * c.value) / max}%` }} /></div></td>
                <td className="n">{c.orders}</td><td className="n">{c.critical}</td></tr>
            ))}</tbody>
          </table>
        </section>
        <section className="panel">
          <h2>Owners</h2>
          <table className="tbl">
            <thead><tr><th>Owner</th><th className="n">Value at risk</th><th className="n">Problems</th><th className="n">Critical</th><th className="n">Oldest (days)</th></tr></thead>
            <tbody>{owners.map((o) => (
              <tr key={o.o}><td><b>{o.o}</b></td><td className="n">{fmtRupees(o.value)}</td><td className="n">{o.n}</td>
                <td className="n">{o.critical}</td><td className="n">{o.oldest}</td></tr>
            ))}</tbody>
          </table>
          <p className="foot">An owner's value counts each product they hold up once. A product held up by two owners counts for both, so owners add up to more than the total.</p>
        </section>
      </div>
    </>
  );
}

const urgent = (a: Row, b: Row) =>
  SEV_RANK[a.severity] - SEV_RANK[b.severity] || a.build_date.localeCompare(b.build_date) || b.days_in_stage - a.days_in_stage;

function Buyer({ rows }: { rows: Row[] }) {
  const sorted = [...rows].sort(urgent);
  const vendors = uniq(rows.map((r) => r.vendor)).map((v) => {
    const rs = rows.filter((r) => r.vendor === v);
    return { v, value: valueOnce(rs), critical: rs.filter((r) => r.severity === "Critical").length, n: rs.length,
      first: rs.map((r) => r.build_date).sort()[0], pos: uniq(rs.map((r) => r.po_id)) };
  }).sort((a, b) => b.critical - a.critical || b.value - a.value);
  const noVendor = rows.filter((r) => !r.vendor).length;
  return (
    <>
      <div>
        <section className="panel">
          <h2>Call first</h2>
          {vendors[0] ? (
            <div className="big-meta">
              <b>{vendors[0].v}</b>: {vendors[0].critical} critical of {vendors[0].n} problems, {fmtRupees(vendors[0].value)} at risk,
              first build {shortDate(vendors[0].first)}. POs {vendors[0].pos.slice(0, 5).join(", ")}{vendors[0].pos.length > 5 ? ` and ${vendors[0].pos.length - 5} more` : ""}.
            </div>
          ) : <p className="note">No supplier problems in this view.</p>}
          {noVendor > 0 && <p className="note">{noVendor} problems have no supplier yet (no PO raised or parts list not approved).</p>}
          <table className="tbl">
            <thead><tr><th>Supplier</th><th className="n">Critical</th><th className="n">Problems</th><th className="n">Value at risk</th><th>First build</th></tr></thead>
            <tbody>{vendors.slice(0, 8).map((v) => (
              <tr key={v.v}><td><b>{v.v}</b></td><td className="n">{v.critical}</td><td className="n">{v.n}</td><td className="n">{fmtRupees(v.value)}</td><td className="nw">{shortDate(v.first)}</td></tr>
            ))}</tbody>
          </table>
        </section>
        <section className="panel">
          <h2>Most urgent first <span className="hint">severity, then build date, then days stuck</span></h2>
          <table className="tbl">
            <thead><tr><th>Part</th><th>Order</th><th>Build</th><th>Stage</th><th className="n">Days</th></tr></thead>
            <tbody>{sorted.slice(0, 10).map((r) => (
              <tr key={r.id}><td><Sev s={r.severity} /> <b>{r.rm_name}</b><div className="sub">{r.po_id ?? "no PO"} · {r.vendor ?? ""}</div></td>
                <td className="nw">{r.so_id}</td><td className="nw">{shortDate(r.build_date)}</td><td>{r.stage}</td><td className="n">{r.days_in_stage}</td></tr>
            ))}</tbody>
          </table>
        </section>
      </div>
    </>
  );
}

const Sev = ({ s }: { s: string }) => <span className={`sev sev-${s.toLowerCase()}`}>{s}</span>;

function Tree({ rows, openAll }: { rows: Row[]; openAll: boolean }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => setOpen((o) => { const n = new Set(o); n.has(k) ? n.delete(k) : n.add(k); return n; });
  const isOpen = (k: string) => openAll || open.has(k);
  const customers = uniq(rows.map((r) => r.customer)).map((c) => ({ c, rs: rows.filter((r) => r.customer === c) }))
    .sort((a, b) => valueOnce(b.rs) - valueOnce(a.rs));
  return (
    <div className="tree">
      {customers.map(({ c, rs }) => (
        <div key={c}>
          <div className="node l0" onClick={() => toggle(c)}>
            <span className="tw">{isOpen(c) ? "▾" : "▸"}</span><b>{c}</b>
            <span className="meta"> · {fmtRupees(valueOnce(rs))} at risk · {rs.length} problems</span>
          </div>
          {isOpen(c) && uniq(rs.map((r) => r.so_id)).map((so) => {
            const os = rs.filter((r) => r.so_id === so), o = os[0], ko = c + so;
            return (
              <div key={so}>
                <div className="node l1" onClick={() => toggle(ko)}>
                  <span className="tw">{isOpen(ko) ? "▾" : "▸"}</span><b>{so}</b>
                  <span className="meta"> · due {shortDate(o.so_due_date)} · order value {o.so_value ? fmtRupees(o.so_value) : "–"} · {fmtRupees(valueOnce(os))} at risk</span>
                </div>
                {isOpen(ko) && uniq(os.map((r) => r.fg_code)).map((fg) => {
                  const ps = os.filter((r) => r.fg_code === fg).sort(urgent), p = ps[0], kp = ko + fg;
                  return (
                    <div key={fg}>
                      <div className="node l2" onClick={() => toggle(kp)}>
                        <span className="tw">{isOpen(kp) ? "▾" : "▸"}</span><b>{p.fg_name}</b>
                        <span className="meta"> · build {shortDate(p.build_date)} · {fmtUnits(p.planned_qty)} units · {p.value_at_risk === null ? "no price" : fmtRupees(p.value_at_risk)} at risk · {ps.length} parts</span>
                      </div>
                      {isOpen(kp) && (
                        <table className="tbl l3">
                          <tbody>{ps.map((r) => (
                            <tr key={r.id} className={r.mismatches.length ? "odd" : ""}>
                              <td><b>{r.rm_name}</b><div className="sub">{r.rm_code}{r.po_id ? ` · ${r.po_id}` : ""}{r.vendor ? ` · ${r.vendor}` : ""}</div></td>
                              <td className="n">{fmtUnits(r.qty_usable)} of {fmtUnits(r.qty_needed)}<div className="sub">usable of needed</div></td>
                              <td>{r.stage}<div className="sub">{r.owner} · {r.days_in_stage} days</div></td>
                              <td><Sev s={r.severity} /><div className="sub">{r.root_cause}</div></td>
                              <td className="why">{r.mismatches.map((m, i) => <div key={i} className="miss">⚠ {m}</div>)}</td>
                            </tr>
                          ))}</tbody>
                        </table>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function mismatchSummary(rows: Row[]) {
  const kinds = new Map<string, number>();
  rows.forEach((r) => r.mismatches.forEach((m) => {
    const k = m.includes("usable") ? "usable quantity differs" : m.includes("cancelled") ? "order is cancelled"
      : m.includes("never ordered") ? "product not on the order" : m.split(" but ")[0].replace(/[A-Z]{2}-[\w-]+/g, "").trim();
    kinds.set(k, (kinds.get(k) ?? 0) + 1);
  }));
  return [...kinds.entries()].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n} ${k}`).join(", ") || "all rows match";
}

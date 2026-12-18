// Day -> order -> product (parts) -> PO -> supplier. Each screen reads the same saved
// forecast as the month screen, so a day's or an order's units are exactly the rows above it.
import type { Go } from "./App";
import { DayView, OrderView, POView, ProductView, SupplierView, fmtPct, fmtUnits, longDate, monthEnd, shortDate } from "./api";
import { ChaseRow, Legend, Loading, UnitCells, UnitTiles, unitHeads, useGet } from "./parts";

const Q = `?month=${new URLSearchParams(location.search).get("month") ?? "2026-12"}&as_of=${new URLSearchParams(location.search).get("as_of") ?? "2026-12-15"}`;

function Head({ kicker, title, sub }: { kicker: string; title: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <section className="hero small">
      <div className="kicker">{kicker}</div>
      <h1>{title}</h1>
      {sub && <p className="range">{sub}</p>}
    </section>
  );
}

const max = (rows: { planned: number }[]) => Math.max(1, ...rows.map((r) => r.planned));

// --------------------------------------------------------------------------- day
export function DayScreen({ date, go }: { date: string; go: Go }) {
  const [v, err] = useGet<DayView>(`/api/day/${date}${Q}`);
  if (!v) return <Loading err={err} />;
  const m = max(v.rows);
  return (
    <main className="page">
      <Head kicker={`Plan day · ${longDate(v.date)}`}
        title={<>Of the {fmtUnits(v.planned)} units planned for {shortDate(v.date)}, we expect <span className="num">{fmtUnits(v.expected)}</span> built by {monthEnd(v.month)}</>}
        sub={<>{v.past ? "Built" : "Expected"} on the day itself: <b>{fmtUnits(v.on_day)}</b>. The rest {v.past ? "can still be" : "would be"} built late, before month end.</>} />
      <UnitTiles t={v} />
      <section className="panel">
        <h2>Orders planned this day <span className="hint">click a row to open the order</span></h2>
        <Legend />
        <table className="tbl">
          <thead><tr><th>Order</th><th>Product</th><th className="n">On the day</th>{unitHeads}<th>Main reason for the miss</th></tr></thead>
          <tbody>
            {v.rows.map((r) => (
              <tr key={r.so_id + r.fg_code} className="click" onClick={() => go({ kind: "order", id: r.so_id })}>
                <td><b>{r.so_id}</b></td><td>{r.product}</td><td className="n">{fmtUnits(r.on_day)}</td><UnitCells t={r} max={m} /><td className="why">{r.why ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}

// --------------------------------------------------------------------------- order
export function OrderScreen({ so, go }: { so: string; go: Go }) {
  const [v, err] = useGet<OrderView>(`/api/order/${so}${Q}`);
  if (!v) return <Loading err={err} />;
  const m = max(v.products);
  return (
    <main className="page">
      <Head kicker={`Order ${v.so_id} · ${v.customer ?? ""}${v.due_date ? ` · due ${shortDate(v.due_date)}` : ""}${v.salesperson ? ` · ${v.salesperson}` : ""}`}
        title={<>We expect <span className="num">{fmtUnits(v.expected)}</span> of {fmtUnits(v.planned)} planned units by {monthEnd(v.month)} ({fmtPct(v.score)})</>} />
      <UnitTiles t={v} />
      {v.plan_mistakes.map((p) => (
        <section key={p.fg_code} className="panel mistake">
          <h2>Plan mistake</h2>
          <div className="meta big-meta"><b>{p.action}.</b> Owner <b>{p.owner}</b>. These {fmtUnits(p.planned)} units are counted as missed.</div>
        </section>
      ))}
      <section className="panel">
        <h2>Products <span className="hint">click a product to see its parts</span></h2>
        <Legend />
        <table className="tbl">
          <thead><tr><th>Product</th>{unitHeads}</tr></thead>
          <tbody>
            {v.products.map((p) => (
              <tr key={p.fg_code} className="click" onClick={() => go({ kind: "product", id: p.fg_code })}>
                <td><b>{p.fg_code}</b> {p.product}{!p.ordered && <span className="flag"> not on the order</span>}</td>
                <UnitCells t={p} max={m} />
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="panel">
        <h2>What would help this order</h2>
        {v.chase.length === 0 && <p className="meta">Nothing to chase: every missing unit is a plan mistake or has no fix this month.</p>}
        <ol className="chase">
          {v.chase.map((c, i) => <ChaseRow key={i} c={c} rank={i + 1} go={go} whatif />)}
        </ol>
        {v.chase.length > 0 && v.chase[0].units_if_all_done > v.chase[0].units_gained && (
          <p className="note">Doing every action found for this order today would gain {fmtUnits(v.chase[0].units_if_all_done)} units.
            {" "}The other {fmtUnits(v.will_miss - v.chase[0].units_if_all_done)} missed units are also short of other parts: open a product to see which.</p>
        )}
        {v.chase.length > 0 && v.chase[0].units_if_all_done <= v.chase[0].units_gained && v.will_miss > v.chase[0].units_gained && (
          <p className="note">The other {fmtUnits(v.will_miss - v.chase[0].units_gained)} missed units are also short of other parts: open a product to see which.</p>
        )}
      </section>
    </main>
  );
}

// --------------------------------------------------------------------------- product -> parts
export function ProductScreen({ so, fg, go }: { so: string; fg: string; go: Go }) {
  const [v, err] = useGet<ProductView>(`/api/order/${so}/product/${fg}${Q}`);
  if (!v) return <Loading err={err} />;
  const bought = v.parts.filter((p) => !p.consumable);
  const stock = v.parts.filter((p) => p.consumable);
  return (
    <main className="page">
      <Head kicker={`Order ${v.so_id} · ${v.fg_code}`}
        title={<>{v.product}: <span className="num">{fmtUnits(v.expected)}</span> of {fmtUnits(v.planned)} units expected by {monthEnd(v.month)}</>}
        sub={v.bom_status !== "approved" ? <b className="miss">Parts list (BOM) is {v.bom_status}: nothing can be built until it is approved.</b> : undefined} />
      <UnitTiles t={v} />
      <section className="panel">
        <h2>Parts <span className="hint">the product needs all of them; the scarcest one decides</span></h2>
        <table className="tbl parts">
          <thead><tr>
            <th>Part</th><th className="n">Needed</th><th className="n">Usable now</th><th className="n">On open POs</th>
            <th className="n">Expected by {monthEnd(v.month)}</th><th className="n">Chance of enough</th>
            <th className="n">Units it can't cover</th><th>Why short</th><th>PO</th>
          </tr></thead>
          <tbody>
            {bought.map((p) => (
              <tr key={p.rm_code} className={p.units_short > 0 ? "short" : ""}>
                <td><b>{p.part}</b><div className="sub">{p.rm_code} · {p.qty_per_unit} per unit</div></td>
                <td className="n">{fmtUnits(p.needed)}</td><td className="n">{fmtUnits(p.usable_now)}</td>
                <td className="n">{fmtUnits(p.on_open_po)}{p.waiting_qc > 0 && <div className="sub">+{fmtUnits(p.waiting_qc)} in QC</div>}</td>
                <td className="n">{p.expected_by_month_end === null ? "–" : fmtUnits(p.expected_by_month_end)}</td>
                <td className="n">{fmtPct(p.chance_enough)}</td>
                <td className="n miss">{p.units_short > 0 ? fmtUnits(p.units_short) : ""}</td>
                <td className="why">{p.reason ?? ""}</td>
                <td>{p.pos.map((x) => <div key={x.po_line_id}><a onClick={() => go({ kind: "po", id: x.po_id })}>{x.po_id}</a></div>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {stock.length > 0 && (
          <p className="foot">Also uses {stock.length} stock items never bought per order ({stock.map((p) => p.part).join(", ")}); assumed always available.</p>
        )}
      </section>
      <p className="foot">"Needed" counts everything this order still has to build up to {monthEnd(v.month)}, including other products sharing the part and
        last month's leftovers. "Expected" and "chance" are from the same simulated months as every other number.</p>
    </main>
  );
}

// --------------------------------------------------------------------------- PO
export function POScreen({ po, go }: { po: string; go: Go }) {
  const [v, err] = useGet<POView>(`/api/po/${po}${Q}`);
  if (!v) return <Loading err={err} />;
  return (
    <main className="page">
      <Head kicker={`Purchase order · for order ${v.so_id}`}
        title={<>{v.po_id} from <a onClick={() => go({ kind: "supplier", id: v.supplier_id })}>{v.supplier}</a></>}
        sub={<>{v.approved ? <>Approved {shortDate(v.approved)}</> : <b className="miss">Waiting for approval by {v.approver}</b>}
          {" "}· raised {shortDate(v.created)} by {v.buyer} · {v.lane}</>} />
      <section className="panel">
        <h2>Lines</h2>
        <table className="tbl">
          <thead><tr><th>Part</th><th className="n">Ordered</th><th className="n">Arrived</th><th className="n">Passed QC</th>
            <th>Promised</th><th className="n">Chance usable by {monthEnd(v.month)}</th><th className="n">Units of {v.so_id} it holds back</th></tr></thead>
          <tbody>
            {v.lines.map((l) => (
              <tr key={l.po_line_id}>
                <td><b>{l.part}</b><div className="sub">{l.po_line_id}</div></td>
                <td className="n">{fmtUnits(l.qty)}</td><td className="n">{fmtUnits(l.received)}</td>
                <td className="n">{fmtUnits(l.passed_qc)}{l.waiting_qc > 0 && <div className="sub">{fmtUnits(l.waiting_qc)} in QC</div>}</td>
                <td className={l.promised_date < v.as_of && l.received < l.qty ? "miss" : ""}>{shortDate(l.promised_date)}</td>
                <td className="n">{l.chance_by_month_end === null ? "arrived" : fmtPct(l.chance_by_month_end)}</td>
                <td className="n">{l.units_held > 0 ? fmtUnits(l.units_held) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="foot">"Holds back" counts the units this part is short for, averaged over the simulated months. A unit short of two parts counts on both.</p>
      </section>
      {v.chase.length > 0 && (
        <section className="panel">
          <h2>Chase items that include this PO</h2>
          <ol className="chase">{v.chase.map((c, i) => <ChaseRow key={i} c={c} go={go} />)}</ol>
        </section>
      )}
      {v.receipts.length > 0 && (
        <section className="panel">
          <h2>Deliveries</h2>
          <table className="tbl">
            <thead><tr><th>Receipt</th><th>Arrived</th><th className="n">Qty</th><th>Checked</th><th className="n">Passed</th><th className="n">Rejected</th></tr></thead>
            <tbody>{v.receipts.map((r) => (
              <tr key={r.receipt_id}><td>{r.receipt_id}</td><td>{shortDate(r.arrived)}</td><td className="n">{fmtUnits(r.qty)}</td>
                <td>{r.checked ? shortDate(r.checked) : <span className="miss">waiting</span>}</td>
                <td className="n">{r.passed ?? ""}</td><td className="n">{r.rejected ?? ""}</td></tr>
            ))}</tbody>
          </table>
        </section>
      )}
    </main>
  );
}

// --------------------------------------------------------------------------- supplier
export function SupplierScreen({ vendor, go }: { vendor: string; go: Go }) {
  const [v, err] = useGet<SupplierView>(`/api/supplier/${vendor}${Q}`);
  if (!v) return <Loading err={err} />;
  const h = v.history;
  return (
    <main className="page">
      <Head kicker={`Supplier · ${v.lane} · ${v.country}`} title={v.supplier}
        sub={<>History up to {shortDate(v.as_of)}: {h.lines_arrived} of {v.po_lines} PO lines delivered</>} />
      <section className="tiles">
        <div className="tile"><div className="tile-label">Delivered late</div><div className="tile-value">{fmtPct(h.share_late)}</div>
          <div className="tile-note">first delivery after the promised date</div></div>
        <div className="tile"><div className="tile-label">Typical delay when late</div><div className="tile-value">{fmtUnits(h.median_days_late)}<span className="unit"> days</span></div></div>
        <div className="tile"><div className="tile-label">Typical PO to delivery</div><div className="tile-value">{h.median_lead_days === null ? "–" : fmtUnits(h.median_lead_days)}<span className="unit"> days</span></div></div>
        <div className="tile"><div className="tile-label">Passed quality check</div><div className="tile-value">{fmtPct(h.share_passed_qc)}</div></div>
      </section>
      <section className="panel">
        <h2>Open PO lines <span className="hint">biggest effect on this month first</span></h2>
        <table className="tbl">
          <thead><tr><th>PO</th><th>Order</th><th>Part</th><th className="n">Still to come</th><th>Promised</th><th>Approved</th>
            <th className="n">Chance usable by month end</th><th className="n">Units held back</th></tr></thead>
          <tbody>
            {v.open_lines.map((l) => (
              <tr key={l.po_line_id} className="click" onClick={() => go({ kind: "po", id: l.po_id })}>
                <td><b>{l.po_id}</b></td><td>{l.so_id}</td><td>{l.part}</td><td className="n">{fmtUnits(l.open_qty)}</td>
                <td className={l.promised_date < v.as_of ? "miss" : ""}>{shortDate(l.promised_date)}</td>
                <td>{l.approved ? "yes" : <span className="miss">no</span>}</td>
                <td className="n">{fmtPct(l.chance_by_month_end)}</td>
                <td className="n">{l.units_held > 0 ? fmtUnits(l.units_held) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}

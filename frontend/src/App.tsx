import { useEffect, useState } from "react";
import MonthScreen from "./MonthScreen";
import { DayScreen, OrderScreen, POScreen, ProductScreen, SupplierScreen } from "./Drill";
import { DataProblemsScreen, TrustScreen, WhatIfScreen } from "./Tools";
import InboxScreen from "./Inbox";
import { shortDate } from "./api";

// The address is the drill path, so the breadcrumb is just the path read back:
//   #/day/2026-12-16/order/SO-170/product/CH-75-AS/po/PO-5247/supplier/V05
// Every step keeps where you came from, and Back in the browser works.
export type Step = { kind: "day" | "order" | "product" | "po" | "supplier"; id: string };

const TOOLS = ["whatif", "trust", "data", "inbox"];
const page = (hash: string) => hash.replace(/^#\/?/, "").split(/[/?]/)[0];

function parse(hash: string): Step[] {
  if (TOOLS.includes(page(hash))) return [];
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const out: Step[] = [];
  for (let i = 0; i + 1 < parts.length; i += 2) out.push({ kind: parts[i] as Step["kind"], id: parts[i + 1] });
  return out;
}

export const href = (steps: Step[]) => "#/" + steps.map((s) => `${s.kind}/${encodeURIComponent(s.id)}`).join("/");

const label = (s: Step) => (s.kind === "day" ? shortDate(s.id) : s.id);

export default function App() {
  const [steps, setSteps] = useState(parse(location.hash));
  const [top, setTop] = useState(page(location.hash));
  useEffect(() => {
    const on = () => { setSteps(parse(location.hash)); setTop(page(location.hash)); window.scrollTo(0, 0); };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);

  const last = steps[steps.length - 1];
  // "go" adds a step after the current path; links on any screen use it
  const go = (s: Step) => {
    // keep the trail short and sensible: going to an order from inside another order starts again from there
    const keep = steps.filter((x) => x.kind !== s.kind && order(x.kind) < order(s.kind));
    location.hash = href([...keep, s]);
  };

  const tool = TOOLS.includes(top);
  return (
    <>
      <nav className="topnav">
        <a href="#/" className={!tool ? "on" : ""}>Month and drill-down</a>
        <a href="#/whatif" className={top === "whatif" ? "on" : ""}>What-if</a>
        <a href="#/trust" className={top === "trust" ? "on" : ""}>Can we trust this?</a>
        <a href="#/data" className={top === "data" ? "on" : ""}>Data problems</a>
        <a href="#/inbox" className={top === "inbox" ? "on" : ""}>Inbox</a>
      </nav>
      {top === "whatif" && <WhatIfScreen go={go} />}
      {top === "trust" && <TrustScreen go={go} />}
      {top === "data" && <DataProblemsScreen />}
      {top === "inbox" && <InboxScreen />}
      {!tool && steps.length > 0 && (
        <nav className="crumbs">
          <a href="#/">Month</a>
          {steps.map((s, i) => (
            <span key={i}> › {i === steps.length - 1 ? <b>{label(s)}</b> : <a href={href(steps.slice(0, i + 1))}>{label(s)}</a>}</span>
          ))}
        </nav>
      )}
      {!tool && !last && <MonthScreen go={go} />}
      {last?.kind === "day" && <DayScreen key={last.id} date={last.id} go={go} />}
      {last?.kind === "order" && <OrderScreen key={last.id} so={last.id} go={go} />}
      {last?.kind === "product" && <ProductScreen key={last.id} so={steps.find((s) => s.kind === "order")?.id ?? ""} fg={last.id} go={go} />}
      {last?.kind === "po" && <POScreen key={last.id} po={last.id} go={go} />}
      {last?.kind === "supplier" && <SupplierScreen key={last.id} vendor={last.id} go={go} />}
    </>
  );
}

const ORDER = ["day", "order", "product", "po", "supplier"];
const order = (k: string) => ORDER.indexOf(k);
export type Go = (s: Step) => void;

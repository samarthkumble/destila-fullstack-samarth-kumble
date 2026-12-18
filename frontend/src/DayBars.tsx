import { useState } from "react";
import { Day, dayNum, fmtUnits, shortDate } from "./api";

// One stacked bar per planned build day: built (dark) + still expected (light) + will miss (orange).
// Segments sum to the day's planned units, so the bars add up to the headline.
const W = 1180, H = 300, PAD_L = 56, PAD_B = 36, PAD_T = 12, GAP = 2;

export default function DayBars({ days, asOf, onPick }: { days: Day[]; asOf: string; onPick?: (date: string) => void }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...days.map((d) => d.planned));
  const top = Math.ceil(max / 250) * 250;
  const plotW = W - PAD_L, plotH = H - PAD_B - PAD_T;
  const slot = plotW / days.length, barW = Math.min(30, slot * 0.62);
  const y = (v: number) => PAD_T + plotH - (v / top) * plotH;
  const ticks = [0, top / 2, top];
  const todayIdx = days.findIndex((d) => d.build_date >= asOf);

  return (
    <div className="bars">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Planned units per day: built, still expected, will miss">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD_L} x2={W} y1={y(t)} y2={y(t)} className="grid" />
            <text x={PAD_L - 10} y={y(t) + 6} className="axis" textAnchor="end">{fmtUnits(t)}</text>
          </g>
        ))}
        {todayIdx > 0 && (
          <g>
            <line x1={PAD_L + todayIdx * slot} x2={PAD_L + todayIdx * slot} y1={PAD_T - 4} y2={PAD_T + plotH} className="today" />
            <text x={PAD_L + todayIdx * slot + 6} y={PAD_T + 14} className="today-label">Today</text>
          </g>
        )}
        {days.map((d, i) => {
          const x = PAD_L + i * slot + (slot - barW) / 2;
          const segs = [
            { v: d.built, cls: "seg-built" },
            { v: d.still_expected, cls: "seg-expected" },
            { v: d.will_miss, cls: "seg-miss" },
          ];
          let acc = 0;
          return (
            <g key={d.build_date} style={{ cursor: onPick ? "pointer" : undefined }} onClick={() => onPick?.(d.build_date)} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={PAD_L + i * slot} y={PAD_T} width={slot} height={plotH} fill="transparent" />
              {segs.map((s, k) => {
                if (s.v <= 0) { return null; }
                const y0 = y(acc), y1 = y(acc + s.v);
                acc += s.v;
                const h = Math.max(y0 - y1 - (k > 0 ? GAP : 0), 1);
                return <rect key={k} x={x} y={y1} width={barW} height={h} rx={k === segs.length - 1 || acc === d.planned ? 4 : 0} className={s.cls} />;
              })}
              <text x={x + barW / 2} y={H - 10} className="axis" textAnchor="middle">{dayNum(d.build_date)}</text>
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div className="tip" style={{ left: `${((PAD_L + hover * slot + slot / 2) / W) * 100}%` }}>
          <b>{shortDate(days[hover].build_date)}</b>
          <div>Planned <b>{fmtUnits(days[hover].planned)}</b></div>
          <div><i className="sw seg-built" />Built <b>{fmtUnits(days[hover].built)}</b></div>
          <div><i className="sw seg-expected" />Still expected <b>{fmtUnits(days[hover].still_expected)}</b></div>
          <div><i className="sw seg-miss" />Will miss <b>{fmtUnits(days[hover].will_miss)}</b></div>
          {onPick && <div className="muted">Click to open the day</div>}
        </div>
      )}
    </div>
  );
}

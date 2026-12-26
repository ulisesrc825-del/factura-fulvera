import { useState } from "react";
import { money, moneyCompact, periodLabel } from "../lib/format";

/** Barras de una sola serie (sin leyenda), con tooltip por barra y tabla accesible. */
export function BarChart({ data, label }: { data: { period: string; value: string; hint?: string }[]; label: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 560, H = 220, PADL = 48, PADB = 28, PADT = 12;
  const values = data.map((d) => Number(d.value));
  const max = Math.max(1, ...values);
  const nice = niceMax(max);
  const plotW = W - PADL - 8, plotH = H - PADB - PADT;
  const slot = plotW / data.length;
  const bw = Math.min(44, slot * 0.56);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * nice);

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={label}>
        {ticks.map((t) => {
          const y = PADT + plotH - (t / nice) * plotH;
          return (
            <g key={t}>
              <line x1={PADL} x2={W - 8} y1={y} y2={y} stroke="#E2E8F0" strokeWidth={1} strokeDasharray={t === 0 ? undefined : "3 4"} />
              <text x={PADL - 8} y={y + 4} textAnchor="end" fontSize={11} fill="#64748B">{moneyCompact(t)}</text>
            </g>
          );
        })}
        {data.map((d, i) => {
          const v = values[i];
          const h = Math.max(v > 0 ? 3 : 0, (v / nice) * plotH);
          const x = PADL + slot * i + (slot - bw) / 2;
          const y = PADT + plotH - h;
          const r = Math.min(4, h);
          return (
            <g key={d.period} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={PADL + slot * i} y={PADT} width={slot} height={plotH} fill="transparent" />
              {h > 0 && (
                <path
                  d={`M${x},${y + plotH * 0 + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + bw - r} Q${x + bw},${y} ${x + bw},${y + r} V${y + h} Z`}
                  fill={hover === null || hover === i ? "#6D28D9" : "#C4B5FD"}
                  className="transition-colors"
                />
              )}
              <text x={x + bw / 2} y={H - 8} textAnchor="middle" fontSize={11} fill={hover === i ? "#0F172A" : "#64748B"} fontWeight={hover === i ? 600 : 400}>
                {periodLabel(d.period)}
              </text>
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div
          className="pointer-events-none absolute -translate-x-1/2 rounded-lg bg-slate-900 px-3 py-2 text-xs text-white shadow-lg"
          style={{ left: `${((PADL + slot * hover + slot / 2) / W) * 100}%`, top: 0 }}
        >
          <p className="font-semibold">{periodLabel(data[hover].period)}</p>
          <p className="tabular-nums">{money(data[hover].value)}</p>
          {data[hover].hint && <p className="text-slate-300">{data[hover].hint}</p>}
        </div>
      )}
      <table className="sr-only">
        <caption>{label}</caption>
        <tbody>
          {data.map((d) => (
            <tr key={d.period}>
              <th>{d.period}</th>
              <td>{money(d.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function niceMax(v: number) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

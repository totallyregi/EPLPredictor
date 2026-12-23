'use client';

import { useState } from 'react';
import type { Week } from '../../lib/fpl';

export default function SeasonChart({ weeks }: { weeks: Week[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 720, H = 190, L = 30, B = 24, T = 10;
  const top = Math.ceil(Math.max(...weeks.flatMap((w) => [w.points, w.average]), 40) / 20) * 20;
  const step = (W - L) / weeks.length;
  const y = (v: number) => T + (1 - Math.max(0, v) / top) * (H - T - B);
  const bar = Math.min(24, step - 6);
  const w = weeks[hover ?? weeks.length - 1];
  return (
    <div>
      <p className="chart-read" aria-live="polite"><b>GW{w.gw}: {w.points} points</b> · average {w.average} · overall rank {w.rank.toLocaleString()} · {w.bench} left on bench{w.hit ? ` · −${w.hit} hit` : ''}</p>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Your points each gameweek compared with the FPL average" className="season" onMouseLeave={() => setHover(null)}>
        {[0, top / 2, top].map((v) => <g key={v}><line x1={L} x2={W} y1={y(v)} y2={y(v)} stroke="rgba(255,255,255,0.08)" /><text x={L - 6} y={y(v) + 4} textAnchor="end">{v}</text></g>)}
        {weeks.map((k, i) => {
          const cx = L + step * i + step / 2;
          return (
            <g key={k.gw} onMouseEnter={() => setHover(i)} onClick={() => setHover(i)}>
              <rect x={L + step * i} y={T} width={step} height={H - T} fill="transparent" />
              <path d={`M${cx - bar / 2},${y(0)}V${Math.min(y(0), y(k.points) + 4)}q0,-4 4,-4h${bar - 8}q4,0 4,4V${y(0)}z`} fill="#5b8cff" opacity={hover === null || hover === i ? 1 : 0.5} />
              <line x1={cx - bar / 2 - 2} x2={cx + bar / 2 + 2} y1={y(k.average)} y2={y(k.average)} stroke="#eef1f8" strokeWidth="2" />
              <text x={cx} y={H - 7} textAnchor="middle">{k.gw}</text>
            </g>
          );
        })}
      </svg>
      <p className="legend"><span><i className="you" />Your points, after hits</span><span><i className="avg" />FPL average</span></p>
    </div>
  );
}

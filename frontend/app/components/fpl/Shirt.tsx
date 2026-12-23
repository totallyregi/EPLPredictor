'use client';

import { useState } from 'react';
import type { FplPlayer } from '../../lib/fpl';

export default function Shirt({ p, size = 44 }: { p: FplPlayer; size?: number }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <span className="shirt-fallback" style={{ width: size, height: size }}>{p.team}</span>;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={`https://fantasy.premierleague.com/dist/img/shirts/standard/shirt_${p.team_code}${p.pos === 'GKP' ? '_1' : ''}-66.png`} alt="" width={size} height={size} style={{ objectFit: 'contain' }} loading="lazy" onError={() => setFailed(true)} />
  );
}

export function Flag({ p }: { p: FplPlayer }) {
  if (p.status === 'a' || !p.news) return null;
  const label = p.chance === null ? '!' : `${p.chance}%`;
  return <span className={`flag ${p.chance && p.chance >= 50 ? 'doubt' : 'out'}`} title={p.news} aria-label={p.news}>{label}</span>;
}

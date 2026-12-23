'use client';

import { useState } from 'react';
import type { FplPlayer, Overview } from '../../lib/fpl';
import { fixtureText } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

const GOAL = { GKP: 10, DEF: 6, MID: 5, FWD: 4 };
/** Chance of at least one goal or assist, from the expected number of each. */
const returns = (p: FplPlayer) => 1 - Math.exp(-(p.parts.goals / GOAL[p.pos] + p.parts.assists / 3));

export default function Captains({ data, mine, onPlayer }: { data: Overview; mine: Set<number>; onPlayer: (id: number) => void }) {
  const [only, setOnly] = useState(false);
  const useMine = only && mine.size > 0;
  const rows = [...data.players].filter((p) => !useMine || mine.has(p.id)).sort((a, b) => b.xp[0] - a.xp[0]).slice(0, 12);
  const top = rows[0]?.xp[0] || 1;
  const risky = data.players.filter((p) => p.owned < 10).sort((a, b) => b.xp[0] - a.xp[0]).slice(0, 5);
  return (
    <div className="fpl-stack">
      <section className="glass card-pad">
        <div className="sub-head"><h3>Best captains for GW{data.gameweeks[0].gw}</h3>{mine.size > 0 && <label className="check"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />Only my players</label>}</div>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Player</th><th>Match</th><th className="wide">Points as captain</th><th className="n">Goal or assist</th><th className="n">Starts</th><th className="n">Owned</th></tr></thead>
          <tbody>{rows.map((p) => (
            <tr key={p.id}><td><button type="button" className="who" onClick={() => onPlayer(p.id)}><Shirt p={p} size={30} /><span><b>{p.name} <Flag p={p} /></b><small>{p.team} · {p.pos}{p.penalties ? ' · takes penalties' : ''}{mine.has(p.id) ? ' · yours' : ''}</small></span></button></td>
              <td className="nowrap">{fixtureText(p.fixtures[0])}</td>
              <td className="wide"><span className="meter"><i style={{ width: `${(p.xp[0] / top) * 100}%` }} /></span><b>{(p.xp[0] * 2).toFixed(1)}</b></td>
              <td className="n">{Math.round(returns(p) * 100)}%</td><td className="n">{Math.round(p.start * 100)}%</td><td className="n muted">{p.owned.toFixed(0)}%</td></tr>
          ))}</tbody></table></div>
        <p className="footnote">Captain points are doubled. Defenders can rank highly through clean sheets and defensive actions, but forwards have more very big scores.</p>
      </section>
      <section className="glass card-pad">
        <h3>If you need to gamble</h3>
        <p className="muted">The best picks owned by fewer than 10% of managers. Useful when you&apos;re chasing in a mini-league.</p>
        <ul className="picks">{risky.map((p) => <li key={p.id}><button type="button" className="who" onClick={() => onPlayer(p.id)}><Shirt p={p} size={34} /><span><b>{p.name}</b><small>{fixtureText(p.fixtures[0])} · {p.owned.toFixed(1)}% owned</small></span></button><b>{(p.xp[0] * 2).toFixed(1)}</b></li>)}</ul>
      </section>
    </div>
  );
}

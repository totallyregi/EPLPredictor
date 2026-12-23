'use client';

import { useState } from 'react';
import type { FplPlayer, Overview } from '../../lib/fpl';
import { money } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

const change = (v: number) => (v ? `${v > 0 ? '+' : '−'}£${Math.abs(v).toFixed(1)}m` : 'None');

export default function Market({ data, mine, onPlayer }: { data: Overview; mine: Set<number>; onPlayer: (id: number) => void }) {
  const [only, setOnly] = useState(false);
  const pool = only && mine.size ? data.players.filter((p) => mine.has(p.id)) : data.players;
  const up = pool.filter((p) => p.price_progress > 0).sort((a, b) => b.price_progress - a.price_progress).slice(0, 12);
  const down = pool.filter((p) => p.price_progress < 0).sort((a, b) => a.price_progress - b.price_progress).slice(0, 12);
  const news = pool.filter((p) => p.news && p.status !== 'a').sort((a, b) => b.owned - a.owned).slice(0, 40);
  const table = (title: string, rows: FplPlayer[], empty: string) => (
    <section className="glass card-pad"><h3>{title}</h3>
      {rows.length ? <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Player</th><th className="n">Price</th><th className="n">Progress</th><th className="n">This week</th></tr></thead>
        <tbody>{rows.map((p) => <tr key={p.id}><td><button type="button" className="who" onClick={() => onPlayer(p.id)}><Shirt p={p} size={28} /><span><b>{p.name}</b><small>{p.team} · {p.owned.toFixed(1)}% owned{mine.has(p.id) ? ' · yours' : ''}</small></span></button></td><td className="n">{money(p.price)}</td><td className="n total">{Math.abs(p.price_progress)}%</td><td className="n muted">{change(p.price_week)}</td></tr>)}</tbody></table></div> : <p className="muted">{empty}</p>}
    </section>
  );
  return (
    <div className="fpl-stack">
      {mine.size > 0 && <label className="check"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />Only my players</label>}
      <div className="fpl-cols even">{table('Closest to a price rise', up, 'Nobody is moving towards a rise.')}{table('Closest to a price fall', down, 'Nobody is moving towards a fall.')}</div>
      <p className="footnote">Progress is FPL&apos;s own figure. At 100% the price is due to change overnight, though it can swing back before then.</p>
      <section className="glass card-pad"><h3>Injuries and suspensions</h3>
        {news.length ? <ul className="news">{news.map((p) => <li key={p.id}><button type="button" className="who" onClick={() => onPlayer(p.id)}><Shirt p={p} size={28} /><span><b>{p.name} <Flag p={p} /></b><small>{p.team} · {p.owned.toFixed(1)}% owned</small></span></button><span>{p.news}</span></li>)}</ul> : <p className="muted">No injury news{only ? ' for your players' : ''}.</p>}
      </section>
    </div>
  );
}

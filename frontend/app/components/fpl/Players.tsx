'use client';

import { useMemo, useState } from 'react';
import type { FplPlayer, Overview, Pos } from '../../lib/fpl';
import { fixtureText, money } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

type Sort = 'total' | 'next' | 'value' | 'price' | 'owned';
const SORTS: [Sort, string][] = [['total', 'Next 5 gameweeks'], ['next', 'Next gameweek'], ['value', 'Points per £m'], ['price', 'Price'], ['owned', 'Ownership']];
const score: Record<Sort, (p: FplPlayer) => number> = { total: (p) => p.xp_total, next: (p) => p.xp[0], value: (p) => p.xp_total / p.price, price: (p) => p.price, owned: (p) => p.owned };
const PAGE = 30;

const ROWS: [string, (p: FplPlayer) => number, (v: number) => string, 'high' | 'low'][] = [
  ['Price', (p) => p.price, money, 'low'],
  ['Next gameweek', (p) => p.xp[0], (v) => v.toFixed(1), 'high'],
  ['Next 5 gameweeks', (p) => p.xp_total, (v) => v.toFixed(1), 'high'],
  ['Points per £m', (p) => p.xp_total / p.price, (v) => v.toFixed(2), 'high'],
  ['Chance to start', (p) => p.start, (v) => `${Math.round(v * 100)}%`, 'high'],
  ['Points so far', (p) => p.points, String, 'high'],
  ['FPL form', (p) => p.form, (v) => v.toFixed(1), 'high'],
];

function Compare({ players, gameweeks, onRemove }: { players: FplPlayer[]; gameweeks: Overview['gameweeks']; onRemove: (id: number) => void }) {
  return (
    <section className="glass card-pad compare">
      <h3>{players.length === 1 ? 'Tick another player to compare' : 'Compare players'}</h3>
      <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th />{players.map((p) => <th key={p.id} className="n">{p.name} <button type="button" className="link" onClick={() => onRemove(p.id)} aria-label={`Remove ${p.name}`}>×</button></th>)}</tr></thead>
        <tbody>
          {ROWS.map(([label, get, fmt, better]) => {
            const vals = players.map(get);
            const best = better === 'high' ? Math.max(...vals) : Math.min(...vals);
            return <tr key={label}><td>{label}</td>{players.map((p, i) => <td key={p.id} className={`n ${players.length > 1 && vals[i] === best ? 'best' : ''}`}>{fmt(vals[i])}</td>)}</tr>;
          })}
          {gameweeks.map((g, i) => <tr key={g.gw}><td>GW{g.gw}</td>{players.map((p) => <td key={p.id} className="n">{fixtureText(p.fixtures[i])} <b>{p.xp[i].toFixed(1)}</b></td>)}</tr>)}
        </tbody></table></div>
    </section>
  );
}

export default function Players({ data, onPlayer }: { data: Overview; onPlayer: (id: number) => void }) {
  const [pos, setPos] = useState<Pos | 'ALL'>('ALL');
  const [team, setTeam] = useState('');
  const [sort, setSort] = useState<Sort>('total');
  const [max, setMax] = useState('');
  const [query, setQuery] = useState('');
  const [rare, setRare] = useState(false);
  const [shown, setShown] = useState(PAGE);
  const [picked, setPicked] = useState<number[]>([]);
  const compare = picked.map((id) => data.players.find((p) => p.id === id)).filter((p): p is FplPlayer => Boolean(p));
  const toggle = (id: number) => setPicked((c) => (c.includes(id) ? c.filter((x) => x !== id) : c.length < 4 ? [...c, id] : c));
  const teams = useMemo(() => Array.from(new Set(data.players.map((p) => p.team))).sort(), [data]);
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return data.players
      .filter((p) => (pos === 'ALL' || p.pos === pos) && (!team || p.team === team) && (!max || p.price <= Number(max)) && (!rare || p.owned < 10) && (!q || `${p.name} ${p.full_name}`.toLowerCase().includes(q)))
      .sort((a, b) => score[sort](b) - score[sort](a));
  }, [data, pos, team, max, rare, query, sort]);

  return (
    <div>
      <div className="fpl-filters">
        <label>Search<input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Player name" /></label>
        <label>Position<select value={pos} onChange={(e) => setPos(e.target.value as Pos | 'ALL')}><option value="ALL">All</option><option value="GKP">Goalkeepers</option><option value="DEF">Defenders</option><option value="MID">Midfielders</option><option value="FWD">Forwards</option></select></label>
        <label>Club<select value={team} onChange={(e) => setTeam(e.target.value)}><option value="">All</option>{teams.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label>Max price<select value={max} onChange={(e) => setMax(e.target.value)}><option value="">Any</option>{[4.5, 5, 5.5, 6, 7, 8, 9, 10, 12].map((v) => <option key={v} value={v}>{money(v)}</option>)}</select></label>
        <label>Sort by<select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <label className="check"><input type="checkbox" checked={rare} onChange={(e) => setRare(e.target.checked)} />Under 10% owned</label>
      </div>
      {compare.length > 0 && <Compare players={compare} gameweeks={data.gameweeks} onRemove={toggle} />}
      <div className="glass fpl-scroll">
        <table className="fpl-table">
          <thead><tr><th>Compare</th><th>Player</th><th className="n">Price</th><th className="n">Owned</th>{data.gameweeks.map((g) => <th key={g.gw} className="n">GW{g.gw}</th>)}<th className="n">Total</th></tr></thead>
          <tbody>
            {rows.slice(0, shown).map((p) => (
              <tr key={p.id}>
                <td className="check"><input type="checkbox" checked={picked.includes(p.id)} disabled={picked.length >= 4 && !picked.includes(p.id)} onChange={() => toggle(p.id)} aria-label={`Compare ${p.name}`} /></td>
                <td><button type="button" className="who" onClick={() => onPlayer(p.id)}><Shirt p={p} size={30} /><span><b>{p.name} <Flag p={p} /></b><small>{p.team} · {p.pos}</small></span></button></td>
                <td className="n">{money(p.price)}</td>
                <td className="n muted">{p.owned.toFixed(1)}%</td>
                {p.xp.map((v, g) => <td key={g} className="n cell"><span style={{ background: `rgba(91,140,255,${Math.min(0.6, Math.max(0, v - 1) * 0.11)})` }}>{v.toFixed(1)}</span><small>{fixtureText(p.fixtures[g])}</small></td>)}
                <td className="n total">{p.xp_total.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="muted empty">No players match those filters.</p>}
      </div>
      {rows.length > shown && <button type="button" className="ghost more" onClick={() => setShown(shown + PAGE)}>Show more ({rows.length - shown} left)</button>}
      <p className="footnote">Projections already allow for the chance a player is injured or doesn&apos;t start. Select a name for the breakdown and past seasons, or tick up to four players to compare them.</p>
    </div>
  );
}

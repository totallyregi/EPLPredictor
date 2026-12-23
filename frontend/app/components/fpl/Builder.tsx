'use client';

import { FormEvent, useRef, useState } from 'react';
import type { BuiltSquad, FplPlayer, Overview } from '../../lib/fpl';
import { fplFetch, money } from '../../lib/fpl';
import Pitch from './Pitch';

function Picker({ label, help, players, chosen, other, onChange }: { label: string; help: string; players: FplPlayer[]; chosen: number[]; other: number[]; onChange: (ids: number[]) => void }) {
  const [q, setQ] = useState('');
  const s = q.trim().toLowerCase();
  const found = s.length > 1 ? players.filter((p) => !chosen.includes(p.id) && !other.includes(p.id) && `${p.name} ${p.full_name}`.toLowerCase().includes(s)).slice(0, 5) : [];
  return (
    <div className="picker">
      <label>{label}<input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={help} /></label>
      <div className="found">
        {found.map((p) => <button key={p.id} type="button" className="ghost" onClick={() => { onChange([...chosen, p.id]); setQ(''); }}>Add {p.name} · {p.team} · {money(p.price)}</button>)}
        {chosen.map((id) => { const p = players.find((x) => x.id === id); return <button key={id} type="button" className="ghost picked" onClick={() => onChange(chosen.filter((x) => x !== id))} aria-label={`Remove ${p?.name}`}>{p?.name} ×</button>; })}
      </div>
    </div>
  );
}

export default function Builder({ data, budget, onPlayer }: { data: Overview; budget: number; onPlayer: (id: number) => void }) {
  const [money_, setMoney] = useState(budget.toFixed(1));
  const [weeks, setWeeks] = useState(5);
  const [locked, setLocked] = useState<number[]>([]);
  const [banned, setBanned] = useState<number[]>([]);
  const [squad, setSquad] = useState<BuiltSquad | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = useRef(0);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const b = Number(money_);
    if (!(b >= 70 && b <= 130)) { setError('Enter a budget between £70m and £130m.'); return; }
    const n = ++request.current;
    setBusy(true);
    setError('');
    fplFetch<BuiltSquad>('squad', { budget: b, weeks, locked, banned })
      .then((r) => { if (n === request.current) setSquad(r); })
      .catch((x) => { if (n === request.current) setError(x.message); })
      .finally(() => { if (n === request.current) setBusy(false); });
  };
  return (
    <div className="fpl-cols">
      <form className="glass card-pad builder" onSubmit={submit}>
        <h3>Build the best squad</h3>
        <p className="muted">For a Wildcard, a Free Hit or a new team. Follows every FPL rule on positions, clubs and money.</p>
        <div className="row"><label>Budget (£m)<input inputMode="decimal" value={money_} onChange={(e) => setMoney(e.target.value)} /></label>
          <label>Plan for<select value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}><option value={5}>Next 5 gameweeks</option><option value={3}>Next 3 gameweeks</option><option value={1}>Next gameweek only (Free Hit)</option></select></label></div>
        <Picker label="Must have" help="Search for a player" players={data.players} chosen={locked} other={banned} onChange={setLocked} />
        <Picker label="Leave out" help="Search for a player" players={data.players} chosen={banned} other={locked} onChange={setBanned} />
        {error && <p className="err" role="alert">{error}</p>}
        <button type="submit" className="cta" disabled={busy}>{busy ? 'Building…' : 'Build squad'}</button>
      </form>
      <section className={`glass card-pad ${busy ? 'dim' : ''}`} aria-busy={busy}>
        {squad ? <><h3>{squad.points.toFixed(0)} projected points over {squad.gameweeks.length} gameweek{squad.gameweeks.length === 1 ? '' : 's'}</h3><p className="muted">Costs {money(squad.cost)}. Line-up shown for GW{squad.gameweeks[0].gw}.</p><div className="mt"><Pitch line={squad.lineup} players={squad.players} onPlayer={onPlayer} /></div></>
          : <p className="muted">{busy ? 'Checking every combination…' : 'Your squad will appear here.'}</p>}
      </section>
    </div>
  );
}

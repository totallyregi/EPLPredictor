'use client';

import { useEffect, useMemo, useState } from 'react';
import type { FplPlayer, Overview } from '../../lib/fpl';
import { money } from '../../lib/fpl';
import type { Saved, TeamState } from './useTeam';

export default function Edits({ team, overview }: { team: TeamState; overview: Overview }) {
  const { advice, busy, change: onChange } = team;
  const saved = team.saved as Saved;
  const [paid, setPaid] = useState('');
  const [out, setOut] = useState('');
  const [query, setQuery] = useState('');
  const [bank, setBank] = useState(saved.bank);
  const [free, setFree] = useState(saved.free);
  useEffect(() => { setBank(saved.bank); setFree(saved.free); }, [saved.bank, saved.free]);
  const all = useMemo(() => ({ ...Object.fromEntries(overview.players.map((p) => [p.id, p])), ...(advice?.players ?? {}) }) as Record<string, FplPlayer>, [overview, advice]);
  const owned = new Set(advice?.squad.map((s) => s.id));
  const leaving = out ? all[out] : null;
  const matches = leaving && query.trim().length > 1 ? overview.players.filter((p) => p.pos === leaving.pos && !owned.has(p.id) && p.buyable && `${p.name} ${p.full_name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 6) : [];
  const badBank = bank !== '' && !(Number(bank) >= 0 && Number(bank) <= 100);
  const add = (p: FplPlayer) => {
    const cost = Number(paid) >= 3 && Number(paid) <= 20 ? Number(paid) : p.price;
    const sale = advice?.squad.find((x) => x.id === Number(out))?.sell ?? 0;
    team.addMoves([{ out: Number(out), in: p.id, ...(cost !== p.price ? { paid: cost } : {}) }], (advice?.bank ?? 0) + sale - cost);
  };
  return (
    <details className="glass card-pad edits" open={saved.made.length > 0}>
      <summary>Already made transfers this week, or are the numbers wrong?</summary>
      <p className="muted">FPL keeps new transfers private until the deadline, so add them here.</p>
      {saved.made.length > 0 && (
        <ul className="made">{saved.made.map((m, i) => <li key={`${m.out}-${m.in}`}><span>{all[m.out]?.name ?? `Player ${m.out}`} → <b>{all[m.in]?.name ?? `Player ${m.in}`}</b></span>{i === saved.made.length - 1 && <button type="button" className="ghost" disabled={busy} onClick={() => onChange({ made: saved.made.slice(0, -1), bank: '', free: '' })}>Undo</button>}</li>)}</ul>
      )}
      {advice && (
        <div className="row">
          <label>Player out<select value={out} onChange={(e) => { setOut(e.target.value); setQuery(''); }}><option value="">Choose…</option>{advice.squad.map((s) => <option key={s.id} value={s.id}>{all[s.id].name} ({money(s.sell)})</option>)}</select></label>
          <label>Player in<input type="search" value={query} disabled={!out} onChange={(e) => setQuery(e.target.value)} placeholder={out ? 'Type a name' : 'Choose who left first'} /></label>
          <label>Price paid, if it has changed<input inputMode="decimal" value={paid} disabled={!out} onChange={(e) => setPaid(e.target.value)} placeholder="Today’s price" /></label>
        </div>
      )}
      {matches.length > 0 && <div className="found">{matches.map((p) => <button key={p.id} type="button" className="ghost" disabled={busy} onClick={() => { add(p); setOut(''); setQuery(''); setPaid(''); }}>{p.name} · {p.team} · {money(p.price)}</button>)}</div>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (!badBank) onChange({ bank, free }); }}>
        <label>Money in bank (£m)<input inputMode="decimal" value={bank} onChange={(e) => setBank(e.target.value)} placeholder={advice ? advice.bank.toFixed(1) : ''} aria-invalid={badBank} /></label>
        <label>Free transfers left<select value={free} onChange={(e) => setFree(e.target.value)}><option value="">Automatic{advice && !saved.free ? ` (${advice.free_transfers})` : ''}</option>{[0, 1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select></label>
        <button type="submit" className="ghost" disabled={busy || badBank}>Update</button>
      </form>
      {badBank && <p className="err" role="alert">Enter the bank as a number, such as 1.5.</p>}
    </details>
  );
}

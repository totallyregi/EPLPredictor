'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import type { Advice, FplPlayer, Overview, Pos } from '../../lib/fpl';
import { fixtureText, money } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';
import type { Made, TeamState } from './useTeam';

interface Move { out: number; in: number; sold: number; paid: number }
const NOUN: Record<Pos, [string, string]> = { GKP: ['goalkeeper', 'goalkeepers'], DEF: ['defender', 'defenders'], MID: ['midfielder', 'midfielders'], FWD: ['forward', 'forwards'] };
const POSITIONS: Pos[] = ['GKP', 'DEF', 'MID', 'FWD'];
const round = (v: number) => Math.round(v * 10) / 10;
const price = (text: string) => { const v = Number(text.replace(',', '.').replace('£', '')); return v >= 3 && v <= 20 ? round(v) : null; };

/** Type a price or nudge it by £0.1m. */
function PriceInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const nudge = (by: number) => onChange(((price(value) ?? 5) + by).toFixed(1));
  return (
    <span className="ed-step">
      <button type="button" onClick={() => nudge(-0.1)} aria-label={`${label}: £0.1m less`}>−</button>
      <input inputMode="decimal" value={value} aria-label={`${label}, in £m`} aria-invalid={price(value) === null} onFocus={(e) => e.target.select()} onChange={(e) => onChange(e.target.value)} />
      <button type="button" onClick={() => nudge(0.1)} aria-label={`${label}: £0.1m more`}>+</button>
    </span>
  );
}

export default function TransferEditor({ team, advice, overview, first = null, onClose }: { team: TeamState; advice: Advice; overview: Overview; first?: number | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const side = useRef<HTMLDivElement>(null);
  const all = useMemo(() => ({ ...Object.fromEntries(overview.players.map((p) => [p.id, p])), ...advice.players }) as Record<string, FplPlayer>, [overview, advice]);
  const { base } = advice;
  const baseSell = useMemo(() => Object.fromEntries(base.squad.map((s) => [s.id, s.sell])) as Record<number, number>, [base]);
  const total = (list: Move[]) => list.reduce((sum, m) => sum + m.sold - m.paid, base.bank);

  // Start from what was saved, folding "A for B, then B for C" into "A for C".
  const [start] = useState(() => {
    const moves: Move[] = [];
    (team.saved?.made ?? []).forEach((m: Made) => {
      const paid = m.paid ?? all[m.in]?.price ?? 0;
      const chain = moves.find((x) => x.in === m.out);
      if (chain) { chain.in = m.in; chain.paid = paid; }
      else moves.push({ out: m.out, in: m.in, sold: m.sold ?? baseSell[m.out] ?? 0, paid });
    });
    return moves.filter((m) => m.out !== m.in);
  });
  const [moves, setMoves] = useState<Move[]>(start);
  // Corrections are kept as differences, so they survive adding or undoing transfers.
  const [bankFix, setBankFix] = useState(() => (team.saved?.bank ? round(Number(team.saved.bank) - total(start)) : 0));
  const [freeFix, setFreeFix] = useState(() => (team.saved?.free ? Number(team.saved.free) - Math.max(0, base.free_transfers - start.length) : 0));
  const [out, setOut] = useState<number | null>(first);
  const [pick, setPick] = useState<number | null>(null);
  const [sold, setSold] = useState('');
  const [paid, setPaid] = useState('');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<'xp' | 'price' | 'owned'>('xp');

  useEffect(() => { const d = ref.current; if (d && !d.open) d.showModal(); }, []);
  useEffect(() => { side.current?.scrollTo(0, 0); }, [out, pick]);

  const squad = base.squad.map((s) => moves.find((m) => m.out === s.id)?.in ?? s.id);
  const replacing = out === null ? undefined : moves.find((m) => m.in === out);
  const bank = round(total(moves) + bankFix);
  const free = Math.min(5, Math.max(0, base.free_transfers - moves.length) + freeFix);
  const leaving = out === null ? null : all[out];
  const joining = pick === null ? null : all[pick];
  // Money available for the replacement: the bank plus this sale (or the swap being changed).
  const spend = out === null ? 0 : round(bank + (replacing ? replacing.paid : baseSell[out]));
  const clubs = squad.filter((id) => id !== out).reduce<Record<string, number>>((n, id) => { const t = all[id].team; n[t] = (n[t] ?? 0) + 1; return n; }, {});
  const list = leaving ? overview.players
    .filter((p) => p.pos === leaving.pos && !squad.includes(p.id) && `${p.name} ${p.full_name} ${p.team}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => (sort === 'xp' ? b.xp_total - a.xp_total : sort === 'price' ? b.price - a.price : b.owned - a.owned)).slice(0, 60) : [];

  const reset = () => { setOut(null); setPick(null); setQuery(''); };
  const choose = (p: FplPlayer) => {
    setPick(p.id);
    setSold((replacing ? replacing.sold : baseSell[out as number]).toFixed(1));
    setPaid(p.price.toFixed(1));
  };
  const s = price(sold), b = price(paid);
  const after = s === null || b === null || out === null ? null : round(bank + (replacing ? replacing.paid - replacing.sold : 0) + s - b);
  const confirm = () => {
    if (out === null || pick === null || s === null || b === null) return;
    const from = replacing ? replacing.out : out;
    const rest = moves.filter((m) => m !== replacing);
    setMoves(from === pick ? rest : [...rest, { out: from, in: pick, sold: s, paid: b }]);
    reset();
  };
  const save = () => {
    team.change({ made: moves, bank: bankFix ? bank.toFixed(1) : '', free: freeFix ? String(free) : '' });
    ref.current?.close();
  };
  const fresh = new Set(moves.map((m) => m.in));

  return (
    <dialog ref={ref} className="editor" onClose={onClose} aria-labelledby="ed-title">
      <div className="ed">
        <div className="ed-head"><h3 id="ed-title">Your transfers for GW{advice.gameweeks[0].gw}</h3><button type="button" className="ghost" onClick={() => ref.current?.close()}>Cancel</button></div>

        <div className={`ed-body ${out === null ? 'ed-browse' : 'ed-choose'}`}>
          <div className="ed-squad">
            <p className="muted small">Tap the player you transferred out.</p>
            <div className="pitch">
              {POSITIONS.map((pos) => (
                <div key={pos} className="line">{squad.filter((id) => all[id].pos === pos).map((id) => (
                  <button key={id} type="button" className={`pl ${out === id ? 'out' : ''} ${fresh.has(id) ? 'new' : ''}`} aria-pressed={out === id} onClick={() => { if (out === id) reset(); else { setOut(id); setPick(null); setQuery(''); } }}>
                    <span className="pl-shirt"><Shirt p={all[id]} size={40} /><Flag p={all[id]} /></span><b>{all[id].name}</b>
                    <small className={fresh.has(id) ? 'swap' : 'muted'}>{fresh.has(id) ? 'New' : money(baseSell[id])}</small>
                  </button>
                ))}</div>
              ))}
            </div>
          </div>

          <div ref={side} className={`ed-side ${out === null && !moves.length ? 'ed-empty' : ''}`}>
            {!leaving && (
              <>
                <h3>{moves.length ? 'Transfers entered' : 'No transfers entered yet'}</h3>
                {moves.length ? <ul className="ed-moves">{moves.map((m) => <li key={m.out}><span>{all[m.out].name} → <b>{all[m.in].name}</b><small>Sold for {money(m.sold)}, bought for {money(m.paid)}</small></span><button type="button" className="ghost" onClick={() => setMoves(moves.filter((x) => x !== m))} aria-label={`Undo ${all[m.out].name} to ${all[m.in].name}`}>Undo</button></li>)}</ul>
                  : <p className="muted">Choose a player from your squad to see who can replace them.</p>}
              </>
            )}
            {leaving && !joining && (
              <>
                <h3>Who replaced {leaving.name}?</h3>
                <p className="muted small">Showing {NOUN[leaving.pos][1]} only. You have about {money(spend)} to spend.</p>
                <div className="ed-tools"><input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Search ${NOUN[leaving.pos][1]} or clubs`} aria-label={`Search ${NOUN[leaving.pos][1]}`} />
                  <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort players"><option value="xp">Projected points</option><option value="price">Price</option><option value="owned">Most owned</option></select></div>
                <ul className="ed-list">{list.map((p) => {
                  const full = (clubs[p.team] ?? 0) >= 3;
                  const over = round(p.price - spend);
                  return <li key={p.id}><button type="button" disabled={full} onClick={() => choose(p)}><Shirt p={p} size={32} /><span><b>{p.name} <Flag p={p} /></b><small className={full || over > 0 ? 'over' : ''}>{full ? `You already have three from ${p.team}` : over > 0 ? `${p.team} · ${money(over)} over at today’s price` : `${p.team} · next: ${fixtureText(p.fixtures[0])}`}</small></span><span className="r"><b>{p.xp_total.toFixed(1)}</b><small>5-week pts</small></span><span className="r">{money(p.price)}</span></button></li>;
                })}</ul>
                {!list.length && <p className="muted">No {NOUN[leaving.pos][1]} match that search.</p>}
                <button type="button" className="ghost" onClick={reset}>Back to squad</button>
              </>
            )}
            {leaving && joining && (
              <form onSubmit={(e) => { e.preventDefault(); if (after !== null) confirm(); }}>
                <h3>Check the prices</h3>
                <p className="muted small">These are today&apos;s prices. Change them if the price was different when you made the transfer.</p>
                <div className="ed-price">
                  <div><Shirt p={replacing ? all[replacing.out] : leaving} size={38} /><span><b>{(replacing ? all[replacing.out] : leaving).name}</b><small>Sold for</small></span><PriceInput label="Sold for" value={sold} onChange={setSold} /></div>
                  <div><Shirt p={joining} size={38} /><span><b>{joining.name}</b><small>Bought for</small></span><PriceInput label="Bought for" value={paid} onChange={setPaid} /></div>
                </div>
                {after === null ? <p className="err" role="alert">Enter prices between £3.0m and £20.0m.</p> : <p className="mt">Leaves <b className={after < 0 ? 'err' : ''}>{after < 0 ? `−${money(-after)}` : money(after)}</b> in the bank.</p>}
                <div className="row"><button type="submit" className="cta" disabled={after === null}>Confirm transfer</button><button type="button" className="ghost" onClick={() => setPick(null)}>Choose someone else</button></div>
              </form>
            )}
          </div>
        </div>

        <div className="ed-foot">
          {bank < 0 && out === null && <p className="err" role="alert">That&apos;s {money(-bank)} more than you have. Check the prices, or raise the bank to match FPL.</p>}
          <span className="ed-stat">Bank <span className="ed-step"><button type="button" aria-label="Bank: £0.1m less" onClick={() => setBankFix(round(bankFix - 0.1))}>−</button></span><b className={bank < 0 ? 'over' : ''}>{bank < 0 ? `−${money(-bank)}` : money(bank)}</b><span className="ed-step"><button type="button" aria-label="Bank: £0.1m more" onClick={() => setBankFix(round(bankFix + 0.1))}>+</button></span></span>
          <span className="ed-stat">Free transfers left <span className="ed-step"><button type="button" aria-label="One fewer free transfer" disabled={free <= 0} onClick={() => setFreeFix(freeFix - 1)}>−</button></span><b>{free}</b><span className="ed-step"><button type="button" aria-label="One more free transfer" disabled={free >= 5} onClick={() => setFreeFix(freeFix + 1)}>+</button></span></span>
          <div><button type="button" className="cta" disabled={out !== null || bank < 0} onClick={save}>Save and update plan</button></div>
        </div>
      </div>
    </dialog>
  );
}

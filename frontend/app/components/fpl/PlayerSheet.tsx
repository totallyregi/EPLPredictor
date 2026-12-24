'use client';

import { useEffect, useRef, useState } from 'react';
import type { FplGw, PlayerHistory } from '../../lib/fpl';
import { fixtureText, fplFetch, money, signed } from '../../lib/fpl';
import Shirt from './Shirt';

const PARTS: [string, string][] = [['appearance', 'Playing time'], ['goals', 'Goals'], ['assists', 'Assists'], ['clean_sheet', 'Clean sheet'], ['saves', 'Saves'], ['defcon', 'Defensive actions'], ['bonus', 'Bonus'], ['conceded', 'Goals conceded'], ['cards', 'Cards']];

export default function PlayerSheet({ id, gameweeks, onClose }: { id: number; gameweeks: FplGw[]; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<PlayerHistory | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  useEffect(() => {
    let live = true;
    setData(null);
    setError('');
    fplFetch<PlayerHistory>(`player/${id}`).then((x) => live && setData(x)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [id]);
  const p = data?.player;
  return (
    <dialog ref={ref} className="sheet" onClose={onClose} onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }} aria-label="Player details">
      <div className="sheet-in">
        <button type="button" className="ghost sheet-x" onClick={() => ref.current?.close()}>Close</button>
        {error && <p role="alert">{error}</p>}
        {!p && !error && <p className="tr-loading"><span className="spinner" /> Loading player…</p>}
        {p && data && (
          <>
            <div className="sheet-head"><Shirt p={p} size={56} /><div><h3>{p.full_name}</h3><p className="muted">{p.team} · {p.pos} · {money(p.price)} · {p.owned}% owned · {p.points} points</p></div></div>
            {p.news && <p className="notice">{p.news}</p>}
            <h4>GW{gameweeks[0].gw} projection: {p.xp[0].toFixed(1)} points <small>{fixtureText(p.fixtures[0])} · {Math.round(p.start * 100)}% to start</small></h4>
            <ul className="parts">{PARTS.filter(([k]) => Math.abs(p.parts[k]) >= 0.05).map(([k, l]) => <li key={k}><span>{l}</span><b>{signed(p.parts[k])}</b></li>)}</ul>
            <p className="muted small">Per 90 minutes: {(p.xg90 ?? 0).toFixed(2)} xG, {(p.xa90 ?? 0).toFixed(2)} xA{p.penalties ? ' · takes penalties' : ''}{p.ban_risk ? ' · one booking from a ban' : ''}</p>
            <h4>Past seasons</h4>
            {data.seasons.length ? (
              <div className="fpl-scroll"><table className="fpl-table slim"><thead><tr><th>Season</th><th className="n">Points</th><th className="n">Mins</th><th className="n">Goals</th><th className="n">Assists</th><th className="n">Clean sheets</th><th className="n">Start price</th></tr></thead>
                <tbody>{data.seasons.map((s) => <tr key={s.season}><td>{s.season}</td><td className="n total">{s.points}</td><td className="n">{s.minutes}</td><td className="n">{s.goals}</td><td className="n">{s.assists}</td><td className="n">{s.clean_sheets}</td><td className="n">{money(s.price)}</td></tr>)}</tbody></table></div>
            ) : <p className="muted">First season in FPL.</p>}
            <h4>This season</h4>
            <div className="fpl-scroll"><table className="fpl-table slim"><thead><tr><th>Match</th><th className="n">Points</th><th className="n">Mins</th><th className="n">Goals</th><th className="n">Assists</th><th className="n">Bonus</th><th className="n">xG + xA</th></tr></thead>
              <tbody>{data.matches.slice().reverse().map((m, i) => <tr key={i}><td>GW{m.gw} {m.opp} ({m.home ? 'H' : 'A'})</td><td className="n total">{m.points}</td><td className="n">{m.minutes}</td><td className="n">{m.goals}</td><td className="n">{m.assists}</td><td className="n">{m.bonus}</td><td className="n">{m.xgi.toFixed(2)}</td></tr>)}</tbody></table></div>
          </>
        )}
      </div>
    </dialog>
  );
}

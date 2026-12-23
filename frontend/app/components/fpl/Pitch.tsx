'use client';

import type { FplPlayer, Lineup } from '../../lib/fpl';
import { fixtureText, money } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

export default function Pitch({ line, players, sells, fresh, onPlayer }: { line: Lineup; players: Record<string, FplPlayer>; sells?: Record<number, number>; fresh?: Set<number>; onPlayer: (id: number) => void }) {
  const card = (id: number) => {
    const p = players[id];
    const role = id === line.captain ? 'C' : id === line.vice ? 'V' : null;
    return (
      <button key={id} type="button" className={`pl ${fresh?.has(id) ? 'new' : ''}`} onClick={() => onPlayer(id)}>
        <span className="pl-shirt"><Shirt p={p} />{role && <i className="arm" title={role === 'C' ? 'Captain' : 'Vice-captain'}>{role}</i>}<Flag p={p} /></span>
        <b>{p.name}</b><span className="pl-x">{(p.xp[0] * (role === 'C' ? 2 : 1)).toFixed(1)}</span><small>{fixtureText(p.fixtures[0])}</small>
        <small className="muted">{fresh?.has(id) ? 'New' : sells ? `Sells ${money(sells[id] ?? p.price)}` : money(p.price)}</small>
      </button>
    );
  };
  return (
    <div className="pitch">
      {(['GKP', 'DEF', 'MID', 'FWD'] as const).map((pos) => <div key={pos} className="line">{line.starters.filter((id) => players[id].pos === pos).map(card)}</div>)}
      <div className="bench"><span>Bench, in order</span><div className="line">{line.bench.map(card)}</div></div>
    </div>
  );
}

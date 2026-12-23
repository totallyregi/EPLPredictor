'use client';

import type { FplPlayer, Line } from '../../lib/fpl';
import { fixtureText, money } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

interface Props { line: Line; players: Record<string, FplPlayer>; sells?: Record<number, number>; fresh?: Set<number>; selected?: number | null; targets?: Set<number> | null; onPlayer: (id: number) => void }

/** A team on the pitch. With `targets` set, only those players can be tapped (choosing who to swap with). */
export default function Pitch({ line, players, sells, fresh, selected = null, targets = null, onPlayer }: Props) {
  const card = (id: number, slot?: string) => {
    const p = players[id];
    const role = id === line.captain ? 'C' : id === line.vice ? 'V' : null;
    const off = targets !== null && id !== selected && !targets.has(id);
    return (
      <button key={id} type="button" disabled={off} aria-pressed={selected === null ? undefined : selected === id} className={`pl ${fresh?.has(id) ? 'new' : ''} ${selected === id ? 'sel' : ''} ${targets?.has(id) ? 'target' : ''}`} onClick={() => onPlayer(id)}>
        {slot && <small className="muted">{slot}</small>}
        <span className="pl-shirt"><Shirt p={p} />{role && <i className="arm" title={role === 'C' ? 'Captain' : 'Vice-captain'}>{role}</i>}<Flag p={p} /></span>
        <b>{p.name}</b><span className="pl-x">{(p.xp[0] * (role === 'C' ? 2 : 1)).toFixed(1)}</span><small>{fixtureText(p.fixtures[0])}</small>
        <small className="muted">{fresh?.has(id) ? 'New' : money(sells?.[id] ?? p.price)}</small>
      </button>
    );
  };
  return (
    <div className="pitch">
      {(['GKP', 'DEF', 'MID', 'FWD'] as const).map((pos) => <div key={pos} className="line">{line.starters.filter((id) => players[id].pos === pos).map((id) => card(id))}</div>)}
      <div className="bench"><span>Bench</span><div className="line">{line.bench.map((id, i) => card(id, i === 0 ? 'Keeper' : ['1st sub', '2nd sub', '3rd sub'][i - 1]))}</div></div>
    </div>
  );
}

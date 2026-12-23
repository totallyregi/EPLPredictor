'use client';

import { useEffect, useState } from 'react';
import type { Advice, ChipName } from '../../lib/fpl';
import type { TeamState } from './useTeam';

export const CHIP_NAMES: Record<ChipName, string> = { wildcard: 'Wildcard', freehit: 'Free Hit', bboost: 'Bench Boost', '3xc': 'Triple Captain' };
const ORDER: ChipName[] = ['wildcard', 'freehit', 'bboost', '3xc'];
const STATUS = { play: 'Play now', plan: '', hold: 'Hold', lost: 'No week left', later: '' };

export default function Chips({ team, advice }: { team: TeamState; advice: Advice }) {
  const now = advice.chips.filter((c) => c.set === 'current');
  const next = advice.chips.filter((c) => c.set === 'next');
  const have = ORDER.filter((n) => now.some((c) => c.name === n));
  const [picked, setPicked] = useState<ChipName[]>(have);
  const [editing, setEditing] = useState(false);
  const key = have.join();
  useEffect(() => { setPicked(key ? (key.split(',') as ChipName[]) : []); }, [key]);
  const manual = Boolean(team.saved?.chips);
  const found = advice.chips_detected.map((n) => CHIP_NAMES[n]).join(', ') || 'none';
  const until = advice.chips_until;
  const save = (chips: ChipName[] | null) => { setEditing(false); team.change({ chips }); };

  return (
    <section className="glass card-pad">
      <div className="sub-head chips-head">
        <div>
          <h3>{until ? `Chips to use by GW${until}` : 'Your chips'}</h3>
          <p className="muted small">{until ? `Unused chips are lost after GW${until}. You can play one each gameweek.` : 'You can play one chip each gameweek.'}</p>
        </div>
        {!editing && <button type="button" className="ghost" disabled={team.busy} onClick={() => setEditing(true)}>Change chips left</button>}
      </div>
      {editing && (
        <form className="chip-edit" onSubmit={(e) => { e.preventDefault(); save(picked); }}>
          <p>Tick the chips you still have. From your team ID: <b>{found}</b>. FPL hides a chip you&apos;ve activated this week, so untick it here.</p>
          <div>{ORDER.map((n) => <label key={n} className="check"><input type="checkbox" checked={picked.includes(n)} onChange={(e) => setPicked(e.target.checked ? [...picked, n] : picked.filter((x) => x !== n))} />{CHIP_NAMES[n]}</label>)}</div>
          <div className="row"><button type="submit" className="cta">Save and update plan</button>{manual && <button type="button" className="ghost" onClick={() => save(null)}>Use what FPL shows</button>}<button type="button" className="ghost" onClick={() => { setPicked(have); setEditing(false); }}>Cancel</button></div>
        </form>
      )}
      {now.length ? (
        <div className="chips">{now.map((c) => (
          <div key={c.name} className={`chip-card ${c.advice}`}><h4>{c.label}<span>{c.advice === 'plan' ? `Use in GW${c.play_gw}` : STATUS[c.advice]}</span></h4><p>{c.note}</p>
            {c.weeks.length > 1 && <p className="muted small">{c.weeks.map((w) => `GW${w.gw} +${w.gain.toFixed(0)}`).join(' · ')}</p>}</div>
        ))}</div>
      ) : <p className="muted">You have no chips left{until ? ` before GW${until + 1}` : ''}.</p>}
      {next.length > 0 && <p className="footnote">In GW{next[0].from} you get a fresh set: {next.map((c) => c.label).join(', ')}. {next.length === 4 ? 'All four' : 'They'} last until GW{next[0].until}, so the app will save them for the best weeks.</p>}
    </section>
  );
}

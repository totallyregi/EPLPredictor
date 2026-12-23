'use client';

import { motion } from 'framer-motion';
import { useCallback, useEffect, useState } from 'react';
import type { Overview } from '../../lib/fpl';
import { deadlineText, fplFetch } from '../../lib/fpl';
import Accuracy from './Accuracy';
import MyTeam from './MyTeam';
import PlayerSheet from './PlayerSheet';
import Players from './Players';
import './fpl.css';

const VIEWS = [['team', 'My team'], ['players', 'Player projections'], ['accuracy', 'Accuracy']] as const;
type View = (typeof VIEWS)[number][0];

export default function Fpl() {
  const [view, setView] = useState<View>('team');
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(() => {
    setError('');
    fplFetch<Overview>('overview').then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  return (
    <div className="fpl">
      <div className="panel-head">
        <div>
          <h2>Fantasy Premier League</h2>
          <p>{data ? `Gameweek ${data.gameweeks[0].gw} deadline: ${deadlineText(data.gameweeks[0].deadline)}, your time.` : 'Projected points for every player, and what to do with your team.'}</p>
        </div>
        <div className="seg" role="group" aria-label="FPL views">
          {VIEWS.map(([id, label]) => (
            <button key={id} type="button" aria-pressed={view === id} className={view === id ? 'on' : ''} onClick={() => setView(id)}>
              {view === id && <motion.span layoutId="fpl-seg" className="seg-pill" />}
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {error && <div className="glass card-pad" role="alert">{error} <button type="button" className="ghost" onClick={load}>Try again</button></div>}
      {!data && !error && <div className="glass card-pad tr-loading"><span className="spinner" /> Projecting every player&apos;s next five gameweeks…</div>}
      {data && view === 'team' && <MyTeam overview={data} onPlayer={setOpen} />}
      {data && view === 'players' && <Players data={data} onPlayer={setOpen} />}
      {data && view === 'accuracy' && <Accuracy />}
      {open !== null && data && <PlayerSheet id={open} gameweeks={data.gameweeks} onClose={() => setOpen(null)} />}
    </div>
  );
}

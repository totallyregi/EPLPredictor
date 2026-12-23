'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import type { Overview } from '../../lib/fpl';
import { deadlineText, fplFetch } from '../../lib/fpl';
import Accuracy from './Accuracy';
import Builder from './Builder';
import Captains from './Captains';
import TeamGate from './Connect';
import FixtureOutlook from './FixtureOutlook';
import Leagues from './Leagues';
import Market from './Market';
import MyTeam from './MyTeam';
import Planner from './Planner';
import PlayerSheet from './PlayerSheet';
import Players from './Players';
import { useTeam } from './useTeam';
import './fpl.css';

const VIEWS = [
  ['team', 'My team'], ['planner', 'Planner'], ['captains', 'Captains'], ['players', 'Players'], ['fixtures', 'Fixtures'],
  ['builder', 'Squad builder'], ['market', 'Prices and news'], ['leagues', 'Mini-leagues'], ['accuracy', 'Accuracy'],
] as const;
type View = (typeof VIEWS)[number][0];
const fromHash = (): View => VIEWS.find(([id]) => `#${id}` === window.location.hash)?.[0] ?? 'team';

export default function Fpl() {
  const [view, setView] = useState<View>('team');
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  const strip = useRef<HTMLElement>(null);
  const team = useTeam(data?.gameweeks[0].gw ?? null);

  const load = useCallback(() => {
    setError('');
    fplFetch<Overview>('overview').then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    const sync = () => setView(fromHash());
    sync();
    window.addEventListener('hashchange', sync);
    return () => window.removeEventListener('hashchange', sync);
  }, []);
  useEffect(() => {
    // Keep the chosen tab visible in the sideways-scrolling strip without moving the page.
    const s = strip.current;
    const on = s?.querySelector<HTMLElement>('[aria-current]');
    if (s && on) s.scrollTo({ left: on.offsetLeft - s.clientWidth / 2 + on.clientWidth / 2 });
  }, [view]);

  const mine = new Set(team.advice?.squad.map((s) => s.id));
  return (
    <div className="fpl">
      <div className="fpl-title">
        <h1>FPL Predictor</h1>
        <p>{data ? <>Gameweek {data.gameweeks[0].gw} deadline: <b>{deadlineText(data.gameweeks[0].deadline)}</b>, your time</> : 'Projected points for every player, and what to do with your team.'}</p>
      </div>
      <nav className="fpl-nav" aria-label="FPL tools" ref={strip}>
        {VIEWS.map(([id, label]) => <a key={id} href={`#${id}`} aria-current={view === id ? 'page' : undefined}>{label}</a>)}
      </nav>

      {error && <div className="glass card-pad" role="alert">{error} <button type="button" className="ghost" onClick={load}>Try again</button></div>}
      {!data && !error && <div className="glass card-pad tr-loading"><span className="spinner" /> Projecting every player&apos;s next five gameweeks. The first visit can take up to a minute while the server wakes up.</div>}
      {data && (
        <>
          {view === 'team' && <TeamGate team={team} overview={data}>{(a) => <MyTeam team={team} advice={a} overview={data} onPlayer={setOpen} />}</TeamGate>}
          {view === 'planner' && <TeamGate team={team} overview={data}>{(a) => <Planner advice={a} onPlayer={setOpen} />}</TeamGate>}
          {view === 'leagues' && <TeamGate team={team} overview={data}>{(a) => <Leagues team={team} advice={a} />}</TeamGate>}
          {view === 'captains' && <Captains data={data} mine={mine} onPlayer={setOpen} />}
          {view === 'players' && <Players data={data} onPlayer={setOpen} />}
          {view === 'fixtures' && <FixtureOutlook data={data} />}
          {view === 'builder' && <Builder data={data} budget={team.advice?.budget ?? 100} onPlayer={setOpen} />}
          {view === 'market' && <Market data={data} mine={mine} onPlayer={setOpen} />}
          {view === 'accuracy' && <Accuracy />}
          {open !== null && <PlayerSheet id={open} gameweeks={data.gameweeks} onClose={() => setOpen(null)} />}
        </>
      )}
      <footer className="foot"><span>Data: Fantasy Premier League and Football-Data.org. Not affiliated with the Premier League.</span></footer>
    </div>
  );
}

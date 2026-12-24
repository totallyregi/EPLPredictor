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

const GROUPS = [
  { label: 'My team', views: [['team', 'My team']] },
  { label: 'Planner', views: [['planner', 'Next 5 gameweeks'], ['builder', 'Squad builder']] },
  { label: 'Players', views: [['players', 'All players'], ['captains', 'Captain picks'], ['market', 'Prices and injuries']] },
  { label: 'Fixtures', views: [['fixtures', 'Fixtures']] },
  { label: 'Mini-leagues', views: [['leagues', 'Mini-leagues']] },
  { label: 'Accuracy', views: [['accuracy', 'Accuracy']] },
] as const;
type View = (typeof GROUPS)[number]['views'][number][0];
const ALL = GROUPS.flatMap((g) => g.views.map((v) => v[0])) as View[];
const STALE = 20 * 60 * 1000;
const fromHash = (): View => ALL.find((id) => `#${id}` === window.location.hash) ?? 'team';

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
  // Come back to the tab after a while and everything refreshes with the latest news, odds and results.
  const loaded = useRef(0);
  useEffect(() => { if (data) loaded.current = Date.now(); }, [data]);
  const { retry, busy } = team;
  const refresh = useCallback(() => { load(); retry(); }, [load, retry]);
  useEffect(() => {
    const back = () => { if (document.visibilityState === 'visible' && loaded.current && Date.now() - loaded.current > STALE) { loaded.current = Date.now(); refresh(); } };
    document.addEventListener('visibilitychange', back);
    return () => document.removeEventListener('visibilitychange', back);
  }, [refresh]);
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

  const group = GROUPS.find((g) => g.views.some((v) => v[0] === view)) ?? GROUPS[0];
  const mine = new Set(team.advice?.squad.map((s) => s.id));
  return (
    <div className="fpl">
      <div className="fpl-title">
        <h1>FPL Predictor</h1>
        <p>{data ? <>Gameweek {data.gameweeks[0].gw} deadline: <b>{deadlineText(data.gameweeks[0].deadline)}</b>, your time</> : 'Projected points for every player, and what to do with your team.'}</p>
        {data?.sources && <p className="fresh">Updated {new Date(data.updated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} with FPL injury news, xG to GW{data.sources.xg_through}{data.sources.odds ? ` and match odds for ${data.sources.odds} of ${data.sources.matches} games` : ''}. <button type="button" className="link" disabled={busy} onClick={refresh}>Refresh</button></p>}
      </div>
      <nav className="fpl-nav" aria-label="FPL tools" ref={strip}>
        {GROUPS.map((g) => <a key={g.label} href={`#${g.views[0][0]}`} aria-current={g === group ? 'page' : undefined}>{g.label}</a>)}
      </nav>
      {group.views.length > 1 && <nav className="fpl-sub" aria-label={group.label}>{group.views.map(([id, label]) => <a key={id} href={`#${id}`} aria-current={view === id ? 'page' : undefined}>{label}</a>)}</nav>}

      {error && <div className="glass card-pad" role="alert">{error} <button type="button" className="ghost" onClick={load}>Try again</button></div>}
      {!data && !error && <div className="glass card-pad tr-loading"><span className="spinner" /> Projecting every player&apos;s next five gameweeks. The first visit can take up to a minute while the server wakes up.</div>}
      {data && (
        <>
          {view === 'team' && <TeamGate team={team}>{(a) => <MyTeam team={team} advice={a} overview={data} onPlayer={setOpen} />}</TeamGate>}
          {view === 'planner' && <TeamGate team={team}>{(a) => <Planner advice={a} onPlayer={setOpen} />}</TeamGate>}
          {view === 'leagues' && <TeamGate team={team}>{(a) => <Leagues team={team} advice={a} />}</TeamGate>}
          {view === 'captains' && <Captains data={data} mine={mine} onPlayer={setOpen} />}
          {view === 'players' && <Players data={data} onPlayer={setOpen} />}
          {view === 'fixtures' && <FixtureOutlook data={data} />}
          {view === 'builder' && <Builder data={data} budget={team.advice?.budget ?? 100} onPlayer={setOpen} />}
          {view === 'market' && <Market data={data} mine={mine} onPlayer={setOpen} />}
          {view === 'accuracy' && <Accuracy />}
          {open !== null && <PlayerSheet id={open} gameweeks={data.gameweeks} onClose={() => setOpen(null)} />}
        </>
      )}
      <footer className="foot"><span>Data: Fantasy Premier League, Football-Data.org and Football-Data.co.uk. Not affiliated with the Premier League.</span></footer>
    </div>
  );
}

import type { FplPlayer, Line, Pos } from './fpl';

type Players = Record<string, FplPlayer>;
const LIMITS: Record<Pos, [number, number]> = { GKP: [1, 1], DEF: [3, 5], MID: [2, 5], FWD: [1, 3] };
const ORDER: Pos[] = ['GKP', 'DEF', 'MID', 'FWD'];

/** Would swapping these two leave a legal team? */
export function canSwap(line: Line, a: number, b: number, players: Players): boolean {
  if (a === b) return false;
  const [x, y] = [players[a].pos, players[b].pos];
  if ((x === 'GKP') !== (y === 'GKP')) return false;
  const aStarts = line.starters.includes(a), bStarts = line.starters.includes(b);
  if (aStarts && bStarts) return false;               // both already playing: nothing to change
  if (aStarts === bStarts) return true;               // both on the bench: changes the order
  const [off, on] = aStarts ? [a, b] : [b, a];
  const xi = line.starters.map((id) => (id === off ? on : id));
  return ORDER.every((p) => { const n = xi.filter((id) => players[id].pos === p).length; return n >= LIMITS[p][0] && n <= LIMITS[p][1]; });
}

export function swap(line: Line, a: number, b: number): Line {
  const flip = (id: number) => (id === a ? b : id === b ? a : id);
  const next = { ...line, starters: line.starters.map(flip), bench: line.bench.map(flip) };
  // An armband can't sit on the bench: it passes to whoever came on, unless they hold the other one.
  const spare = (not: number) => next.starters.find((id) => id !== not) as number;
  if (!next.starters.includes(next.captain)) next.captain = flip(line.captain) === line.vice ? line.vice : flip(line.captain);
  if (!next.starters.includes(next.vice) || next.vice === next.captain) { const v = flip(line.vice); next.vice = v !== next.captain && next.starters.includes(v) ? v : spare(next.captain); }
  return next;
}

export const setCaptain = (line: Line, id: number): Line => ({ ...line, captain: id, vice: line.vice === id ? line.captain : line.vice });
export const setVice = (line: Line, id: number): Line => ({ ...line, vice: id, captain: line.captain === id ? line.vice : line.captain });

/** Fit a saved line-up to the current squad, putting each new signing where the departed player was. */
export function fit(line: Line | null, squad: number[], players: Players, fallback: Line): Line {
  if (!line) return fallback;
  const arrived = squad.filter((id) => !line.starters.includes(id) && !line.bench.includes(id));
  const map = new Map<number, number>();
  for (const id of [...line.starters, ...line.bench]) {
    if (squad.includes(id)) continue;
    const k = arrived.findIndex((x) => players[x]?.pos === players[id]?.pos);
    if (k < 0) return fallback;
    map.set(id, arrived.splice(k, 1)[0]);
  }
  const to = (id: number) => map.get(id) ?? id;
  const out = { starters: line.starters.map(to), bench: line.bench.map(to), captain: to(line.captain), vice: to(line.vice) };
  return new Set([...out.starters, ...out.bench]).size === 15 && out.starters.length === 11 && out.starters.includes(out.captain) && out.starters.includes(out.vice) ? out : fallback;
}

export const linePoints = (line: Line, players: Players) => line.starters.reduce((n, id) => n + players[id].xp[0], 0) + players[line.captain].xp[0];

/** Who should come in and who should drop out to match the better team. */
export function lineDiff(mine: Line, best: Line) {
  return {
    start: best.starters.filter((id) => !mine.starters.includes(id)),
    sit: mine.starters.filter((id) => !best.starters.includes(id)),
    order: best.bench.slice(1).join() !== mine.bench.slice(1).join(),
  };
}

export type Pos = 'GKP' | 'DEF' | 'MID' | 'FWD';
export interface FplFixture { opp: string; home: boolean; goals_for: number; clean_sheet: number }
export interface FplPlayer {
  id: number; code: number; name: string; full_name: string; team: string; team_code: number; pos: Pos;
  price: number; owned: number; form: number; points: number; status: string; chance: number | null; news: string;
  xp: number[]; xp_total: number; minutes: number; start: number; parts: Record<string, number>;
  fixtures: FplFixture[][]; price_trend: number; price_progress: number; price_week: number; price_season: number; net_transfers: number; penalties: boolean; xg90: number; xa90: number; ban_risk: boolean; buyable: boolean;
}
export interface FplGw { gw: number; deadline: string }
export interface ClubForm { results: string; xg_for: number | null; xg_against: number | null; home_for: number | null; home_against: number | null; away_for: number | null; away_against: number | null }
export interface Club { form: ClubForm | null; team: string; name: string; first_gw: number; games: FplFixture[][] }
export interface PlanWeek { gw: number; moves: Move[]; free: number; hit: number; bank: number; points: number; gain: number; captain: number; chip: string | null; chip_squad: number[] | null }
export interface BuiltSquad { gameweeks: FplGw[]; lineup: Lineup; cost: number; points: number; players: Record<string, FplPlayer> }
export interface Overview { gameweeks: FplGw[]; clubs: Club[]; players: FplPlayer[]; updated_at: string; sources: { odds: number; matches: number; xg_through: number } }
export interface Move { out: number; in: number; gain: number; reasons: string[]; cautions: string[] }
export interface Option { transfers: number; moves: Move[]; hit: number; gain: number; gain_next: number; net: number; confidence: number; bank: number; free_next: number; recommended?: boolean }
export interface Line { starters: number[]; bench: number[]; captain: number; vice: number }
export interface Lineup { starters: number[]; bench: number[]; captain: number; vice: number; points: number; captain_options: number[] }
export type ChipName = 'wildcard' | 'freehit' | 'bboost' | '3xc';
export interface Chip { name: ChipName; label: string; from: number; until: number; set: 'current' | 'next'; weeks: { gw: number; gain: number }[]; advice: 'play' | 'plan' | 'hold' | 'lost' | 'later'; play_gw: number | null; gain: number | null; note: string }
export interface Week { gw: number; points: number; average: number; rank: number; bench: number; transfers: number; hit: number }
export interface League { id: number; name: string; rank: number; stance: 'chase' | 'protect'; ownership: Record<string, number>; rivals: { entry: number; manager: string; team: string; rank: number; total: number; gap: number; shared: number; captain: string | null; threats: string[] }[] }
export interface Advice {
  gameweeks: FplGw[];
  team: {
    name: string; manager: string; points: number; rank: number; last_gw: number; value: number; weeks: Week[];
    chips_used: { gw: number; name: string }[]; last_picks: { id: number; points: number; played: boolean; captain: boolean; vice: boolean }[];
    seasons: { season: string; points: number; rank: number }[]; leagues: { id: number; name: string; rank: number; size: number | null }[];
  };
  base: { squad: { id: number; sell: number }[]; bank: number; free_transfers: number; lineup: Line | null };
  squad: { id: number; sell: number }[]; bank: number; free_transfers: number; pending: { out: number; in: number }[]; pending_hit: number; budget: number;
  plan: { weeks: PlanWeek[]; net: number } | null; options: Option[]; alternatives: Option[]; recommended: number; lineup_now: Lineup; lineup: Lineup; chips: Chip[];
  chips_until: number | null; chips_detected: ChipName[]; alerts: { id: number; kind: 'news' | 'price'; text: string }[]; league: League | null;
  players: Record<string, FplPlayer>; rules: { hit_margin: number; free_value: number; move_cost: number };
}
export interface PlayerHistory {
  player: FplPlayer;
  matches: { gw: number; opp: string; home: boolean; points: number; minutes: number; goals: number; assists: number; clean_sheet: number; bonus: number; xgi: number; price: number }[];
  seasons: { season: string; points: number; minutes: number; goals: number; assists: number; clean_sheets: number; bonus: number; price: number }[];
}
interface Score { rmse: number; mae: number; rank_corr: number; xi_points: number; captain_points: number; bias: number }
export interface Accuracy {
  summary: Record<'model' | 'last5' | 'season_avg', Score>; player_weeks: number;
  weeks: { gw: number; model: number; last5: number; season_avg: number }[]; calibration: { band: string; predicted: number; actual: number; n: number }[];
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Fetch with retries for the sleepy free-tier server. A bad request fails straight away. */
export async function fplFetch<T>(path: string, body?: unknown, tries = 4): Promise<T> {
  for (let n = 1; ; n++) {
    let message = 'Could not reach the site. Check your connection.';
    let retry = true;
    try {
      const res = await fetch(`/api/fpl/${path}`, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
      const json = await res.json();
      if (res.ok) return json as T;
      message = json.error ?? message;
      retry = Boolean(json.retry);
    } catch { /* network problem: retry */ }
    if (!retry || n >= tries) throw new Error(message);
    await wait(3000);
  }
}

export const money = (v: number) => `£${v.toFixed(1)}m`;
export const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}`;
export const fixtureText = (f: FplFixture[]) => (f.length ? f.map((x) => `${x.opp} (${x.home ? 'H' : 'A'})`).join(', ') : 'No game');
export const deadlineText = (iso: string) => new Date(iso).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

import type { Metadata } from 'next';
import Background from '../components/Background';
import Brand from '../components/Brand';
import Fpl from '../components/fpl/Fpl';

export const metadata: Metadata = {
  title: 'FPL Predictor: projected points, transfers and captain picks',
  description: 'Projected Fantasy Premier League points for every player, with a transfer plan, captain picks and chip advice for your team.',
};

export default function FplPage() {
  return (
    <>
      <Background />
      <header className="topbar fpl-topbar"><Brand active="fpl" /></header>
      <main className="shell"><Fpl /></main>
    </>
  );
}

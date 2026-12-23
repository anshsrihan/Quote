import React from 'react';
import type { MarketData } from '../types';
import { computeSpreadTicks, formatBigInt, formatInt, formatTicks } from '../utils/format';

interface MarketStripProps {
  market: MarketData | null;
  configHash: string | null;
  seed: number | string | null;
}

export const MarketStrip: React.FC<MarketStripProps> = ({ market, configHash, seed }) => {
  const spread = market ? computeSpreadTicks(market.bid_ticks, market.ask_ticks, market.spread_ticks) : null;

  return (
    <section className="terminal-panel px-4 py-2.5 flex flex-wrap items-center justify-between gap-4">
      <div className="flex flex-wrap items-center gap-6">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-terminal-dim">Mid Price (ticks)</div>
          <div className="text-lg font-mono font-semibold text-white tabular-nums leading-tight mt-0.5">
            {market ? formatTicks(market.mid_ticks) : '—'}
          </div>
        </div>

        <div className="h-7 w-px bg-terminal-border-subtle hidden sm:block" />

        <div className="flex items-center gap-5">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-emerald-500/80">Exch Bid</div>
            <div className="flex items-baseline gap-2 mt-0.5 font-mono tabular-nums">
              <span className="text-base font-semibold text-emerald-400">
                {market ? formatTicks(market.bid_ticks) : '—'}
              </span>
              <span className="text-[11px] text-terminal-muted">
                × {market ? formatInt(market.bid_depth) : '—'}
              </span>
            </div>
          </div>

          <div>
            <div className="text-[10px] uppercase tracking-wider text-rose-500/80">Exch Ask</div>
            <div className="flex items-baseline gap-2 mt-0.5 font-mono tabular-nums">
              <span className="text-base font-semibold text-rose-400">
                {market ? formatTicks(market.ask_ticks) : '—'}
              </span>
              <span className="text-[11px] text-terminal-muted">
                × {market ? formatInt(market.ask_depth) : '—'}
              </span>
            </div>
          </div>
        </div>

        <div className="h-7 w-px bg-terminal-border-subtle hidden sm:block" />

        <div>
          <div className="text-[10px] uppercase tracking-wider text-terminal-dim">Spread (ticks)</div>
          <div className="text-base font-mono font-medium text-sky-300 tabular-nums mt-0.5">
            {spread !== null ? formatBigInt(spread) : '—'}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-4 text-[11px] font-mono text-terminal-muted">
        <div>
          <span className="text-terminal-dim uppercase text-[10px] mr-1.5">Seed</span>
          <span className="text-terminal-text tabular-nums">{seed ?? '—'}</span>
        </div>
        <div>
          <span className="text-terminal-dim uppercase text-[10px] mr-1.5">Config</span>
          <span className="text-terminal-text" title={configHash ?? undefined}>
            {configHash ? configHash.slice(0, 10) : '—'}
          </span>
        </div>
      </div>
    </section>
  );
};

import React from 'react';
import { Gauge, Layers, TrendingUp, Wallet, BarChart3 } from 'lucide-react';
import type { LeaderboardEntry, Participant } from '../types';
import { computeRiskUtilisation, formatInt, pnlColorClass } from '../utils/format';

interface AgentTelemetryCardsProps {
  participant: Participant | null;
  leaderboardRow: LeaderboardEntry | null;
}

export const AgentTelemetryCards: React.FC<AgentTelemetryCardsProps> = ({
  participant,
  leaderboardRow,
}) => {
  const agentId = participant?.agent_id ?? leaderboardRow?.agent_id ?? null;
  const strategy = participant?.strategy ?? leaderboardRow?.strategy ?? null;

  const inventory = participant?.inventory ?? leaderboardRow?.inventory;
  const pending = participant?.pending_qty ?? participant?.pending_inventory ?? leaderboardRow?.pending_qty ?? 0;
  const limit = participant?.inventory_limit ?? participant?.max_inventory ?? participant?.risk_limit ?? leaderboardRow?.inventory_limit;

  const cash = participant?.cash_subunits ?? participant?.cash ?? leaderboardRow?.cash_subunits ?? leaderboardRow?.cash;
  const mtmEquity =
    participant?.mtm_equity_subunits ??
    leaderboardRow?.mtm_equity_subunits ??
    participant?.mtm_pnl_subunits ??
    leaderboardRow?.mtm_pnl_subunits ??
    leaderboardRow?.net_terminal_pnl_subunits ??
    leaderboardRow?.net_pnl_subunits;
  const netPnl =
    participant?.net_terminal_pnl_subunits ??
    participant?.net_pnl_subunits ??
    leaderboardRow?.net_terminal_pnl_subunits ??
    leaderboardRow?.net_pnl_subunits ??
    leaderboardRow?.pre_settlement_pnl_subunits;
  const clientVolume = participant?.client_volume ?? leaderboardRow?.client_volume;

  const riskUtil = computeRiskUtilisation(inventory, pending, limit);
  const riskPct = riskUtil !== null ? Math.min(riskUtil * 100, 100) : 0;
  const riskColor =
    riskUtil === null
      ? 'bg-slate-600'
      : riskUtil >= 0.85
        ? 'bg-rose-500'
        : riskUtil >= 0.6
          ? 'bg-amber-400'
          : 'bg-sky-400';

  return (
    <section className="grid grid-cols-2 lg:grid-cols-5 gap-2.5">
      {/* Inventory */}
      <div className="terminal-panel p-3 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-terminal-dim">
          <span>Inventory (lots)</span>
          <Layers className="w-3.5 h-3.5 text-sky-400/80" />
        </div>
        <div className="mt-1.5 font-mono text-lg font-semibold text-white tabular-nums">
          {agentId ? formatInt(inventory, true) : '—'}
        </div>
        <div className="text-[10px] font-mono text-terminal-muted mt-0.5 truncate">
          {agentId ? `${agentId}${strategy ? ` · ${strategy}` : ''}` : 'No agent selected'}
        </div>
      </div>

      {/* Cash */}
      <div className="terminal-panel p-3 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-terminal-dim">
          <span>Cash (subunits)</span>
          <Wallet className="w-3.5 h-3.5 text-emerald-400/80" />
        </div>
        <div className="mt-1.5 font-mono text-lg font-semibold text-white tabular-nums truncate">
          {agentId ? formatInt(cash, false) : '—'}
        </div>
        <div className="text-[10px] font-mono text-terminal-dim mt-0.5">Exact integer ledger</div>
      </div>

      {/* MTM Equity / Net PnL */}
      <div className="terminal-panel p-3 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-terminal-dim">
          <span>MtM / Net PnL</span>
          <TrendingUp className="w-3.5 h-3.5 text-sky-400/80" />
        </div>
        <div className={`mt-1.5 font-mono text-lg font-semibold tabular-nums truncate ${pnlColorClass(netPnl)}`}>
          {agentId ? formatInt(netPnl, true) : '—'}
        </div>
        <div className="text-[10px] font-mono text-terminal-muted mt-0.5 truncate tabular-nums">
          MtM: {agentId ? formatInt(mtmEquity, false) : '—'}
        </div>
      </div>

      {/* Client Volume */}
      <div className="terminal-panel p-3 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-terminal-dim">
          <span>Client Volume</span>
          <BarChart3 className="w-3.5 h-3.5 text-indigo-400/80" />
        </div>
        <div className="mt-1.5 font-mono text-lg font-semibold text-white tabular-nums">
          {agentId ? formatInt(clientVolume, false) : '—'}
        </div>
        <div className="text-[10px] font-mono text-terminal-muted mt-0.5 tabular-nums">
          RFQ Wins: {agentId ? formatInt(participant?.rfq_wins ?? leaderboardRow?.rfq_wins, false) : '—'}
        </div>
      </div>

      {/* Risk Utilisation */}
      <div className="terminal-panel p-3 flex flex-col justify-between col-span-2 lg:col-span-1">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-terminal-dim">
          <span>Risk Util (|I|+pend)/L</span>
          <Gauge className="w-3.5 h-3.5 text-amber-400/80" />
        </div>
        <div className="mt-1.5 flex items-baseline justify-between font-mono tabular-nums">
          <span className="text-lg font-semibold text-white">
            {riskUtil !== null ? `${(riskUtil * 100).toFixed(1)}%` : '—'}
          </span>
          <span className="text-[10px] text-terminal-muted">
            L={limit !== null && limit !== undefined ? formatInt(limit) : '—'}
          </span>
        </div>
        <div className="mt-2 h-2 w-full rounded-full bg-terminal-bg border border-terminal-border-subtle overflow-hidden">
          <div
            className={`h-full transition-all duration-150 ${riskColor}`}
            style={{ width: `${riskPct}%` }}
          />
        </div>
      </div>
    </section>
  );
};

import React from 'react';
import { Trophy } from 'lucide-react';
import type { LeaderboardEntry } from '../types';
import { formatInt, pnlColorClass } from '../utils/format';

interface LeaderboardTableProps {
  rows: LeaderboardEntry[];
  selectedAgentId: string;
  onSelectAgentId: (id: string) => void;
}

export const LeaderboardTable: React.FC<LeaderboardTableProps> = ({
  rows,
  selectedAgentId,
  onSelectAgentId,
}) => {
  return (
    <section className="terminal-panel flex flex-col">
      <div className="terminal-header">
        <div className="flex items-center gap-1.5">
          <Trophy className="w-3.5 h-3.5 text-amber-400" />
          <span>Competition Leaderboard</span>
        </div>
        <span className="font-mono text-[10px] text-terminal-dim">
          {rows.length} {rows.length === 1 ? 'agent' : 'agents'}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-[11px] font-mono tabular-nums whitespace-nowrap">
          <thead className="bg-terminal-bg text-terminal-dim uppercase text-[10px] border-b border-terminal-border-subtle">
            <tr>
              <th className="text-left px-3 py-2 font-medium">Rank</th>
              <th className="text-left px-3 py-2 font-medium">Agent</th>
              <th className="text-left px-3 py-2 font-medium">Strategy</th>
              <th className="text-right px-3 py-2 font-medium">Inventory</th>
              <th className="text-right px-3 py-2 font-medium">Cash</th>
              <th className="text-right px-3 py-2 font-medium">Pre-Sett PnL</th>
              <th className="text-right px-3 py-2 font-medium">Term Cost</th>
              <th className="text-right px-3 py-2 font-medium">Net Term PnL</th>
              <th className="text-right px-3 py-2 font-medium">RFQ Wins</th>
              <th className="text-right px-3 py-2 font-medium">Client Vol</th>
              <th className="text-right px-3 py-2 font-medium">Fees</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-terminal-border-subtle">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={11} className="px-3 py-6 text-center text-terminal-dim font-sans text-xs">
                  No leaderboard standings reported yet.
                </td>
              </tr>
            ) : (
              rows.map((row, idx) => {
                const rank = row.rank ?? idx + 1;
                const isSelected = row.agent_id === selectedAgentId;
                const cash = row.cash_subunits ?? row.cash;
                const preSett = row.pre_settlement_pnl_subunits ?? row.mtm_pnl_subunits;
                const termCost = row.terminal_cost_subunits ?? row.terminal_cost;
                const netTerm = row.net_terminal_pnl_subunits ?? row.net_pnl_subunits;
                const fees = row.fees_subunits ?? row.fees;

                return (
                  <tr
                    key={row.agent_id}
                    onClick={() => onSelectAgentId(row.agent_id)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-sky-500/10 hover:bg-sky-500/15'
                        : 'hover:bg-terminal-elevated/60'
                    }`}
                  >
                    <td className="px-3 py-2 text-terminal-muted">
                      {rank === 1 ? (
                        <span className="text-amber-400 font-semibold">#1</span>
                      ) : (
                        `#${rank}`
                      )}
                    </td>
                    <td className="px-3 py-2 font-semibold text-white">
                      {row.agent_id}
                    </td>
                    <td className="px-3 py-2 text-terminal-muted">
                      {row.strategy ?? '—'}
                    </td>
                    <td className="px-3 py-2 text-right text-terminal-text">
                      {formatInt(row.inventory, true)}
                    </td>
                    <td className="px-3 py-2 text-right text-terminal-text">
                      {formatInt(cash, false)}
                    </td>
                    <td className={`px-3 py-2 text-right ${pnlColorClass(preSett)}`}>
                      {formatInt(preSett, true)}
                    </td>
                    <td className={`px-3 py-2 text-right ${pnlColorClass(termCost)}`}>
                      {formatInt(termCost, true)}
                    </td>
                    <td className={`px-3 py-2 text-right font-semibold ${pnlColorClass(netTerm)}`}>
                      {formatInt(netTerm, true)}
                    </td>
                    <td className="px-3 py-2 text-right text-sky-300">
                      {formatInt(row.rfq_wins, false)}
                    </td>
                    <td className="px-3 py-2 text-right text-terminal-text">
                      {formatInt(row.client_volume, false)}
                    </td>
                    <td className="px-3 py-2 text-right text-terminal-muted">
                      {formatInt(fees, false)}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
};

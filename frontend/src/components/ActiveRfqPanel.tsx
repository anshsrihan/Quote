import React from 'react';
import { Award, Clock, FileQuestion } from 'lucide-react';
import type { RfqRecord, SubmittedQuote } from '../types';
import { formatInt, formatSimTimeUs, formatTicks } from '../utils/format';

interface ActiveRfqPanelProps {
  activeRfq: RfqRecord | null;
  recentRfqs: RfqRecord[];
}

function sideBadgeClass(side?: string): string {
  const s = (side ?? '').toUpperCase();
  if (s === 'BUY') return 'bg-emerald-950/80 text-emerald-300 border-emerald-700/60';
  if (s === 'SELL') return 'bg-rose-950/80 text-rose-300 border-rose-700/60';
  return 'bg-slate-800 text-slate-300 border-slate-600';
}

function statusBadgeClass(status: string): string {
  const s = status.toUpperCase();
  if (s === 'OPEN' || s === 'PENDING' || s === 'ACTIVE') {
    return 'bg-sky-950/80 text-sky-300 border-sky-700/60';
  }
  if (s === 'FILLED' || s === 'EXECUTED' || s === 'RESOLVED' || s === 'WON') {
    return 'bg-emerald-950/80 text-emerald-300 border-emerald-700/60';
  }
  if (s === 'EXPIRED' || s === 'REJECTED' || s === 'CANCELLED') {
    return 'bg-slate-800 text-slate-400 border-slate-600/60';
  }
  return 'bg-amber-950/80 text-amber-300 border-amber-700/60';
}

export const ActiveRfqPanel: React.FC<ActiveRfqPanelProps> = ({ activeRfq, recentRfqs }) => {
  const rfq = activeRfq ?? recentRfqs[0] ?? null;
  const quotes: SubmittedQuote[] = rfq?.quotes ?? rfq?.submitted_quotes ?? [];
  const winnerAgent = rfq?.winning_agent_id ?? rfq?.winner_agent_id ?? rfq?.winner_id ?? null;
  const winnerPrice = rfq?.winning_quote_ticks ?? rfq?.winning_price_ticks ?? null;
  const deadline = rfq?.deadline_us ?? rfq?.deadline_sim_time_us ?? null;
  const side = rfq?.client_side ?? rfq?.side;

  return (
    <section className="terminal-panel flex flex-col h-full min-h-[240px]">
      <div className="terminal-header">
        <div className="flex items-center gap-1.5">
          <FileQuestion className="w-3.5 h-3.5 text-sky-400" />
          <span>{activeRfq ? 'Active Client RFQ' : 'Latest Client RFQ'}</span>
        </div>
        {rfq && (
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${statusBadgeClass(rfq.status)}`}
          >
            {rfq.status}
          </span>
        )}
      </div>

      {!rfq ? (
        <div className="flex-1 flex flex-col items-center justify-center p-6 text-center text-terminal-dim">
          <FileQuestion className="w-7 h-7 mb-2 opacity-40" />
          <p className="text-xs">No active or resolved RFQ in stream yet.</p>
        </div>
      ) : (
        <div className="p-3 flex flex-col gap-3 flex-1 overflow-auto">
          {/* Primary RFQ specs */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div className="bg-terminal-bg rounded border border-terminal-border-subtle p-2">
              <div className="text-[10px] uppercase text-terminal-dim">RFQ ID</div>
              <div className="font-mono text-xs text-white truncate mt-0.5" title={rfq.rfq_id}>
                {rfq.rfq_id}
              </div>
            </div>

            <div className="bg-terminal-bg rounded border border-terminal-border-subtle p-2">
              <div className="text-[10px] uppercase text-terminal-dim">Client Side</div>
              <div className="mt-0.5">
                <span className={`inline-block px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold border ${sideBadgeClass(side)}`}>
                  {side ?? '—'}
                </span>
              </div>
            </div>

            <div className="bg-terminal-bg rounded border border-terminal-border-subtle p-2">
              <div className="text-[10px] uppercase text-terminal-dim">Qty (lots)</div>
              <div className="font-mono text-sm font-semibold text-white tabular-nums mt-0.5">
                {formatInt(rfq.qty)}
              </div>
            </div>

            <div className="bg-terminal-bg rounded border border-terminal-border-subtle p-2">
              <div className="text-[10px] uppercase text-terminal-dim flex items-center gap-1">
                <Clock className="w-2.5 h-2.5" /> Deadline
              </div>
              <div className="font-mono text-xs text-terminal-text tabular-nums mt-0.5">
                {deadline !== null ? formatSimTimeUs(deadline) : '—'}
              </div>
            </div>
          </div>

          {/* Winner callout */}
          {(winnerAgent || (winnerPrice !== null && winnerPrice !== undefined)) && (
            <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-emerald-950/40 border border-emerald-700/50 text-xs font-mono">
              <div className="flex items-center gap-1.5 text-emerald-300">
                <Award className="w-3.5 h-3.5" />
                <span className="text-[10px] uppercase tracking-wider text-emerald-400/80">Winner</span>
                <span className="font-semibold text-white">{winnerAgent ?? '—'}</span>
              </div>
              <div className="tabular-nums text-emerald-300 font-semibold">
                {formatTicks(winnerPrice)} <span className="text-[10px] font-normal text-emerald-400/70">ticks</span>
              </div>
            </div>
          )}

          {/* Submitted quotes */}
          <div>
            <div className="text-[10px] uppercase tracking-wider text-terminal-dim mb-1.5 flex items-center justify-between">
              <span>Submitted Quotes</span>
              <span className="font-mono">{quotes.length}</span>
            </div>

            {quotes.length === 0 ? (
              <div className="text-[11px] text-terminal-dim italic py-2 px-2 bg-terminal-bg/60 rounded border border-terminal-border-subtle">
                Awaiting quote disclosure / submissions.
              </div>
            ) : (
              <div className="overflow-x-auto rounded border border-terminal-border-subtle">
                <table className="w-full text-[11px] font-mono tabular-nums">
                  <thead className="bg-terminal-bg text-terminal-dim uppercase text-[10px]">
                    <tr>
                      <th className="text-left px-2 py-1 font-medium">Agent</th>
                      <th className="text-right px-2 py-1 font-medium">Price (ticks)</th>
                      <th className="text-right px-2 py-1 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-terminal-border-subtle">
                    {quotes.map((q, idx) => {
                      const isWinner =
                        Boolean(q.is_winner) || (winnerAgent !== null && q.agent_id === winnerAgent);
                      return (
                        <tr
                          key={`${q.agent_id}-${idx}`}
                          className={isWinner ? 'bg-emerald-950/30 text-emerald-200' : 'text-terminal-text'}
                        >
                          <td className="px-2 py-1 font-medium">
                            {q.agent_id}
                            {isWinner && (
                              <span className="ml-1.5 text-[9px] px-1 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                                WIN
                              </span>
                            )}
                          </td>
                          <td className="px-2 py-1 text-right">{formatTicks(q.price_ticks)}</td>
                          <td className="px-2 py-1 text-right text-terminal-muted">
                            {q.status ?? (q.accepted === false ? 'REJECTED' : 'SUBMITTED')}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
};

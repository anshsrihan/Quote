import React from 'react';
import { ListOrdered } from 'lucide-react';
import type { FillEvent } from '../types';
import { formatInt, formatSimTimeCompact, formatTicks } from '../utils/format';

interface ExecutionsFeedProps {
  fills: FillEvent[];
}

function venueBadgeClass(venue: string): string {
  const v = venue.toUpperCase();
  if (v === 'RFQ') return 'bg-sky-950/80 text-sky-300 border-sky-700/60';
  if (v === 'EXCHANGE') return 'bg-slate-800/80 text-slate-300 border-slate-600/60';
  if (v === 'TERMINAL_SETTLEMENT') return 'bg-violet-950/80 text-violet-300 border-violet-700/60';
  return 'bg-slate-800 text-slate-300 border-slate-600';
}

export const ExecutionsFeed: React.FC<ExecutionsFeedProps> = ({ fills }) => {
  return (
    <section className="terminal-panel flex flex-col">
      <div className="terminal-header">
        <div className="flex items-center gap-1.5">
          <ListOrdered className="w-3.5 h-3.5 text-emerald-400" />
          <span>Recent Executions & Event Feed</span>
        </div>
        <span className="font-mono text-[10px] text-terminal-dim">
          {fills.length} {fills.length === 1 ? 'fill' : 'fills'}
        </span>
      </div>

      <div className="overflow-auto max-h-[290px]">
        <table className="w-full text-[11px] font-mono tabular-nums whitespace-nowrap">
          <thead className="bg-terminal-bg text-terminal-dim uppercase text-[10px] sticky top-0 border-b border-terminal-border-subtle">
            <tr>
              <th className="text-left px-3 py-1.5 font-medium">Seq</th>
              <th className="text-left px-3 py-1.5 font-medium">Time</th>
              <th className="text-left px-3 py-1.5 font-medium">Venue</th>
              <th className="text-left px-3 py-1.5 font-medium">Agent</th>
              <th className="text-center px-3 py-1.5 font-medium">Side</th>
              <th className="text-right px-3 py-1.5 font-medium">Qty</th>
              <th className="text-right px-3 py-1.5 font-medium">Price (ticks)</th>
              <th className="text-right px-3 py-1.5 font-medium">Fee</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-terminal-border-subtle">
            {fills.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-terminal-dim font-sans text-xs">
                  No executions recorded yet.
                </td>
              </tr>
            ) : (
              fills.map((fill, idx) => {
                const seq = fill.sequence ?? fill.seq;
                const time = fill.sim_time_us ?? fill.timestamp_us;
                const fee = fill.fee_subunits ?? fill.fee;
                const side = String(fill.side).toUpperCase();

                return (
                  <tr
                    key={`${seq ?? 'f'}-${fill.agent_id}-${idx}`}
                    className="hover:bg-terminal-elevated/50 transition-colors"
                  >
                    <td className="px-3 py-1.5 text-terminal-dim">
                      {seq !== undefined ? seq : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-terminal-muted">
                      {formatSimTimeCompact(time)}
                    </td>
                    <td className="px-3 py-1.5">
                      <span
                        className={`inline-block px-1.5 py-0.5 rounded text-[10px] border ${venueBadgeClass(
                          fill.venue,
                        )}`}
                      >
                        {fill.venue}
                      </span>
                    </td>
                    <td className="px-3 py-1.5 text-white font-medium">{fill.agent_id}</td>
                    <td className="px-3 py-1.5 text-center">
                      <span
                        className={
                          side === 'BUY'
                            ? 'text-emerald-400 font-semibold'
                            : side === 'SELL'
                              ? 'text-rose-400 font-semibold'
                              : 'text-terminal-muted'
                        }
                      >
                        {side}
                      </span>
                    </td>
                    <td className="px-3 py-1.5 text-right text-terminal-text">
                      {formatInt(fill.qty, false)}
                    </td>
                    <td className="px-3 py-1.5 text-right text-sky-300">
                      {formatTicks(fill.price_ticks)}
                    </td>
                    <td className="px-3 py-1.5 text-right text-terminal-muted">
                      {formatInt(fee, false)}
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

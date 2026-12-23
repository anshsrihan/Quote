import React from 'react';
import { Activity, Clock, History, Radio, Wifi, WifiOff } from 'lucide-react';
import type { ConnectionStatus, IntLike, SessionState } from '../types';
import { formatSimTimeUs } from '../utils/format';

interface TopStatusBarProps {
  runId: string | null;
  instrumentId: string | null;
  sessionState: SessionState;
  simTimeUs: IntLike;
  lastSequence: number;
  connectionStatus: ConnectionStatus;
  replayMode: boolean;
}

const SESSION_BADGE_STYLES: Record<string, string> = {
  CREATED: 'bg-slate-800/80 text-slate-300 border-slate-600/60',
  INITIALIZED: 'bg-sky-950/80 text-sky-300 border-sky-700/60',
  RUNNING: 'bg-emerald-950/80 text-emerald-300 border-emerald-600/60',
  PAUSED: 'bg-amber-950/80 text-amber-300 border-amber-600/60',
  CLOSING: 'bg-orange-950/80 text-orange-300 border-orange-600/60',
  SETTLED: 'bg-indigo-950/80 text-indigo-300 border-indigo-600/60',
  FINALIZED: 'bg-violet-950/80 text-violet-300 border-violet-600/60',
};

const CONNECTION_META: Record<
  ConnectionStatus,
  { label: string; dot: string; text: string; Icon: React.ComponentType<{ className?: string }> }
> = {
  connected: { label: 'WS LIVE', dot: 'bg-emerald-400', text: 'text-emerald-300', Icon: Wifi },
  connecting: { label: 'CONNECTING', dot: 'bg-sky-400 animate-pulse', text: 'text-sky-300', Icon: Radio },
  reconnecting: { label: 'RECONNECTING', dot: 'bg-amber-400 animate-pulse', text: 'text-amber-300', Icon: Radio },
  disconnected: { label: 'OFFLINE', dot: 'bg-rose-500', text: 'text-rose-300', Icon: WifiOff },
};

export const TopStatusBar: React.FC<TopStatusBarProps> = ({
  runId,
  instrumentId,
  sessionState,
  simTimeUs,
  lastSequence,
  connectionStatus,
  replayMode,
}) => {
  const sessionStyle =
    SESSION_BADGE_STYLES[sessionState] ?? 'bg-slate-800 text-slate-300 border-slate-600';
  const conn = CONNECTION_META[connectionStatus];
  const ConnIcon = conn.Icon;

  return (
    <header className="bg-terminal-panel border-b border-terminal-border px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded bg-sky-500/15 border border-sky-500/40 flex items-center justify-center">
            <Activity className="w-4 h-4 text-sky-400" />
          </div>
          <div className="leading-tight">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold tracking-wide text-white">QUOTE</span>
              <span className="text-[10px] font-mono uppercase tracking-widest text-terminal-dim">
                TERMINAL
              </span>
            </div>
            <div className="text-[10px] font-mono text-terminal-muted truncate">
              {instrumentId ?? 'NO INSTRUMENT'}
            </div>
          </div>
        </div>

        <div className="h-6 w-px bg-terminal-border hidden sm:block" />

        <div className="flex flex-wrap items-center gap-2">
          <div className="text-[11px] font-mono text-terminal-muted flex items-center gap-1.5">
            <span className="text-terminal-dim uppercase text-[10px]">Run</span>
            <span className="text-terminal-text bg-terminal-elevated px-2 py-0.5 rounded border border-terminal-border-subtle">
              {runId ?? '—'}
            </span>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-mono font-medium border ${sessionStyle}`}
          >
            {sessionState === 'RUNNING' && (
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            )}
            {sessionState}
          </span>

          {replayMode && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono font-medium bg-fuchsia-950/80 text-fuchsia-300 border border-fuchsia-600/60">
              <History className="w-3 h-3" />
              REPLAY
            </span>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-terminal-bg border border-terminal-border-subtle font-mono text-xs tabular-nums">
          <Clock className="w-3.5 h-3.5 text-sky-400" />
          <span className="text-terminal-dim text-[10px] uppercase mr-0.5">SIM</span>
          <span className="text-white font-medium">{formatSimTimeUs(simTimeUs)}</span>
        </div>

        <div className="hidden md:flex items-center gap-1.5 px-2 py-1 rounded bg-terminal-bg border border-terminal-border-subtle font-mono text-[11px] tabular-nums text-terminal-muted">
          <span className="text-terminal-dim text-[10px] uppercase">SEQ</span>
          <span className="text-terminal-text">{lastSequence.toLocaleString('en-US')}</span>
        </div>

        <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-terminal-bg border border-terminal-border-subtle text-[11px] font-mono">
          <span className={`w-1.5 h-1.5 rounded-full ${conn.dot}`} />
          <ConnIcon className={`w-3.5 h-3.5 ${conn.text}`} />
          <span className={conn.text}>{conn.label}</span>
        </div>
      </div>
    </header>
  );
};

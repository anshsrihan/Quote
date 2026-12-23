import React from 'react';
import {
  FastForward,
  History,
  Pause,
  Play,
  RotateCcw,
  StepForward,
} from 'lucide-react';
import type { Participant, SessionState } from '../types';
import type { ControlActions } from '../hooks/useQuoteStream';

const SPEED_OPTIONS: Array<{ label: string; value: number }> = [
  { label: '0.5x', value: 0.5 },
  { label: '1x', value: 1 },
  { label: '2x', value: 2 },
  { label: '5x', value: 5 },
  { label: 'Max', value: 0 },
];

interface ControlsBarProps {
  sessionState: SessionState;
  speed: number | string;
  seedInput: string;
  onSeedInputChange: (val: string) => void;
  participants: Participant[];
  selectedAgentId: string;
  onSelectAgentId: (id: string) => void;
  busyAction: string | null;
  actions: ControlActions;
}

export const ControlsBar: React.FC<ControlsBarProps> = ({
  sessionState,
  speed,
  seedInput,
  onSeedInputChange,
  participants,
  selectedAgentId,
  onSelectAgentId,
  busyAction,
  actions,
}) => {
  const numericSpeed = Number(speed);
  const parsedSeed = seedInput.trim() !== '' && /^\d+$/.test(seedInput.trim())
    ? Number(seedInput.trim())
    : undefined;

  const isRunning = sessionState === 'RUNNING';
  const isBusy = busyAction !== null;

  const handleStart = () => {
    void actions.start({
      ...(parsedSeed !== undefined ? { seed: parsedSeed } : {}),
      ...(Number.isFinite(numericSpeed) ? { speed: numericSpeed } : {}),
    });
  };

  const handleReset = () => {
    void actions.reset(parsedSeed);
  };

  return (
    <div className="bg-terminal-panel/90 border-b border-terminal-border px-4 py-2 flex flex-wrap items-center justify-between gap-2.5">
      {/* Transport buttons */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={handleStart}
          disabled={isBusy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-emerald-600/90 hover:bg-emerald-500 text-white disabled:opacity-40 transition-colors"
        >
          <Play className="w-3.5 h-3.5" />
          Start
        </button>

        <button
          type="button"
          onClick={() => void actions.pause()}
          disabled={isBusy || !isRunning}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-terminal-elevated hover:bg-slate-700 border border-terminal-border text-terminal-text disabled:opacity-40 transition-colors"
        >
          <Pause className="w-3.5 h-3.5" />
          Pause
        </button>

        <button
          type="button"
          onClick={() => void actions.resume()}
          disabled={isBusy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-terminal-elevated hover:bg-slate-700 border border-terminal-border text-sky-300 disabled:opacity-40 transition-colors"
        >
          <FastForward className="w-3.5 h-3.5" />
          Resume
        </button>

        <button
          type="button"
          onClick={() => void actions.step(1)}
          disabled={isBusy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-terminal-elevated hover:bg-slate-700 border border-terminal-border text-terminal-text disabled:opacity-40 transition-colors"
        >
          <StepForward className="w-3.5 h-3.5" />
          Step
        </button>

        <div className="h-5 w-px bg-terminal-border mx-0.5 hidden sm:block" />

        <button
          type="button"
          onClick={handleReset}
          disabled={isBusy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-terminal-elevated hover:bg-rose-950/70 border border-terminal-border hover:border-rose-700/60 text-terminal-muted hover:text-rose-200 disabled:opacity-40 transition-colors"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Reset
        </button>

        <button
          type="button"
          onClick={() => void actions.replay()}
          disabled={isBusy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs font-medium bg-terminal-elevated hover:bg-fuchsia-950/60 border border-terminal-border hover:border-fuchsia-600/60 text-fuchsia-300 disabled:opacity-40 transition-colors"
        >
          <History className="w-3.5 h-3.5" />
          Replay
        </button>
      </div>

      {/* Right side: Speed, Seed, Focus Agent */}
      <div className="flex flex-wrap items-center gap-3">
        {/* Speed */}
        <div className="flex items-center gap-1">
          <span className="text-[10px] uppercase tracking-wider text-terminal-dim mr-1">Speed</span>
          <div className="inline-flex rounded border border-terminal-border bg-terminal-bg p-0.5">
            {SPEED_OPTIONS.map((opt) => {
              const active = numericSpeed === opt.value || (opt.value === 0 && String(speed).toLowerCase() === 'max');
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => void actions.setSpeed(opt.value)}
                  disabled={isBusy}
                  className={`px-2 py-0.5 rounded text-[11px] font-mono transition-colors ${
                    active
                      ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                      : 'text-terminal-muted hover:text-terminal-text border border-transparent'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Seed */}
        <label className="flex items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-wider text-terminal-dim">Seed</span>
          <input
            type="text"
            inputMode="numeric"
            value={seedInput}
            onChange={(e) => onSeedInputChange(e.target.value)}
            placeholder="auto"
            className="w-20 px-2 py-1 rounded bg-terminal-bg border border-terminal-border text-xs font-mono text-terminal-text placeholder:text-terminal-dim focus:outline-none focus:border-sky-500/70 tabular-nums"
          />
        </label>

        {/* Strategy / Agent Focus */}
        <label className="flex items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-wider text-terminal-dim">Focus</span>
          <select
            value={selectedAgentId}
            onChange={(e) => onSelectAgentId(e.target.value)}
            disabled={participants.length === 0}
            className="px-2 py-1 rounded bg-terminal-bg border border-terminal-border text-xs font-mono text-terminal-text focus:outline-none focus:border-sky-500/70 disabled:opacity-50 min-w-[140px]"
          >
            {participants.length === 0 ? (
              <option value="">No participants</option>
            ) : (
              participants.map((p) => (
                <option key={p.agent_id} value={p.agent_id}>
                  {p.agent_id}
                  {p.strategy ? ` (${p.strategy})` : ''}
                </option>
              ))
            )}
          </select>
        </label>
      </div>
    </div>
  );
};

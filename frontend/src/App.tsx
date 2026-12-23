import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, X } from 'lucide-react';
import { useQuoteStream } from './hooks/useQuoteStream';
import { TopStatusBar } from './components/TopStatusBar';
import { ControlsBar } from './components/ControlsBar';
import { MarketStrip } from './components/MarketStrip';
import { ActiveRfqPanel } from './components/ActiveRfqPanel';
import { AgentTelemetryCards } from './components/AgentTelemetryCards';
import { PriceInventoryChart } from './components/PriceInventoryChart';
import { LeaderboardTable } from './components/LeaderboardTable';
import { ExecutionsFeed } from './components/ExecutionsFeed';

export const App: React.FC = () => {
  const { snapshot, connectionStatus, error, clearError, busyAction, actions } = useQuoteStream();

  const [selectedAgentId, setSelectedAgentId] = useState<string>('');
  const [seedInput, setSeedInput] = useState<string>('');

  const participants = useMemo(() => snapshot?.participants ?? [], [snapshot]);
  const leaderboard = useMemo(() => snapshot?.leaderboard ?? [], [snapshot]);

  // Keep selectedAgentId synced to a real participant once available
  useEffect(() => {
    const validIds = participants.map((p) => p.agent_id);
    if (validIds.length === 0) return;
    if (!selectedAgentId || !validIds.includes(selectedAgentId)) {
      setSelectedAgentId(validIds[0]);
    }
  }, [participants, selectedAgentId]);

  // Initialize seed input from backend snapshot once if empty
  useEffect(() => {
    if (seedInput === '' && snapshot?.seed !== null && snapshot?.seed !== undefined) {
      setSeedInput(String(snapshot.seed));
    }
  }, [snapshot?.seed, seedInput]);

  const selectedParticipant = useMemo(
    () => participants.find((p) => p.agent_id === selectedAgentId) ?? null,
    [participants, selectedAgentId],
  );

  const selectedLeaderboardRow = useMemo(
    () => leaderboard.find((r) => r.agent_id === selectedAgentId) ?? null,
    [leaderboard, selectedAgentId],
  );

  return (
    <div className="min-h-screen flex flex-col bg-terminal-bg text-terminal-text">
      <TopStatusBar
        runId={snapshot?.run_id ?? null}
        instrumentId={snapshot?.instrument_id ?? null}
        sessionState={snapshot?.session_state ?? 'CREATED'}
        simTimeUs={snapshot?.sim_time_us ?? 0}
        lastSequence={snapshot?.last_sequence ?? 0}
        connectionStatus={connectionStatus}
        replayMode={snapshot?.replay_mode ?? false}
      />

      <ControlsBar
        sessionState={snapshot?.session_state ?? 'CREATED'}
        speed={snapshot?.speed ?? 1}
        seedInput={seedInput}
        onSeedInputChange={setSeedInput}
        participants={participants}
        selectedAgentId={selectedAgentId}
        onSelectAgentId={setSelectedAgentId}
        busyAction={busyAction}
        actions={actions}
      />

      {error && (
        <div className="mx-4 mt-3 px-3 py-2 rounded-md bg-rose-950/60 border border-rose-700/60 text-rose-200 text-xs font-mono flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span className="truncate">{error}</span>
          </div>
          <button
            type="button"
            onClick={clearError}
            className="text-rose-300 hover:text-white p-0.5"
            aria-label="Dismiss error"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <main className="flex-1 p-4 flex flex-col gap-3 max-w-[1680px] w-full mx-auto">
        <MarketStrip
          market={snapshot?.market ?? null}
          configHash={snapshot?.config_hash ?? null}
          seed={snapshot?.seed ?? null}
        />

        <AgentTelemetryCards
          participant={selectedParticipant}
          leaderboardRow={selectedLeaderboardRow}
        />

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-3">
          <div className="xl:col-span-5">
            <ActiveRfqPanel
              activeRfq={snapshot?.active_rfq ?? null}
              recentRfqs={snapshot?.recent_rfqs ?? []}
            />
          </div>
          <div className="xl:col-span-7">
            <PriceInventoryChart
              priceHistory={snapshot?.price_history ?? []}
              fills={snapshot?.recent_fills ?? []}
              selectedAgentId={selectedAgentId}
            />
          </div>
        </div>

        <LeaderboardTable
          rows={leaderboard}
          selectedAgentId={selectedAgentId}
          onSelectAgentId={setSelectedAgentId}
        />

        <ExecutionsFeed fills={snapshot?.recent_fills ?? []} />
      </main>
    </div>
  );
};

export default App;

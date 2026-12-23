import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  ConnectionStatus,
  FillEvent,
  PricePoint,
  StateSnapshot,
  StreamEventPayload,
  WsMessage,
} from '../types';

const MAX_RECENT_FILLS = 200;
const MAX_PRICE_HISTORY = 600;
const BASE_RECONNECT_MS = 500;
const MAX_RECONNECT_MS = 5000;

function isStateSnapshot(obj: unknown): obj is StateSnapshot {
  if (!obj || typeof obj !== 'object') return false;
  return 'session_state' in obj || 'last_sequence' in obj || 'leaderboard' in obj;
}

function normalizeSnapshot(raw: Partial<StateSnapshot>): StateSnapshot {
  return {
    run_id: raw.run_id ?? null,
    session_state: raw.session_state ?? 'CREATED',
    sim_time_us: raw.sim_time_us ?? 0,
    instrument_id: raw.instrument_id ?? null,
    market: raw.market ?? null,
    active_rfq: raw.active_rfq ?? null,
    recent_rfqs: Array.isArray(raw.recent_rfqs) ? raw.recent_rfqs : [],
    participants: Array.isArray(raw.participants) ? raw.participants : [],
    leaderboard: Array.isArray(raw.leaderboard) ? raw.leaderboard : [],
    recent_fills: Array.isArray(raw.recent_fills) ? raw.recent_fills : [],
    price_history: Array.isArray(raw.price_history) ? raw.price_history : [],
    last_sequence: typeof raw.last_sequence === 'number' ? raw.last_sequence : 0,
    replay_mode: Boolean(raw.replay_mode),
    speed: raw.speed ?? 1,
    seed: raw.seed ?? null,
    config_hash: raw.config_hash ?? null,
  };
}

function applyIncrementalEvent(prev: StateSnapshot | null, ev: StreamEventPayload): StateSnapshot | null {
  if (!prev) return null;

  const seq = typeof ev.sequence === 'number' ? ev.sequence : typeof ev.seq === 'number' ? ev.seq : prev.last_sequence;
  if (seq > 0 && seq <= prev.last_sequence && prev.last_sequence > 0) {
    return prev;
  }

  // If the event carries a full/partial state snapshot, merge it directly.
  if (ev.state && typeof ev.state === 'object') {
    return normalizeSnapshot({
      ...prev,
      ...ev.state,
      last_sequence: Math.max(prev.last_sequence, seq, ev.state.last_sequence ?? 0),
    });
  }

  const next: StateSnapshot = {
    ...prev,
    last_sequence: Math.max(prev.last_sequence, seq),
    sim_time_us: ev.sim_time_us ?? prev.sim_time_us,
  };

  const eventType = String(ev.event_type ?? ev.type ?? '').toLowerCase();
  const payload = (ev.data ?? ev.payload ?? ev) as Record<string, unknown>;

  if (eventType.includes('market')) {
    const mid = payload.mid_ticks ?? next.market?.mid_ticks;
    const bid = payload.bid_ticks ?? next.market?.bid_ticks;
    const ask = payload.ask_ticks ?? next.market?.ask_ticks;
    const bidDepth = payload.bid_depth ?? next.market?.bid_depth;
    const askDepth = payload.ask_depth ?? next.market?.ask_depth;

    next.market = {
      mid_ticks: mid as PricePoint['mid_ticks'],
      bid_ticks: bid as PricePoint['bid_ticks'],
      ask_ticks: ask as PricePoint['ask_ticks'],
      bid_depth: bidDepth as string | number | null,
      ask_depth: askDepth as string | number | null,
    };

    if (mid !== null && mid !== undefined) {
      const point: PricePoint = {
        sequence: seq,
        sim_time_us: (ev.sim_time_us ?? payload.sim_time_us ?? next.sim_time_us) as PricePoint['sim_time_us'],
        mid_ticks: mid as PricePoint['mid_ticks'],
        bid_ticks: bid as PricePoint['bid_ticks'],
        ask_ticks: ask as PricePoint['ask_ticks'],
      };
      next.price_history = [...prev.price_history, point].slice(-MAX_PRICE_HISTORY);
    }
  } else if (eventType.includes('fill') || eventType.includes('execution') || eventType.includes('trade')) {
    if (payload.agent_id && payload.price_ticks !== undefined) {
      const fill: FillEvent = {
        sequence: seq,
        sim_time_us: (ev.sim_time_us ?? payload.sim_time_us ?? next.sim_time_us) as FillEvent['sim_time_us'],
        venue: String(payload.venue ?? 'EXCHANGE'),
        agent_id: String(payload.agent_id),
        side: String(payload.side ?? 'BUY'),
        qty: (payload.qty ?? 0) as FillEvent['qty'],
        price_ticks: payload.price_ticks as FillEvent['price_ticks'],
        fee_subunits: (payload.fee_subunits ?? payload.fee) as FillEvent['fee_subunits'],
        rfq_id: (payload.rfq_id as string | null) ?? null,
        inventory_after: payload.inventory_after as FillEvent['inventory_after'],
      };
      next.recent_fills = [fill, ...prev.recent_fills].slice(0, MAX_RECENT_FILLS);
    }
  }

  return next;
}

export interface ControlActions {
  start: (opts?: { seed?: number; speed?: number }) => Promise<void>;
  pause: () => Promise<void>;
  resume: () => Promise<void>;
  step: (steps?: number) => Promise<void>;
  reset: (seed?: number) => Promise<void>;
  setSpeed: (speed: number) => Promise<void>;
  replay: () => Promise<void>;
  refresh: () => Promise<void>;
}

export function useQuoteStream() {
  const [snapshot, setSnapshot] = useState<StateSnapshot | null>(null);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('connecting');
  const [error, setError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const lastSeqRef = useRef<number>(0);
  const reconnectAttemptRef = useRef<number>(0);
  const reconnectTimerRef = useRef<number | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const unmountedRef = useRef<boolean>(false);

  const applySnapshot = useCallback((raw: Partial<StateSnapshot>) => {
    const normalized = normalizeSnapshot(raw);
    if (normalized.last_sequence >= lastSeqRef.current || normalized.run_id !== undefined) {
      lastSeqRef.current = normalized.last_sequence;
    }
    setSnapshot(normalized);
  }, []);

  const fetchState = useCallback(async () => {
    try {
      const res = await fetch('/api/state', { cache: 'no-store' });
      if (!res.ok) {
        throw new Error(`GET /api/state failed (${res.status})`);
      }
      const data = (await res.json()) as Partial<StateSnapshot>;
      if (!unmountedRef.current) {
        applySnapshot(data);
        setError(null);
      }
    } catch (err) {
      if (!unmountedRef.current) {
        setError(err instanceof Error ? err.message : 'Unable to reach backend /api/state');
      }
    }
  }, [applySnapshot]);

  useEffect(() => {
    unmountedRef.current = false;
    void fetchState();

    const connect = () => {
      if (unmountedRef.current) return;

      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const seq = lastSeqRef.current;
      const wsUrl = `${protocol}//${window.location.host}/ws?after_sequence=${seq}`;

      setConnectionStatus(reconnectAttemptRef.current === 0 ? 'connecting' : 'reconnecting');

      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        if (unmountedRef.current) {
          ws.close();
          return;
        }
        reconnectAttemptRef.current = 0;
        setConnectionStatus('connected');
        setError(null);
      };

      ws.onmessage = (event) => {
        if (unmountedRef.current) return;
        try {
          const msg = JSON.parse(event.data as string) as WsMessage;
          if (msg.type === 'snapshot' || msg.type === 'state') {
            if (isStateSnapshot(msg.data)) {
              applySnapshot(msg.data);
            }
          } else if (msg.type === 'event') {
            const payload = (msg.data ?? {}) as StreamEventPayload;
            if (isStateSnapshot(payload)) {
              applySnapshot(payload);
            } else {
              setSnapshot((prev) => {
                const updated = applyIncrementalEvent(prev, payload);
                if (updated) lastSeqRef.current = updated.last_sequence;
                return updated;
              });
            }
          } else if (msg.type === 'error') {
            setError(typeof msg.data === 'string' ? msg.data : 'WebSocket stream error');
          } else if (isStateSnapshot(msg)) {
            applySnapshot(msg as Partial<StateSnapshot>);
          }
        } catch {
          // Ignore malformed JSON frames cleanly
        }
      };

      ws.onerror = () => {
        // Close handler manages reconnect
      };

      ws.onclose = () => {
        if (unmountedRef.current) return;
        setConnectionStatus('reconnecting');
        const delay = Math.min(
          BASE_RECONNECT_MS * 2 ** reconnectAttemptRef.current,
          MAX_RECONNECT_MS,
        );
        reconnectAttemptRef.current += 1;
        reconnectTimerRef.current = window.setTimeout(connect, delay);
      };
    };

    connect();

    return () => {
      unmountedRef.current = true;
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [applySnapshot, fetchState]);

  const postControl = useCallback(
    async (action: string, path: string, body?: Record<string, unknown>) => {
      setBusyAction(action);
      try {
        const res = await fetch(path, {
          method: 'POST',
          headers: body ? { 'Content-Type': 'application/json' } : undefined,
          body: body ? JSON.stringify(body) : undefined,
        });
        if (!res.ok) {
          let detail = `${action} failed (${res.status})`;
          try {
            const errJson = (await res.json()) as { detail?: string; error?: string; message?: string };
            detail = errJson.detail ?? errJson.error ?? errJson.message ?? detail;
          } catch {
            // Use HTTP status message
          }
          throw new Error(detail);
        }
        const json = await res.json().catch(() => null);
        if (json && typeof json === 'object') {
          const maybeState = (json as { state?: unknown }).state ?? json;
          if (isStateSnapshot(maybeState)) {
            applySnapshot(maybeState);
          } else {
            await fetchState();
          }
        } else {
          await fetchState();
        }
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : `${action} request failed`);
      } finally {
        setBusyAction(null);
      }
    },
    [applySnapshot, fetchState],
  );

  const actions: ControlActions = {
    start: (opts) => postControl('start', '/api/control/start', opts),
    pause: () => postControl('pause', '/api/control/pause'),
    resume: () => postControl('resume', '/api/control/resume'),
    step: (steps = 1) => postControl('step', '/api/control/step', { steps }),
    reset: (seed) => postControl('reset', '/api/control/reset', seed !== undefined ? { seed } : undefined),
    setSpeed: (speed) => postControl('speed', '/api/control/speed', { speed }),
    replay: () => postControl('replay', '/api/control/replay'),
    refresh: fetchState,
  };

  return {
    snapshot,
    connectionStatus,
    error,
    clearError: () => setError(null),
    busyAction,
    actions,
  };
}

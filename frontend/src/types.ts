export type IntLike = string | number | null | undefined;

export type SessionState =
  | 'CREATED'
  | 'INITIALIZED'
  | 'RUNNING'
  | 'CLOSING'
  | 'SETTLED'
  | 'FINALIZED'
  | 'PAUSED'
  | (string & {});

export type Side = 'BUY' | 'SELL' | (string & {});

export type Venue = 'RFQ' | 'EXCHANGE' | 'TERMINAL_SETTLEMENT' | (string & {});

export interface MarketData {
  mid_ticks: IntLike;
  bid_ticks: IntLike;
  ask_ticks: IntLike;
  bid_depth: IntLike;
  ask_depth: IntLike;
  spread_ticks?: IntLike;
}

export interface SubmittedQuote {
  agent_id: string;
  strategy?: string;
  side?: Side;
  price_ticks?: IntLike;
  qty?: IntLike;
  status?: string;
  accepted?: boolean;
  is_winner?: boolean;
  submitted_at_us?: IntLike;
}

export interface RfqRecord {
  rfq_id: string;
  client_side?: Side;
  side?: Side;
  qty: IntLike;
  deadline_us?: IntLike;
  deadline_sim_time_us?: IntLike;
  created_us?: IntLike;
  status: string;
  quotes?: SubmittedQuote[];
  submitted_quotes?: SubmittedQuote[];
  winning_quote_ticks?: IntLike;
  winning_price_ticks?: IntLike;
  winning_agent_id?: string | null;
  winner_id?: string | null;
  winner_agent_id?: string | null;
}

export interface Participant {
  agent_id: string;
  strategy?: string;
  name?: string;
  inventory?: IntLike;
  pending_qty?: IntLike;
  pending_inventory?: IntLike;
  inventory_limit?: IntLike;
  max_inventory?: IntLike;
  cash_subunits?: IntLike;
  cash?: IntLike;
  mtm_equity_subunits?: IntLike;
  mtm_pnl_subunits?: IntLike;
  net_pnl_subunits?: IntLike;
  net_terminal_pnl_subunits?: IntLike;
  pre_settlement_pnl_subunits?: IntLike;
  client_volume?: IntLike;
  rfq_wins?: IntLike;
  fees_subunits?: IntLike;
  risk_limit?: IntLike;
}

export interface LeaderboardEntry {
  rank?: number;
  agent_id: string;
  strategy?: string;
  inventory?: IntLike;
  pending_qty?: IntLike;
  inventory_limit?: IntLike;
  cash_subunits?: IntLike;
  cash?: IntLike;
  mtm_equity_subunits?: IntLike;
  mtm_pnl_subunits?: IntLike;
  pre_settlement_pnl_subunits?: IntLike;
  terminal_cost_subunits?: IntLike;
  terminal_cost?: IntLike;
  net_terminal_pnl_subunits?: IntLike;
  net_pnl_subunits?: IntLike;
  rfq_wins?: IntLike;
  client_volume?: IntLike;
  fees_subunits?: IntLike;
  fees?: IntLike;
}

export interface FillEvent {
  sequence?: number;
  seq?: number;
  sim_time_us?: IntLike;
  timestamp_us?: IntLike;
  venue: Venue;
  agent_id: string;
  side: Side;
  qty: IntLike;
  price_ticks: IntLike;
  fee_subunits?: IntLike;
  fee?: IntLike;
  rfq_id?: string | null;
  fill_id?: string | null;
  inventory_after?: IntLike;
}

export interface PricePoint {
  sequence?: number;
  sim_time_us: IntLike;
  mid_ticks: IntLike;
  bid_ticks?: IntLike;
  ask_ticks?: IntLike;
}

export interface StateSnapshot {
  run_id: string | null;
  session_state: SessionState;
  sim_time_us: IntLike;
  instrument_id: string | null;
  market: MarketData | null;
  active_rfq: RfqRecord | null;
  recent_rfqs: RfqRecord[];
  participants: Participant[];
  leaderboard: LeaderboardEntry[];
  recent_fills: FillEvent[];
  price_history: PricePoint[];
  last_sequence: number;
  replay_mode: boolean;
  speed: number | string;
  seed: number | string | null;
  config_hash: string | null;
}

export interface StreamEventPayload {
  event_type?: string;
  type?: string;
  sequence?: number;
  seq?: number;
  sim_time_us?: IntLike;
  data?: Record<string, unknown>;
  payload?: Record<string, unknown>;
  state?: Partial<StateSnapshot>;
  [key: string]: unknown;
}

export interface WsMessage {
  type: 'snapshot' | 'state' | 'event' | 'error' | (string & {});
  data?: unknown;
  sequence?: number;
}

export type ConnectionStatus = 'connecting' | 'connected' | 'reconnecting' | 'disconnected';

import type { IntLike } from '../types';

/**
 * Safely parse an authoritative integer field arriving as a string or number into BigInt
 * without float rounding corruption. Returns null for empty/non-integer values.
 */
export function toBigInt(value: IntLike): bigint | null {
  if (value === null || value === undefined) return null;
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (trimmed === '') return null;
    if (/^-?\d+$/.test(trimmed)) {
      return BigInt(trimmed);
    }
    return null;
  }
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return null;
    return BigInt(Math.trunc(value));
  }
  return null;
}

/**
 * Safely convert an IntLike value to a JS number (only for visual plotting / ratios / clocks).
 */
export function toNumber(value: IntLike): number | null {
  if (value === null || value === undefined) return null;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  const trimmed = value.trim();
  if (trimmed === '') return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * Format a BigInt with ASCII thousands separators (exact, zero float conversion).
 */
export function formatBigInt(value: bigint, showSign = false): string {
  const negative = value < 0n;
  const abs = negative ? -value : value;
  const raw = abs.toString();
  const grouped = raw.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  if (negative) return `-${grouped}`;
  if (showSign && value > 0n) return `+${grouped}`;
  return grouped;
}

/**
 * Format an authoritative integer subunit field (cash / PnL / fees / terminal cost).
 */
export function formatInt(value: IntLike, showSign = false): string {
  const bi = toBigInt(value);
  if (bi !== null) return formatBigInt(bi, showSign);
  if (typeof value === 'string' && value.trim() !== '') return value;
  return '—';
}

/**
 * Format ticks with exact integer display (supports string or number).
 */
export function formatTicks(value: IntLike): string {
  const bi = toBigInt(value);
  if (bi !== null) return formatBigInt(bi, false);
  const num = toNumber(value);
  if (num !== null) return num.toLocaleString('en-US', { maximumFractionDigits: 4 });
  return '—';
}

/**
 * Format simulated clock from integer microseconds (µs) into crisp ms / s display.
 */
export function formatSimTimeUs(usValue: IntLike): string {
  const bi = toBigInt(usValue);
  if (bi === null) return '—';
  const negative = bi < 0n;
  const abs = negative ? -bi : bi;
  const prefix = negative ? '-' : '';

  const totalMs = abs / 1000n;
  const remUs = abs % 1000n;

  if (totalMs < 1000n) {
    return `${prefix}${totalMs.toString()}.${remUs.toString().padStart(3, '0')} ms`;
  }

  const seconds = totalMs / 1000n;
  const remMs = totalMs % 1000n;
  if (seconds < 60n) {
    return `${prefix}${seconds.toString()}.${remMs.toString().padStart(3, '0')} s`;
  }

  const mins = seconds / 60n;
  const remSec = seconds % 60n;
  return `${prefix}${mins.toString().padStart(2, '0')}:${remSec.toString().padStart(2, '0')}.${remMs.toString().padStart(3, '0')}`;
}

/**
 * Format short timestamp for table rows.
 */
export function formatSimTimeCompact(usValue: IntLike): string {
  const bi = toBigInt(usValue);
  if (bi === null) return '—';
  const abs = bi < 0n ? -bi : bi;
  const sign = bi < 0n ? '-' : '';
  const totalMs = abs / 1000n;
  const seconds = totalMs / 1000n;
  const remMs = totalMs % 1000n;
  return `${sign}${seconds.toString()}.${remMs.toString().padStart(3, '0')}s`;
}

/**
 * Exact BigInt spread calculation: ask - bid.
 */
export function computeSpreadTicks(bid: IntLike, ask: IntLike, explicit?: IntLike): bigint | null {
  const exp = toBigInt(explicit);
  if (exp !== null) return exp;
  const b = toBigInt(bid);
  const a = toBigInt(ask);
  if (b === null || a === null) return null;
  return a - b;
}

/**
 * Compute risk utilisation ratio = (|I| + pending) / L in [0, 1+] for display.
 */
export function computeRiskUtilisation(
  inventory: IntLike,
  pending: IntLike,
  limit: IntLike,
): number | null {
  const inv = toNumber(inventory);
  const lim = toNumber(limit);
  if (inv === null || lim === null || lim <= 0) return null;
  const pend = Math.abs(toNumber(pending) ?? 0);
  return (Math.abs(inv) + pend) / lim;
}

/**
 * Returns Tailwind text color class for signed integer PnL values.
 */
export function pnlColorClass(value: IntLike): string {
  const bi = toBigInt(value);
  if (bi === null) return 'text-terminal-muted';
  if (bi > 0n) return 'text-emerald-400';
  if (bi < 0n) return 'text-rose-400';
  return 'text-terminal-text';
}

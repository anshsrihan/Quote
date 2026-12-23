import React, { useMemo } from 'react';
import { LineChart } from 'lucide-react';
import type { FillEvent, PricePoint } from '../types';
import { formatSimTimeCompact, formatTicks, toNumber } from '../utils/format';

interface PriceInventoryChartProps {
  priceHistory: PricePoint[];
  fills: FillEvent[];
  selectedAgentId: string;
}

const WIDTH = 720;
const HEIGHT = 260;
const PAD_LEFT = 54;
const PAD_RIGHT = 14;
const PAD_TOP = 16;
const PRICE_BOTTOM = 168;
const INV_TOP = 188;
const INV_BOTTOM = 236;

export const PriceInventoryChart: React.FC<PriceInventoryChartProps> = ({
  priceHistory,
  fills,
  selectedAgentId,
}) => {
  const { pricePoints, invPoints, hasData } = useMemo(() => {
    const pData = priceHistory
      .map((pt) => {
        const t = toNumber(pt.sim_time_us);
        const mid = toNumber(pt.mid_ticks);
        if (t === null || mid === null) return null;
        return {
          t,
          mid,
          bid: toNumber(pt.bid_ticks),
          ask: toNumber(pt.ask_ticks),
        };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null)
      .sort((a, b) => a.t - b.t);

    // Derive inventory series strictly from actual Fill events for the selected agent
    const agentFills = fills
      .filter((f) => !selectedAgentId || f.agent_id === selectedAgentId)
      .map((f) => ({
        t: toNumber(f.sim_time_us ?? f.timestamp_us) ?? 0,
        seq: f.sequence ?? f.seq ?? 0,
        side: String(f.side).toUpperCase(),
        qty: toNumber(f.qty) ?? 0,
        invAfter: toNumber(f.inventory_after),
      }))
      .sort((a, b) => (a.t !== b.t ? a.t - b.t : a.seq - b.seq));

    let runningInv = 0;
    const iData = agentFills.map((f) => {
      if (f.invAfter !== null) {
        runningInv = f.invAfter;
      } else {
        runningInv += f.side === 'BUY' ? f.qty : f.side === 'SELL' ? -f.qty : 0;
      }
      return { t: f.t, inv: runningInv };
    });

    return {
      pricePoints: pData,
      invPoints: iData,
      hasData: pData.length > 0 || iData.length > 0,
    };
  }, [priceHistory, fills, selectedAgentId]);

  const chart = useMemo(() => {
    if (!hasData) return null;

    const allTimes = [
      ...pricePoints.map((p) => p.t),
      ...invPoints.map((i) => i.t),
    ];
    const minT = Math.min(...allTimes);
    const maxT = Math.max(...allTimes);
    const spanT = maxT > minT ? maxT - minT : 1;
    const plotW = WIDTH - PAD_LEFT - PAD_RIGHT;
    const mapX = (t: number) => PAD_LEFT + ((t - minT) / spanT) * plotW;

    // Price scale
    const priceVals = pricePoints.flatMap((p) => {
      const vals = [p.mid];
      if (p.bid !== null) vals.push(p.bid);
      if (p.ask !== null) vals.push(p.ask);
      return vals;
    });
    const minP = priceVals.length > 0 ? Math.min(...priceVals) : 0;
    const maxP = priceVals.length > 0 ? Math.max(...priceVals) : 1;
    const padP = maxP > minP ? (maxP - minP) * 0.1 : Math.max(Math.abs(maxP) * 0.01, 1);
    const loP = minP - padP;
    const hiP = maxP + padP;
    const mapPriceY = (p: number) =>
      PRICE_BOTTOM - ((p - loP) / (hiP - loP)) * (PRICE_BOTTOM - PAD_TOP);

    const midPath = pricePoints
      .map((p, idx) => `${idx === 0 ? 'M' : 'L'}${mapX(p.t).toFixed(1)},${mapPriceY(p.mid).toFixed(1)}`)
      .join(' ');

    const bidPoints = pricePoints.filter((p) => p.bid !== null && p.ask !== null);
    let bandPath = '';
    if (bidPoints.length >= 2) {
      const upper = bidPoints
        .map((p, idx) => `${idx === 0 ? 'M' : 'L'}${mapX(p.t).toFixed(1)},${mapPriceY(p.ask!).toFixed(1)}`)
        .join(' ');
      const lower = [...bidPoints]
        .reverse()
        .map((p) => `L${mapX(p.t).toFixed(1)},${mapPriceY(p.bid!).toFixed(1)}`)
        .join(' ');
      bandPath = `${upper} ${lower} Z`;
    }

    // Inventory scale (symmetric around 0)
    const maxAbsInv = Math.max(1, ...invPoints.map((i) => Math.abs(i.inv)));
    const invMidY = (INV_TOP + INV_BOTTOM) / 2;
    const invHalfH = (INV_BOTTOM - INV_TOP) / 2;
    const mapInvY = (inv: number) => invMidY - (inv / maxAbsInv) * invHalfH;

    let invPath = '';
    if (invPoints.length > 0) {
      invPath = invPoints
        .map((pt, idx) => {
          const x = mapX(pt.t).toFixed(1);
          const y = mapInvY(pt.inv).toFixed(1);
          if (idx === 0) return `M${PAD_LEFT.toFixed(1)},${invMidY.toFixed(1)} L${x},${invMidY.toFixed(1)} L${x},${y}`;
          const prevY = mapInvY(invPoints[idx - 1].inv).toFixed(1);
          return `L${x},${prevY} L${x},${y}`;
        })
        .join(' ');
    }

    return {
      minT,
      maxT,
      loP,
      hiP,
      midPath,
      bandPath,
      invPath,
      invMidY,
      maxAbsInv,
      mapX,
      mapPriceY,
      lastPrice: pricePoints[pricePoints.length - 1] ?? null,
      lastInv: invPoints[invPoints.length - 1] ?? null,
    };
  }, [hasData, pricePoints, invPoints]);

  return (
    <section className="terminal-panel flex flex-col h-full min-h-[240px]">
      <div className="terminal-header">
        <div className="flex items-center gap-1.5">
          <LineChart className="w-3.5 h-3.5 text-sky-400" />
          <span>Mid Price & Inventory</span>
          {selectedAgentId && (
            <span className="text-[10px] font-mono lowercase px-1.5 py-0.5 rounded bg-terminal-bg text-terminal-muted border border-terminal-border-subtle">
              inv: {selectedAgentId}
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[10px] font-mono">
          <span className="text-sky-400">
            MID {chart?.lastPrice ? formatTicks(chart.lastPrice.mid) : '—'}
          </span>
          <span className="text-emerald-400">
            INV {chart?.lastInv ? (chart.lastInv.inv > 0 ? `+${chart.lastInv.inv}` : chart.lastInv.inv) : '—'}
          </span>
        </div>
      </div>

      {!chart ? (
        <div className="flex-1 flex flex-col items-center justify-center p-6 text-center text-terminal-dim">
          <LineChart className="w-7 h-7 mb-2 opacity-40" />
          <p className="text-xs">Waiting for MarketUpdate / Fill events to plot.</p>
        </div>
      ) : (
        <div className="p-2 flex-1 flex items-center">
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            className="w-full h-full max-h-[260px]"
            preserveAspectRatio="none"
          >
            {/* Gridlines for price panel */}
            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const y = PAD_TOP + frac * (PRICE_BOTTOM - PAD_TOP);
              const val = chart.hiP - frac * (chart.hiP - chart.loP);
              return (
                <g key={frac}>
                  <line
                    x1={PAD_LEFT}
                    y1={y}
                    x2={WIDTH - PAD_RIGHT}
                    y2={y}
                    stroke="#152033"
                    strokeWidth="1"
                  />
                  <text
                    x={PAD_LEFT - 6}
                    y={y + 3}
                    textAnchor="end"
                    className="fill-[#64748b] text-[9px] font-mono"
                  >
                    {val.toFixed(1)}
                  </text>
                </g>
              );
            })}

            {/* Bid/Ask band if available */}
            {chart.bandPath && (
              <path d={chart.bandPath} fill="rgba(56, 189, 248, 0.08)" />
            )}

            {/* Mid-price line */}
            {chart.midPath && (
              <path
                d={chart.midPath}
                fill="none"
                stroke="#38bdf8"
                strokeWidth="1.75"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}

            {/* Latest price dot */}
            {chart.lastPrice && (
              <circle
                cx={chart.mapX(chart.lastPrice.t)}
                cy={chart.mapPriceY(chart.lastPrice.mid)}
                r="3"
                fill="#38bdf8"
              />
            )}

            {/* Divider & Inventory subplot */}
            <line
              x1={PAD_LEFT}
              y1={INV_TOP - 8}
              x2={WIDTH - PAD_RIGHT}
              y2={INV_TOP - 8}
              stroke="#1e293b"
              strokeWidth="1"
            />
            <line
              x1={PAD_LEFT}
              y1={chart.invMidY}
              x2={WIDTH - PAD_RIGHT}
              y2={chart.invMidY}
              stroke="#334155"
              strokeWidth="1"
              strokeDasharray="3 3"
            />

            <text
              x={PAD_LEFT - 6}
              y={INV_TOP + 6}
              textAnchor="end"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              +{chart.maxAbsInv}
            </text>
            <text
              x={PAD_LEFT - 6}
              y={chart.invMidY + 3}
              textAnchor="end"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              0
            </text>
            <text
              x={PAD_LEFT - 6}
              y={INV_BOTTOM}
              textAnchor="end"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              -{chart.maxAbsInv}
            </text>

            {chart.invPath && (
              <path
                d={chart.invPath}
                fill="none"
                stroke="#10b981"
                strokeWidth="1.5"
                strokeLinejoin="miter"
              />
            )}

            {/* X-axis timestamps */}
            <text
              x={PAD_LEFT}
              y={HEIGHT - 6}
              textAnchor="start"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              {formatSimTimeCompact(Math.round(chart.minT))}
            </text>
            <text
              x={(PAD_LEFT + WIDTH - PAD_RIGHT) / 2}
              y={HEIGHT - 6}
              textAnchor="middle"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              {formatSimTimeCompact(Math.round((chart.minT + chart.maxT) / 2))}
            </text>
            <text
              x={WIDTH - PAD_RIGHT}
              y={HEIGHT - 6}
              textAnchor="end"
              className="fill-[#64748b] text-[9px] font-mono"
            >
              {formatSimTimeCompact(Math.round(chart.maxT))}
            </text>
          </svg>
        </div>
      )}
    </section>
  );
};

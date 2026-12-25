import React, { useMemo, useState } from 'react'
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  Award,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Clock,
  Coins,
  Filter,
  Flame,
  Gauge,
  Globe2,
  Layers,
  PieChart,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
  Trophy
} from 'lucide-react'
import {
  ArenaBotDetail,
  ArenaEquityPoint,
  ArenaLeaderboardRow,
  ArenaOverviewResponse
} from '../../services/api'

interface BotDetailAnalyticsProps {
  bot: ArenaBotDetail
  onSelectSymbol: (symbol: string) => void
  onOpenBotControl?: (botId: string) => void
}

interface ArenaGlobalAnalyticsProps {
  data: ArenaOverviewResponse
  selectedBotId: string | null
  onSelectBotId: (botId: string | null) => void
  onSelectSymbol: (symbol: string) => void
  onOpenBotControl: (botId: string) => void
}

function formatDuration(mins: number): string {
  if (!mins || mins <= 0) return '-'
  if (mins < 60) return `${mins.toFixed(0)}m`
  const h = Math.floor(mins / 60)
  const m = Math.round(mins % 60)
  return m > 0 ? `${h}j ${m}m` : `${h}j`
}

function getGradeStyle(grade: string): { text: string; bg: string; border: string; ring: string } {
  switch (grade) {
    case 'S':
      return {
        text: 'text-amber-200',
        bg: 'bg-amber-500/20',
        border: 'border-amber-400/60',
        ring: '#fbbf24'
      }
    case 'A':
      return {
        text: 'text-emerald-200',
        bg: 'bg-emerald-500/20',
        border: 'border-emerald-400/60',
        ring: '#34d399'
      }
    case 'B':
      return {
        text: 'text-sky-200',
        bg: 'bg-sky-500/20',
        border: 'border-sky-400/60',
        ring: '#38bdf8'
      }
    case 'C':
      return {
        text: 'text-yellow-200',
        bg: 'bg-yellow-500/15',
        border: 'border-yellow-500/45',
        ring: '#eab308'
      }
    case 'D':
      return {
        text: 'text-orange-200',
        bg: 'bg-orange-500/15',
        border: 'border-orange-500/45',
        ring: '#fb923c'
      }
    case 'F':
      return {
        text: 'text-rose-200',
        bg: 'bg-rose-500/20',
        border: 'border-rose-500/50',
        ring: '#fb7185'
      }
    default:
      return {
        text: 'text-slate-300',
        bg: 'bg-slate-800/80',
        border: 'border-slate-700',
        ring: '#64748b'
      }
  }
}

/** Interactive SVG Dual Chart: Equity Curve + Synchronized Underwater Drawdown */
const EquityDrawdownChart: React.FC<{
  points: ArenaEquityPoint[]
  initialBalance: number
}> = ({ points, initialBalance }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  if (!points || points.length < 2) {
    return (
      <div className="h-56 flex flex-col items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl bg-[#0d1118]/60">
        <Activity className="w-6 h-6 text-slate-600 mb-2" />
        <span>Belum cukup histori trade untuk menggambar kurva equity.</span>
      </div>
    )
  }

  const width = 760
  const eqHeight = 190
  const ddHeight = 76
  const padL = 54
  const padR = 16
  const padT = 16
  const padB = 18
  const plotW = width - padL - padR
  const eqPlotH = eqHeight - padT - padB
  const ddPlotH = ddHeight - 16

  const eqVals = points.map((p) => p.equity)
  const rawMin = Math.min(initialBalance, ...eqVals)
  const rawMax = Math.max(initialBalance, ...eqVals)
  const span = Math.max(5, rawMax - rawMin)
  const minEq = rawMin - span * 0.08
  const maxEq = rawMax + span * 0.08

  const maxDd = Math.max(2, ...points.map((p) => p.drawdown_pct))

  const xAt = (i: number) => padL + (i / Math.max(1, points.length - 1)) * plotW
  const yEq = (v: number) => padT + (1 - (v - minEq) / Math.max(1e-6, maxEq - minEq)) * eqPlotH
  const yDd = (d: number) => 6 + (d / maxDd) * ddPlotH

  const eqLine = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yEq(p.equity).toFixed(1)}`).join(' ')
  const eqArea = `${eqLine} L ${xAt(points.length - 1).toFixed(1)} ${(padT + eqPlotH).toFixed(1)} L ${xAt(0).toFixed(1)} ${(padT + eqPlotH).toFixed(1)} Z`

  const ddLine = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yDd(p.drawdown_pct).toFixed(1)}`).join(' ')
  const ddArea = `M ${xAt(0).toFixed(1)} 6 ${points.map((p, i) => `L ${xAt(i).toFixed(1)} ${yDd(p.drawdown_pct).toFixed(1)}`).join(' ')} L ${xAt(points.length - 1).toFixed(1)} 6 Z`

  const lastPt = points[points.length - 1]
  const isProfitable = lastPt.equity >= initialBalance
  const strokeColor = isProfitable ? '#34d399' : '#fb7185'
  const gradId = isProfitable ? 'eqGradPos' : 'eqGradNeg'
  const baseLineY = yEq(initialBalance)

  const activePoint = hoverIdx !== null && points[hoverIdx] ? points[hoverIdx] : lastPt
  const activeI = hoverIdx !== null && points[hoverIdx] ? hoverIdx : points.length - 1

  const eqTicks = [maxEq, (maxEq + minEq) / 2, minEq]

  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const relX = ((e.clientX - rect.left) / rect.width) * width
    const ratio = (relX - padL) / plotW
    const idx = Math.max(0, Math.min(points.length - 1, Math.round(ratio * (points.length - 1))))
    setHoverIdx(idx)
  }

  return (
    <div className="space-y-2">
      {/* Hover Readout Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-[#0d1118] border border-slate-800/90 text-[11px] font-mono">
        <div className="flex items-center space-x-2.5">
          <span className="text-slate-400">
            {activePoint.idx === 0
              ? 'Modal Awal'
              : activePoint.symbol === 'LIVE'
              ? 'Mark-to-Market Live'
              : `Trade #${activePoint.idx}`}
          </span>
          {activePoint.symbol !== 'INIT' && activePoint.symbol !== 'LIVE' && (
            <span className="px-1.5 py-0.5 rounded bg-slate-800 text-white font-bold">
              {activePoint.symbol}{' '}
              <span className={activePoint.side === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}>
                {activePoint.side}
              </span>
            </span>
          )}
          <span className="text-slate-500">{activePoint.time_str}</span>
        </div>
        <div className="flex items-center space-x-3">
          {activePoint.idx > 0 && (
            <span className={activePoint.pnl >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
              PnL: {activePoint.pnl >= 0 ? '+' : ''}${activePoint.pnl.toFixed(2)}
            </span>
          )}
          <span className="text-white font-bold">Equity: ${activePoint.equity.toFixed(2)}</span>
          <span className="text-rose-300">DD: -{activePoint.drawdown_pct.toFixed(2)}%</span>
        </div>
      </div>

      {/* Main Equity SVG */}
      <div className="bg-[#0d1118] border border-slate-800/80 rounded-xl p-2">
        <svg
          viewBox={`0 0 ${width} ${eqHeight}`}
          className="w-full h-44 cursor-crosshair select-none"
          onMouseMove={handleMouseMove}
          onMouseLeave={() => setHoverIdx(null)}
        >
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={strokeColor} stopOpacity="0.32" />
              <stop offset="100%" stopColor={strokeColor} stopOpacity="0.02" />
            </linearGradient>
          </defs>

          {/* Horizontal Grid + Y Labels */}
          {eqTicks.map((val, idx) => {
            const y = yEq(val)
            return (
              <g key={idx}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#1e293b" strokeWidth="1" strokeDasharray="3 3" />
                <text x={padL - 6} y={y + 3} textAnchor="end" fill="#64748b" fontSize="9.5" fontFamily="monospace">
                  ${val.toFixed(0)}
                </text>
              </g>
            )
          })}

          {/* Initial Balance Baseline */}
          <line
            x1={padL}
            y1={baseLineY}
            x2={width - padR}
            y2={baseLineY}
            stroke="#94a3b8"
            strokeOpacity="0.55"
            strokeWidth="1"
            strokeDasharray="4 4"
          />

          {/* Area & Line */}
          <path d={eqArea} fill={`url(#${gradId})`} />
          <path d={eqLine} fill="none" stroke={strokeColor} strokeWidth="2.2" strokeLinejoin="round" />

          {/* Active Crosshair & Dot */}
          <line
            x1={xAt(activeI)}
            y1={padT}
            x2={xAt(activeI)}
            y2={padT + eqPlotH}
            stroke="#94a3b8"
            strokeOpacity="0.4"
            strokeDasharray="2 2"
          />
          <circle
            cx={xAt(activeI)}
            cy={yEq(activePoint.equity)}
            r="4.2"
            fill={strokeColor}
            stroke="#0b0e14"
            strokeWidth="2"
          />
        </svg>

        {/* Underwater Drawdown Strip */}
        <div className="border-t border-slate-800/80 pt-1">
          <div className="flex items-center justify-between px-2 text-[9px] font-mono text-slate-500">
            <span>UNDERWATER DRAWDOWN (%)</span>
            <span className="text-rose-400">Max DD: -{maxDd.toFixed(2)}%</span>
          </div>
          <svg
            viewBox={`0 0 ${width} ${ddHeight}`}
            className="w-full h-16 cursor-crosshair select-none"
            onMouseMove={handleMouseMove}
            onMouseLeave={() => setHoverIdx(null)}
          >
            <line x1={padL} y1={6} x2={width - padR} y2={6} stroke="#334155" strokeWidth="1" />
            <text x={padL - 6} y={10} textAnchor="end" fill="#64748b" fontSize="9" fontFamily="monospace">
              0%
            </text>
            <text x={padL - 6} y={6 + ddPlotH} textAnchor="end" fill="#fb7185" fontSize="9" fontFamily="monospace">
              -{maxDd.toFixed(0)}%
            </text>
            <path d={ddArea} fill="#f43f5e" fillOpacity="0.22" />
            <path d={ddLine} fill="none" stroke="#fb7185" strokeWidth="1.5" />
            <circle cx={xAt(activeI)} cy={yDd(activePoint.drawdown_pct)} r="3.2" fill="#fb7185" />
          </svg>
        </div>
      </div>
    </div>
  )
}

/** Deep Single-Bot Analytics View (reusable inside Bot sub-tab & Global Analytics Inspector) */
export const BotDetailAnalyticsView: React.FC<BotDetailAnalyticsProps> = ({
  bot,
  onSelectSymbol,
  onOpenBotControl
}) => {
  const analytics = bot.analytics
  const kpi = bot.kpi

  if (!analytics) {
    return (
      <div className="p-8 text-center text-xs text-slate-400 bg-[#12161f] border border-[#253044] rounded-xl">
        Data analisis belum tersedia untuk bot ini.
      </div>
    )
  }

  const gradeStyle = getGradeStyle(analytics.grade)
  const dirLong = analytics.direction_stats.LONG
  const dirShort = analytics.direction_stats.SHORT
  const maxSymAbs = Math.max(1, ...analytics.symbol_stats.map((s) => Math.abs(s.net_pnl)))
  const maxDailyAbs = Math.max(1, ...analytics.daily_pnl.map((d) => Math.abs(d.net_pnl)))

  return (
    <div className="space-y-4">
      {/* 1. Health Score Grade & Tactical Diagnostics Banner */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 flex items-center justify-between gap-4">
          <div className="flex items-center space-x-3.5">
            <div
              className={`w-16 h-16 rounded-2xl border-2 flex flex-col items-center justify-center shrink-0 ${gradeStyle.bg} ${gradeStyle.border}`}
            >
              <span className={`text-2xl font-black font-mono leading-none ${gradeStyle.text}`}>
                {analytics.grade}
              </span>
              <span className="text-[9px] font-mono text-slate-300 mt-0.5">{analytics.health_score}/100</span>
            </div>
            <div>
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Quant Health Score
              </div>
              <div className="text-sm font-bold text-white">{bot.name}</div>
              <div className="text-[11px] font-mono text-slate-400 mt-0.5">
                {bot.badge} • {kpi.total_trades} trade selesai • {kpi.open_trades} aktif
              </div>
              {onOpenBotControl && (
                <button
                  type="button"
                  onClick={() => onOpenBotControl(bot.id)}
                  className="mt-2 px-2.5 py-1 rounded bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-300 text-[10px] font-bold cursor-pointer"
                >
                  ⚙️ Buka Kontrol & Pengaturan Bot →
                </button>
              )}
            </div>
          </div>
          <div className="text-right font-mono shrink-0">
            <div className="text-[10px] text-slate-400">ROI Total</div>
            <div className={`text-lg font-black ${kpi.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
              {kpi.roi_pct >= 0 ? '+' : ''}
              {kpi.roi_pct.toFixed(2)}%
            </div>
            <div className={`text-xs font-bold ${kpi.net_pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
              {kpi.net_pnl >= 0 ? '+' : ''}${kpi.net_pnl.toFixed(2)}
            </div>
          </div>
        </div>

        {/* Automated Diagnostics & Insights */}
        <div className="xl:col-span-2 bg-[#12161f] border border-[#253044] rounded-xl p-4">
          <div className="flex items-center space-x-2 mb-2.5">
            <Sparkles className="w-4 h-4 text-amber-400" />
            <h4 className="text-xs font-bold uppercase tracking-wider text-white">
              Diagnosa Performa & Rekomendasi Taktis
            </h4>
          </div>
          <div className="space-y-1.5">
            {analytics.insights.map((msg, i) => (
              <div
                key={i}
                className="text-xs text-slate-200 bg-[#0d1118] border border-slate-800/80 rounded-lg px-3 py-2 flex items-start space-x-2"
              >
                <span className="text-amber-400 font-mono font-bold">•</span>
                <span>{msg}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 2. Deep Quant KPI Matrix */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Expectancy / Trade</span>
            <Target className="w-3 h-3 text-amber-400" />
          </div>
          <div
            className={`text-base font-mono font-black mt-1 ${
              analytics.expectancy >= 0 ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {analytics.expectancy >= 0 ? '+' : ''}${analytics.expectancy.toFixed(2)}
          </div>
          <div className="text-[10px] font-mono text-slate-500">Rata-rata profit/eksekusi</div>
        </div>

        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Sharpe / Sortino</span>
            <Gauge className="w-3 h-3 text-sky-400" />
          </div>
          <div className="text-base font-mono font-black text-white mt-1">
            {analytics.sharpe_ratio.toFixed(2)}{' '}
            <span className="text-xs text-sky-300">/ {analytics.sortino_ratio.toFixed(2)}</span>
          </div>
          <div className="text-[10px] font-mono text-slate-500">Risk-adjusted return</div>
        </div>

        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Calmar / Recovery</span>
            <ShieldAlert className="w-3 h-3 text-emerald-400" />
          </div>
          <div className="text-base font-mono font-black text-white mt-1">
            {analytics.calmar_ratio.toFixed(2)}{' '}
            <span className="text-xs text-emerald-300">/ {analytics.recovery_factor.toFixed(2)}</span>
          </div>
          <div className="text-[10px] font-mono text-slate-500">Max DD -${analytics.max_dd_usd.toFixed(1)}</div>
        </div>

        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Win / Loss Streak</span>
            <Flame className="w-3 h-3 text-orange-400" />
          </div>
          <div className="text-base font-mono font-black mt-1">
            <span className="text-emerald-400">{analytics.max_win_streak}W</span>
            <span className="text-slate-600 mx-1">/</span>
            <span className="text-rose-400">{analytics.max_loss_streak}L</span>
          </div>
          <div className="text-[10px] font-mono text-slate-500">
            Saat ini:{' '}
            <span className={analytics.current_streak >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
              {analytics.current_streak > 0
                ? `+${analytics.current_streak} Win`
                : analytics.current_streak < 0
                ? `${analytics.current_streak} Loss`
                : 'Netral'}
            </span>
          </div>
        </div>

        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Durasi Hold Rata-rata</span>
            <Clock className="w-3 h-3 text-indigo-400" />
          </div>
          <div className="text-base font-mono font-black text-white mt-1">
            {formatDuration(analytics.avg_hold_min)}
          </div>
          <div className="text-[10px] font-mono text-slate-500">
            W: {formatDuration(analytics.avg_win_hold_min)} • L: {formatDuration(analytics.avg_loss_hold_min)}
          </div>
        </div>

        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
          <div className="text-[10px] text-slate-400 flex items-center justify-between">
            <span>Gross P/L & Beban Fee</span>
            <Coins className="w-3 h-3 text-amber-400" />
          </div>
          <div className="text-xs font-mono font-bold mt-1.5">
            <span className="text-emerald-400">+${analytics.gross_profit.toFixed(1)}</span>
            <span className="text-slate-600 mx-1">/</span>
            <span className="text-rose-400">-${analytics.gross_loss.toFixed(1)}</span>
          </div>
          <div className="text-[10px] font-mono text-amber-300 mt-0.5">
            Fee ${kpi.total_fees.toFixed(2)} ({analytics.fee_to_capital_pct}% modal)
          </div>
        </div>
      </div>

      {/* 3. Equity Curve + Underwater Drawdown & Best/Worst Trade Highlights */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 bg-[#12161f] border border-[#253044] rounded-xl p-4">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center space-x-2">
              <TrendingUp className="w-4 h-4 text-emerald-400" />
              <h4 className="text-xs font-bold uppercase tracking-wider text-white">
                Kurva Pertumbuhan Modal (Equity Curve) & Drawdown
              </h4>
            </div>
            <span className="text-[10px] font-mono text-slate-400">Arahkan kursor untuk detail per trade</span>
          </div>
          <EquityDrawdownChart points={analytics.equity_curve} initialBalance={bot.initial_balance} />
        </div>

        {/* Right Stack: Best/Worst Trade + Daily PnL Bars */}
        <div className="space-y-4">
          {/* Best & Worst Trade */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-2.5">
            <h4 className="text-xs font-bold uppercase tracking-wider text-white flex items-center space-x-1.5">
              <Award className="w-4 h-4 text-amber-400" />
              <span>Rekor Trade Ekstrem</span>
            </h4>
            <div className="grid grid-cols-1 gap-2">
              <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30">
                <div className="flex items-center justify-between text-[10px] font-mono text-emerald-300">
                  <span>🏆 BEST TRADE</span>
                  <span>{analytics.best_trade ? analytics.best_trade.closed_at_str : '-'}</span>
                </div>
                {analytics.best_trade ? (
                  <div className="flex items-baseline justify-between mt-1 font-mono">
                    <span className="text-xs font-bold text-white">
                      {analytics.best_trade.symbol} {analytics.best_trade.side}
                    </span>
                    <span className="text-sm font-black text-emerald-400">
                      +${analytics.best_trade.pnl.toFixed(2)} ({analytics.best_trade.roe_pct >= 0 ? '+' : ''}
                      {analytics.best_trade.roe_pct.toFixed(1)}%)
                    </span>
                  </div>
                ) : (
                  <div className="text-xs text-slate-500 mt-1">Belum ada data</div>
                )}
              </div>

              <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30">
                <div className="flex items-center justify-between text-[10px] font-mono text-rose-300">
                  <span>💥 WORST TRADE</span>
                  <span>{analytics.worst_trade ? analytics.worst_trade.closed_at_str : '-'}</span>
                </div>
                {analytics.worst_trade ? (
                  <div className="flex items-baseline justify-between mt-1 font-mono">
                    <span className="text-xs font-bold text-white">
                      {analytics.worst_trade.symbol} {analytics.worst_trade.side}
                    </span>
                    <span className="text-sm font-black text-rose-400">
                      {analytics.worst_trade.pnl >= 0 ? '+' : ''}${analytics.worst_trade.pnl.toFixed(2)} (
                      {analytics.worst_trade.roe_pct.toFixed(1)}%)
                    </span>
                  </div>
                ) : (
                  <div className="text-xs text-slate-500 mt-1">Belum ada data</div>
                )}
              </div>
            </div>
          </div>

          {/* Daily PnL Breakdown */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
            <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-2.5 flex items-center space-x-1.5">
              <BarChart3 className="w-4 h-4 text-sky-400" />
              <span>Net PnL Harian</span>
            </h4>
            {analytics.daily_pnl.length === 0 ? (
              <div className="text-xs text-slate-500 py-4 text-center">Belum ada riwayat harian.</div>
            ) : (
              <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                {analytics.daily_pnl.slice(-10).reverse().map((d) => {
                  const pct = Math.min(100, (Math.abs(d.net_pnl) / maxDailyAbs) * 100)
                  const pos = d.net_pnl >= 0
                  return (
                    <div key={d.date} className="text-[11px] font-mono">
                      <div className="flex items-center justify-between mb-0.5">
                        <span className="text-slate-400">
                          {d.date} <span className="text-slate-500">({d.trades}t • {d.win_rate_pct.toFixed(0)}%W)</span>
                        </span>
                        <span className={pos ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                          {pos ? '+' : ''}${d.net_pnl.toFixed(2)}
                        </span>
                      </div>
                      <div className="w-full h-1.5 bg-slate-900 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${pos ? 'bg-emerald-500' : 'bg-rose-500'}`}
                          style={{ width: `${Math.max(4, pct)}%` }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 4. LONG vs SHORT + Per-Pair Performance */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* LONG vs SHORT */}
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-3">
          <h4 className="text-xs font-bold uppercase tracking-wider text-white flex items-center space-x-1.5">
            <Layers className="w-4 h-4 text-violet-400" />
            <span>Performa Arah: LONG vs SHORT</span>
          </h4>

          {[
            { label: 'LONG (Beli)', data: dirLong, color: 'emerald', Icon: ArrowUpRight },
            { label: 'SHORT (Jual)', data: dirShort, color: 'rose', Icon: ArrowDownRight }
          ].map(({ label, data, color, Icon }) => (
            <div key={label} className="p-3 rounded-lg bg-[#0d1118] border border-slate-800 space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center space-x-1.5">
                  <Icon className={`w-4 h-4 ${color === 'emerald' ? 'text-emerald-400' : 'text-rose-400'}`} />
                  <span className="text-xs font-bold text-white">{label}</span>
                </div>
                <span
                  className={`font-mono text-xs font-black ${
                    data.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {data.net_pnl >= 0 ? '+' : ''}${data.net_pnl.toFixed(2)}
                </span>
              </div>
              <div className="w-full h-2 bg-slate-900 rounded-full overflow-hidden">
                <div
                  className={`h-full ${color === 'emerald' ? 'bg-emerald-500' : 'bg-rose-500'}`}
                  style={{ width: `${Math.min(100, data.win_rate_pct)}%` }}
                />
              </div>
              <div className="grid grid-cols-4 gap-1 text-[10px] font-mono text-slate-400">
                <div>
                  Trade: <span className="text-white">{data.trades}</span>
                </div>
                <div>
                  WR: <span className="text-sky-300">{data.win_rate_pct.toFixed(1)}%</span>
                </div>
                <div>
                  PF: <span className="text-amber-300">{data.profit_factor.toFixed(2)}</span>
                </div>
                <div>
                  Avg:{' '}
                  <span className={data.avg_pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                    {data.avg_pnl >= 0 ? '+' : ''}${data.avg_pnl.toFixed(1)}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Per-Pair Breakdown */}
        <div className="lg:col-span-2 bg-[#12161f] border border-[#253044] rounded-xl p-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-white flex items-center space-x-1.5">
              <Coins className="w-4 h-4 text-amber-400" />
              <span>Breakdown Performa Per Koin / Pair</span>
            </h4>
            <span className="text-[10px] font-mono text-slate-400">Klik pair untuk buka chart</span>
          </div>

          {analytics.symbol_stats.length === 0 ? (
            <div className="text-xs text-slate-500 py-8 text-center">Belum ada data trade per pair.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono text-left">
                <thead className="bg-[#161c28] text-[10px] uppercase text-slate-400">
                  <tr>
                    <th className="px-2.5 py-2">Pair</th>
                    <th className="px-2.5 py-2 text-right">Trade</th>
                    <th className="px-2.5 py-2 text-right">Win Rate</th>
                    <th className="px-2.5 py-2 text-right">PF</th>
                    <th className="px-2.5 py-2 text-right">Fee</th>
                    <th className="px-2.5 py-2 text-right">Net PnL</th>
                    <th className="px-2.5 py-2 w-32">Kontribusi</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {analytics.symbol_stats.map((s) => {
                    const pos = s.net_pnl >= 0
                    const barW = Math.max(5, Math.min(100, (Math.abs(s.net_pnl) / maxSymAbs) * 100))
                    return (
                      <tr key={s.symbol} className="hover:bg-[#182030]/60">
                        <td className="px-2.5 py-2">
                          <button
                            type="button"
                            onClick={() => onSelectSymbol(s.symbol)}
                            className="font-bold text-white hover:text-sky-300 cursor-pointer"
                          >
                            {s.symbol}
                          </button>
                        </td>
                        <td className="px-2.5 py-2 text-right text-slate-300">
                          {s.trades} <span className="text-slate-500">({s.wins}W/{s.losses}L)</span>
                        </td>
                        <td className="px-2.5 py-2 text-right text-sky-300">{s.win_rate_pct.toFixed(1)}%</td>
                        <td className="px-2.5 py-2 text-right text-amber-300">{s.profit_factor.toFixed(2)}</td>
                        <td className="px-2.5 py-2 text-right text-slate-400">-${s.fees.toFixed(2)}</td>
                        <td className={`px-2.5 py-2 text-right font-bold ${pos ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {pos ? '+' : ''}${s.net_pnl.toFixed(2)}
                        </td>
                        <td className="px-2.5 py-2">
                          <div className="w-full h-2 bg-slate-900 rounded-full overflow-hidden">
                            <div
                              className={`h-full rounded-full ${pos ? 'bg-emerald-500' : 'bg-rose-500'}`}
                              style={{ width: `${barW}%` }}
                            />
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* 5. Exit Reason Analysis & Market Session Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Exit Reasons */}
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
          <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-3 flex items-center space-x-1.5">
            <PieChart className="w-4 h-4 text-cyan-400" />
            <span>Distribusi Alasan Exit (TP / Trailing / BE+ / SL)</span>
          </h4>
          {analytics.exit_reason_stats.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center">Belum ada histori exit.</div>
          ) : (
            <div className="space-y-2">
              {analytics.exit_reason_stats.map((e) => {
                const pos = e.net_pnl >= 0
                return (
                  <div key={e.reason} className="p-2.5 rounded-lg bg-[#0d1118] border border-slate-800/80">
                    <div className="flex items-center justify-between text-xs mb-1">
                      <span className="font-semibold text-white">
                        {e.reason}{' '}
                        <span className="font-mono text-[10px] text-slate-400">
                          ({e.count}x • {e.share_pct.toFixed(1)}%)
                        </span>
                      </span>
                      <span className={`font-mono font-bold ${pos ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {pos ? '+' : ''}${e.net_pnl.toFixed(2)}
                      </span>
                    </div>
                    <div className="w-full h-1.5 bg-slate-900 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${pos ? 'bg-emerald-500' : 'bg-rose-500'}`}
                        style={{ width: `${Math.max(4, e.share_pct)}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Market Session Heatmap */}
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
          <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-3 flex items-center space-x-1.5">
            <Globe2 className="w-4 h-4 text-emerald-400" />
            <span>Performa Berdasarkan Sesi Market (WIB / UTC)</span>
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {analytics.session_stats.map((s) => {
              const pos = s.net_pnl >= 0
              return (
                <div
                  key={s.session}
                  className={`p-3 rounded-lg border ${
                    s.trades === 0
                      ? 'bg-[#0d1118] border-slate-800'
                      : pos
                      ? 'bg-emerald-500/8 border-emerald-500/30'
                      : 'bg-rose-500/8 border-rose-500/30'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-white">{s.session}</span>
                    <span className="text-[9px] font-mono text-slate-400">{s.utc_range}</span>
                  </div>
                  <div className="flex items-baseline justify-between mt-2 font-mono">
                    <span className="text-[11px] text-slate-300">
                      {s.trades} trade • WR {s.win_rate_pct.toFixed(0)}%
                    </span>
                    <span
                      className={`text-sm font-black ${
                        s.trades === 0 ? 'text-slate-500' : pos ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {pos ? '+' : ''}${s.net_pnl.toFixed(2)}
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}

type CompareMetric = 'roi_pct' | 'health_score' | 'profit_factor' | 'win_rate_pct' | 'expectancy' | 'max_drawdown_pct'
type FilterMode = 'all' | 'profit' | 'loss' | 'active' | 'traded'

/** Top-Level Arena Analytics Dashboard (22-Bot Comparison + Instant Per-Bot Deep Dive) */
export const ArenaGlobalAnalyticsDashboard: React.FC<ArenaGlobalAnalyticsProps> = ({
  data,
  selectedBotId,
  onSelectBotId,
  onSelectSymbol,
  onOpenBotControl
}) => {
  const [compareMetric, setCompareMetric] = useState<CompareMetric>('roi_pct')
  const [filterMode, setFilterMode] = useState<FilterMode>('all')
  const [sortBy, setSortBy] = useState<CompareMetric | 'total_trades'>('roi_pct')
  const [sortDesc, setSortDesc] = useState<boolean>(true)

  const rows = data.leaderboard || []

  const aggregate = useMemo(() => {
    const totalInit = rows.reduce((acc, r) => acc + r.initial_balance, 0)
    const totalEq = rows.reduce((acc, r) => acc + r.equity, 0)
    const totalNet = rows.reduce((acc, r) => acc + r.net_pnl, 0)
    const totalTrades = rows.reduce((acc, r) => acc + r.total_trades, 0)
    const totalFees = rows.reduce((acc, r) => acc + (r.total_fees || 0), 0)
    const profitableBots = rows.filter((r) => r.roi_pct > 0).length
    const losingBots = rows.filter((r) => r.roi_pct < 0).length
    const activeBots = rows.filter((r) => r.enabled).length
    const tradedRows = rows.filter((r) => r.total_trades > 0)
    const avgWr =
      tradedRows.length > 0
        ? tradedRows.reduce((acc, r) => acc + r.win_rate_pct, 0) / tradedRows.length
        : 0
    const bestQuant = [...rows].sort((a, b) => (b.health_score || 0) - (a.health_score || 0))[0] || null
    const combinedRoi = totalInit > 0 ? ((totalEq - totalInit) / totalInit) * 100 : 0
    return {
      totalInit,
      totalEq,
      totalNet,
      totalTrades,
      totalFees,
      profitableBots,
      losingBots,
      activeBots,
      avgWr,
      bestQuant,
      combinedRoi
    }
  }, [rows])

  const filteredAndSorted = useMemo(() => {
    let list = [...rows]
    if (filterMode === 'profit') list = list.filter((r) => r.roi_pct > 0)
    else if (filterMode === 'loss') list = list.filter((r) => r.roi_pct < 0)
    else if (filterMode === 'active') list = list.filter((r) => r.enabled)
    else if (filterMode === 'traded') list = list.filter((r) => r.total_trades > 0)

    const getVal = (r: ArenaLeaderboardRow, k: CompareMetric | 'total_trades'): number => {
      switch (k) {
        case 'roi_pct':
          return r.roi_pct
        case 'health_score':
          return r.health_score || 0
        case 'profit_factor':
          return r.profit_factor
        case 'win_rate_pct':
          return r.win_rate_pct
        case 'expectancy':
          return r.expectancy || 0
        case 'max_drawdown_pct':
          return r.max_drawdown_pct
        case 'total_trades':
          return r.total_trades
      }
    }

    list.sort((a, b) => {
      const diff = getVal(b, sortBy) - getVal(a, sortBy)
      return sortDesc ? diff : -diff
    })
    return list
  }, [rows, filterMode, sortBy, sortDesc])

  const selectedBot = selectedBotId ? data.bots?.[selectedBotId] || null : null
  const currentIdx = selectedBotId ? rows.findIndex((r) => r.id === selectedBotId) : -1

  const handleCycleBot = (delta: number) => {
    if (rows.length === 0) return
    const next = currentIdx === -1 ? 0 : (currentIdx + delta + rows.length) % rows.length
    onSelectBotId(rows[next].id)
  }

  const toggleSort = (col: CompareMetric | 'total_trades') => {
    if (sortBy === col) setSortDesc((prev) => !prev)
    else {
      setSortBy(col)
      setSortDesc(true)
    }
  }

  const getMetricValue = (r: ArenaLeaderboardRow, m: CompareMetric): number => {
    switch (m) {
      case 'roi_pct':
        return r.roi_pct
      case 'health_score':
        return r.health_score || 0
      case 'profit_factor':
        return Math.min(r.profit_factor, 5)
      case 'win_rate_pct':
        return r.win_rate_pct
      case 'expectancy':
        return r.expectancy || 0
      case 'max_drawdown_pct':
        return r.max_drawdown_pct
    }
  }

  const formatMetricValue = (r: ArenaLeaderboardRow, m: CompareMetric): string => {
    switch (m) {
      case 'roi_pct':
        return `${r.roi_pct >= 0 ? '+' : ''}${r.roi_pct.toFixed(2)}%`
      case 'health_score':
        return `${r.health_score || 0}/100 (${r.grade || 'N/A'})`
      case 'profit_factor':
        return r.profit_factor.toFixed(2)
      case 'win_rate_pct':
        return `${r.win_rate_pct.toFixed(1)}%`
      case 'expectancy':
        return `${(r.expectancy || 0) >= 0 ? '+' : ''}$${(r.expectancy || 0).toFixed(2)}`
      case 'max_drawdown_pct':
        return `-${r.max_drawdown_pct.toFixed(1)}%`
    }
  }

  const barRows = useMemo(() => {
    return [...rows].sort((a, b) => getMetricValue(b, compareMetric) - getMetricValue(a, compareMetric))
  }, [rows, compareMetric])

  const maxBarAbs = Math.max(1, ...barRows.map((r) => Math.abs(getMetricValue(r, compareMetric))))

  return (
    <div className="space-y-4">
      {/* Top Selector Bar: Global Overview vs Per-Bot Microscope */}
      <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center flex-wrap gap-2">
          <button
            type="button"
            onClick={() => onSelectBotId(null)}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold border cursor-pointer transition-all ${
              !selectedBot
                ? 'bg-sky-500/20 text-sky-200 border-sky-400/50'
                : 'bg-[#0d1118] text-slate-400 border-slate-800 hover:text-white'
            }`}
          >
            🌐 Ringkasan Komparasi ({rows.length} Bot)
          </button>

          <div className="flex items-center space-x-1">
            <span className="text-[11px] text-slate-400 ml-1">Inspeksi Detail Bot:</span>
            <select
              value={selectedBotId || ''}
              onChange={(e) => onSelectBotId(e.target.value || null)}
              className="bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white font-semibold cursor-pointer"
            >
              <option value="">-- Pilih Bot untuk Analisis Mendalam --</option>
              {rows.map((r) => (
                <option key={r.id} value={r.id}>
                  #{r.rank} {r.name} ({r.roi_pct >= 0 ? '+' : ''}
                  {r.roi_pct.toFixed(1)}% | Grade {r.grade || 'N/A'})
                </option>
              ))}
            </select>
            {selectedBot && (
              <>
                <button
                  type="button"
                  onClick={() => handleCycleBot(-1)}
                  title="Bot Sebelumnya"
                  className="p-1.5 rounded-lg bg-[#0d1118] hover:bg-slate-800 border border-slate-700 text-slate-300 cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => handleCycleBot(1)}
                  title="Bot Berikutnya"
                  className="p-1.5 rounded-lg bg-[#0d1118] hover:bg-slate-800 border border-slate-700 text-slate-300 cursor-pointer"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
        </div>

        <div className="text-[11px] font-mono text-slate-400">
          {selectedBot
            ? `Mode Inspeksi Mendalam • #${currentIdx + 1} dari ${rows.length} Bot`
            : `Aggregate Arena • ${aggregate.activeBots}/${rows.length} Bot Aktif`}
        </div>
      </div>

      {/* Mode A: Per-Bot Deep Dive */}
      {selectedBot ? (
        <BotDetailAnalyticsView
          bot={selectedBot}
          onSelectSymbol={onSelectSymbol}
          onOpenBotControl={onOpenBotControl}
        />
      ) : (
        /* Mode B: Global 22-Bot Comparison & Quant Matrix */
        <div className="space-y-4">
          {/* Aggregate Portfolio KPI Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-2.5">
            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
              <div className="text-[10px] text-slate-400">Total Equity Arena</div>
              <div className="text-base font-mono font-black text-white mt-0.5">
                ${aggregate.totalEq.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              <div
                className={`text-[10px] font-mono font-bold ${
                  aggregate.combinedRoi >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {aggregate.combinedRoi >= 0 ? '+' : ''}
                {aggregate.combinedRoi.toFixed(2)}% dari ${aggregate.totalInit.toFixed(0)}
              </div>
            </div>

            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
              <div className="text-[10px] text-slate-400">Total Realized Net PnL</div>
              <div
                className={`text-base font-mono font-black mt-0.5 ${
                  aggregate.totalNet >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {aggregate.totalNet >= 0 ? '+' : ''}${aggregate.totalNet.toFixed(2)}
              </div>
              <div className="text-[10px] font-mono text-slate-500">{aggregate.totalTrades} total closed trade</div>
            </div>

            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
              <div className="text-[10px] text-slate-400">Rasio Bot Profit / Rugi</div>
              <div className="text-base font-mono font-black mt-0.5">
                <span className="text-emerald-400">{aggregate.profitableBots}</span>
                <span className="text-slate-600 mx-1">/</span>
                <span className="text-rose-400">{aggregate.losingBots}</span>
              </div>
              <div className="text-[10px] font-mono text-slate-500">
                {rows.length - aggregate.profitableBots - aggregate.losingBots} bot netral / baru
              </div>
            </div>

            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
              <div className="text-[10px] text-slate-400">Rata-rata Win Rate</div>
              <div className="text-base font-mono font-black text-sky-300 mt-0.5">
                {aggregate.avgWr.toFixed(1)}%
              </div>
              <div className="text-[10px] font-mono text-slate-500">Dari bot yg sudah trade</div>
            </div>

            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
              <div className="text-[10px] text-slate-400">Total Biaya Fee Binance</div>
              <div className="text-base font-mono font-black text-amber-300 mt-0.5">
                ${aggregate.totalFees.toFixed(2)}
              </div>
              <div className="text-[10px] font-mono text-slate-500">Akumulasi semua bot</div>
            </div>

            <div
              onClick={() => aggregate.bestQuant && onSelectBotId(aggregate.bestQuant.id)}
              className="bg-gradient-to-br from-amber-500/15 to-transparent bg-[#12161f] border border-amber-500/40 rounded-xl p-3 cursor-pointer hover:brightness-110"
            >
              <div className="text-[10px] text-amber-300 flex items-center space-x-1">
                <Trophy className="w-3 h-3" />
                <span>Skor Quant Tertinggi</span>
              </div>
              <div className="text-xs font-bold text-white truncate mt-1">
                {aggregate.bestQuant ? aggregate.bestQuant.name : '-'}
              </div>
              <div className="text-[10px] font-mono text-amber-200">
                {aggregate.bestQuant
                  ? `Grade ${aggregate.bestQuant.grade || 'N/A'} (${aggregate.bestQuant.health_score || 0}/100)`
                  : '-'}
              </div>
            </div>
          </div>

          {/* Visual 22-Bot Metric Comparison Bar Chart */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div className="flex items-center space-x-2">
                <BarChart3 className="w-4 h-4 text-sky-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-white">
                  Grafik Komparasi Performa Semua Bot (Klik Bot untuk Analisis Detail)
                </h3>
              </div>
              <div className="flex items-center flex-wrap gap-1">
                {(
                  [
                    ['roi_pct', 'ROI %'],
                    ['health_score', 'Quant Score'],
                    ['profit_factor', 'Profit Factor'],
                    ['win_rate_pct', 'Win Rate %'],
                    ['expectancy', 'Expectancy $'],
                    ['max_drawdown_pct', 'Max DD %']
                  ] as [CompareMetric, string][]
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setCompareMetric(key)}
                    className={`px-2 py-1 rounded text-[10px] font-bold border cursor-pointer ${
                      compareMetric === key
                        ? 'bg-sky-500/20 text-sky-200 border-sky-400/50'
                        : 'bg-[#0d1118] text-slate-400 border-slate-800 hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2">
              {barRows.map((r) => {
                const val = getMetricValue(r, compareMetric)
                const widthPct = Math.max(3, Math.min(100, (Math.abs(val) / maxBarAbs) * 100))
                const isBad =
                  compareMetric === 'max_drawdown_pct'
                    ? val >= 15
                    : compareMetric === 'roi_pct' || compareMetric === 'expectancy'
                    ? val < 0
                    : compareMetric === 'profit_factor'
                    ? val < 1
                    : val < 45
                return (
                  <div
                    key={r.id}
                    onClick={() => onSelectBotId(r.id)}
                    className="group cursor-pointer p-1.5 rounded-lg hover:bg-[#172030] transition-colors"
                  >
                    <div className="flex items-center justify-between text-[11px] mb-1">
                      <div className="flex items-center space-x-2 min-w-0">
                        <span className="font-mono text-[10px] text-amber-300 font-bold w-6">#{r.rank}</span>
                        <span className="font-semibold text-slate-200 group-hover:text-white truncate">
                          {r.name}
                        </span>
                        <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 shrink-0">
                          {r.grade || 'N/A'}
                        </span>
                      </div>
                      <span
                        className={`font-mono font-bold shrink-0 ml-2 ${
                          isBad ? 'text-rose-400' : 'text-emerald-400'
                        }`}
                      >
                        {formatMetricValue(r, compareMetric)}
                      </span>
                    </div>
                    <div className="w-full h-1.5 bg-slate-900 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${
                          compareMetric === 'max_drawdown_pct'
                            ? 'bg-rose-500'
                            : isBad
                            ? 'bg-rose-500/85'
                            : 'bg-emerald-500'
                        }`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Sortable & Filterable Quant Matrix Table */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#253044] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2">
                <Filter className="w-4 h-4 text-amber-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-white">
                  Matriks Analisis Quant Semua Bot ({filteredAndSorted.length})
                </h3>
              </div>
              <div className="flex items-center flex-wrap gap-1">
                {(
                  [
                    ['all', 'Semua'],
                    ['profit', 'Profit (+)'],
                    ['loss', 'Rugi (-)'],
                    ['traded', 'Sudah Trade'],
                    ['active', 'Running']
                  ] as [FilterMode, string][]
                ).map(([fKey, fLabel]) => (
                  <button
                    key={fKey}
                    type="button"
                    onClick={() => setFilterMode(fKey)}
                    className={`px-2.5 py-1 rounded text-[10px] font-bold border cursor-pointer ${
                      filterMode === fKey
                        ? 'bg-amber-500/20 text-amber-200 border-amber-400/50'
                        : 'bg-[#0d1118] text-slate-400 border-slate-800 hover:text-white'
                    }`}
                  >
                    {fLabel}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono text-left">
                <thead className="bg-[#161c28] text-[10px] uppercase text-slate-400 border-b border-[#253044]">
                  <tr>
                    <th className="px-3 py-2.5">Bot</th>
                    <th
                      onClick={() => toggleSort('health_score')}
                      className="px-3 py-2.5 text-center cursor-pointer hover:text-white"
                    >
                      Grade {sortBy === 'health_score' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th
                      onClick={() => toggleSort('roi_pct')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      ROI % {sortBy === 'roi_pct' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th
                      onClick={() => toggleSort('expectancy')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      Expectancy {sortBy === 'expectancy' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th
                      onClick={() => toggleSort('win_rate_pct')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      Win Rate {sortBy === 'win_rate_pct' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th
                      onClick={() => toggleSort('profit_factor')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      PF {sortBy === 'profit_factor' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th className="px-3 py-2.5 text-right">Sharpe</th>
                    <th
                      onClick={() => toggleSort('max_drawdown_pct')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      Max DD {sortBy === 'max_drawdown_pct' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th
                      onClick={() => toggleSort('total_trades')}
                      className="px-3 py-2.5 text-right cursor-pointer hover:text-white"
                    >
                      Trades {sortBy === 'total_trades' ? (sortDesc ? '↓' : '↑') : ''}
                    </th>
                    <th className="px-3 py-2.5 text-right">Avg Hold</th>
                    <th className="px-3 py-2.5 text-right">Aksi</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {filteredAndSorted.map((r) => {
                    const gSt = getGradeStyle(r.grade || 'N/A')
                    const exp = r.expectancy || 0
                    return (
                      <tr key={r.id} className="hover:bg-[#182030]/70 transition-colors">
                        <td className="px-3 py-2.5">
                          <div className="font-sans font-bold text-white">{r.name}</div>
                          <div className="text-[10px] text-slate-400">
                            #{r.rank} • {r.badge} • {r.enabled ? 'RUN' : 'OFF'}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-center">
                          <span className={`px-2 py-0.5 rounded border font-black ${gSt.bg} ${gSt.border} ${gSt.text}`}>
                            {r.grade || 'N/A'} <span className="text-[9px] font-normal">({r.health_score || 0})</span>
                          </span>
                        </td>
                        <td
                          className={`px-3 py-2.5 text-right font-bold ${
                            r.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }`}
                        >
                          {r.roi_pct >= 0 ? '+' : ''}
                          {r.roi_pct.toFixed(2)}%
                        </td>
                        <td className={`px-3 py-2.5 text-right font-bold ${exp >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                          {exp >= 0 ? '+' : ''}${exp.toFixed(2)}
                        </td>
                        <td className="px-3 py-2.5 text-right text-sky-300">{r.win_rate_pct.toFixed(1)}%</td>
                        <td className="px-3 py-2.5 text-right text-amber-300">{r.profit_factor.toFixed(2)}</td>
                        <td className="px-3 py-2.5 text-right text-slate-300">{(r.sharpe_ratio || 0).toFixed(2)}</td>
                        <td className="px-3 py-2.5 text-right text-rose-300">-{r.max_drawdown_pct.toFixed(1)}%</td>
                        <td className="px-3 py-2.5 text-right text-slate-200">
                          {r.total_trades} <span className="text-slate-500">({r.open_trades} open)</span>
                        </td>
                        <td className="px-3 py-2.5 text-right text-slate-400">{formatDuration(r.avg_hold_min || 0)}</td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap space-x-1.5">
                          <button
                            type="button"
                            onClick={() => onSelectBotId(r.id)}
                            className="px-2 py-1 rounded bg-violet-500/20 hover:bg-violet-500/35 border border-violet-400/45 text-violet-200 text-[10px] font-sans font-bold cursor-pointer"
                          >
                            📊 Analisis
                          </button>
                          <button
                            type="button"
                            onClick={() => onOpenBotControl(r.id)}
                            className="px-2 py-1 rounded bg-sky-600/20 hover:bg-sky-600/35 border border-sky-500/40 text-sky-300 text-[10px] font-sans font-bold cursor-pointer"
                          >
                            Kontrol →
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

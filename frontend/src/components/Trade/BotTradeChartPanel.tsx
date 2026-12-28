import React, { useEffect, useMemo, useRef, useState } from 'react'
import { createChart, ColorType, CrosshairMode, LineStyle, SeriesMarker, Time } from 'lightweight-charts'
import { Activity, Clock, RefreshCw, TrendingDown, TrendingUp } from 'lucide-react'
import {
  ArenaBacktestTrade,
  ArenaBotDetail,
  ArenaTradeCandle,
  fetchArenaBotTradeCandles
} from '../../services/api'

export interface BotReplayTradeItem {
  id: string
  source: 'OPEN' | 'LIVE' | 'BACKTEST'
  symbol: string
  side: 'LONG' | 'SHORT'
  timeframe: string
  entry_price: number
  exit_price?: number
  stop_loss: number
  take_profit: number
  opened_at: number
  closed_at?: number
  opened_at_str?: string
  closed_at_str?: string
  pnl: number
  roe_pct: number
  fee?: number
  close_reason?: string
  reason?: string
  partial_tp_done?: boolean
}

interface BotTradeChartPanelProps {
  bot: ArenaBotDetail
  backtestTrades?: ArenaBacktestTrade[]
  initialSelectedTradeId?: string | null
}

function fmtPrice(p?: number): string {
  if (!p || !Number.isFinite(p)) return '-'
  if (p >= 1000) return p.toFixed(2)
  if (p >= 10) return p.toFixed(3)
  if (p >= 1) return p.toFixed(4)
  return p.toFixed(5)
}

function nearestBarTime(candles: ArenaTradeCandle[], targetSec: number): number | null {
  if (!candles.length || !targetSec) return null
  let best = candles[0].time
  let bestDiff = Math.abs(candles[0].time - targetSec)
  for (let i = 1; i < candles.length; i++) {
    const d = Math.abs(candles[i].time - targetSec)
    if (d < bestDiff) {
      bestDiff = d
      best = candles[i].time
    }
  }
  return best
}

function parseEpochFallback(ts?: number, dateStr?: string): number {
  if (ts && ts > 1600000000) return Math.floor(ts)
  if (dateStr) {
    const parsed = Date.parse(dateStr.replace(' ', 'T') + (dateStr.includes('Z') ? '' : 'Z'))
    if (Number.isFinite(parsed) && parsed > 0) return Math.floor(parsed / 1000)
  }
  return Math.floor(Date.now() / 1000)
}

export const BotTradeChartPanel: React.FC<BotTradeChartPanelProps> = ({
  bot,
  backtestTrades = [],
  initialSelectedTradeId
}) => {
  const [sourceFilter, setSourceFilter] = useState<'ALL' | 'OPEN' | 'LIVE' | 'BACKTEST'>('ALL')
  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedTradeId || null)
  const [candles, setCandles] = useState<ArenaTradeCandle[]>([])
  const [loading, setLoading] = useState(false)
  const [errMsg, setErrMsg] = useState<string | null>(null)

  const chartWrapRef = useRef<HTMLDivElement | null>(null)

  // Strictly scoped ONLY to this selected bot's trades (positions + live journal + its own backtest trades)
  const allBotTrades = useMemo<BotReplayTradeItem[]>(() => {
    const items: BotReplayTradeItem[] = []
    for (const p of bot.positions || []) {
      items.push({
        id: `open_${p.id}`,
        source: 'OPEN',
        symbol: p.symbol,
        side: p.side,
        timeframe: p.timeframe || bot.config.timeframe || '15m',
        entry_price: p.entry_price,
        stop_loss: p.stop_loss,
        take_profit: p.take_profit,
        opened_at: parseEpochFallback(p.opened_at, p.opened_at_str),
        opened_at_str: p.opened_at_str,
        pnl: p.unrealized_pnl || 0,
        roe_pct: p.roe_pct || 0,
        reason: p.reason,
        partial_tp_done: p.partial_tp_done
      })
    }
    for (const j of bot.journal || []) {
      const closedTs = parseEpochFallback(j.closed_at, j.closed_at_str)
      const openedTs = parseEpochFallback(j.opened_at, j.opened_at_str) || closedTs
      items.push({
        id: `live_${j.id}`,
        source: 'LIVE',
        symbol: j.symbol,
        side: j.side,
        timeframe: j.timeframe || bot.config.timeframe || '15m',
        entry_price: j.entry_price,
        exit_price: j.close_price,
        stop_loss: j.stop_loss,
        take_profit: j.take_profit,
        opened_at: openedTs,
        closed_at: closedTs,
        opened_at_str: j.opened_at_str,
        closed_at_str: j.closed_at_str,
        pnl: j.realized_pnl,
        roe_pct: j.roe_pct,
        fee: j.fee,
        close_reason: j.close_reason,
        reason: j.reason || j.close_reason
      })
    }
    for (const bt of backtestTrades || []) {
      items.push({
        id: `bt_${bt.id}`,
        source: 'BACKTEST',
        symbol: bt.symbol,
        side: bt.side,
        timeframe: bt.timeframe || bot.config.timeframe || '15m',
        entry_price: bt.entry_price,
        exit_price: bt.exit_price,
        stop_loss: bt.stop_loss,
        take_profit: bt.take_profit,
        opened_at: bt.opened_at,
        closed_at: bt.closed_at,
        opened_at_str: bt.opened_at_str,
        closed_at_str: bt.closed_at_str,
        pnl: bt.realized_pnl,
        roe_pct: bt.roe_pct,
        fee: bt.fee,
        close_reason: bt.close_reason,
        reason: bt.reason,
        partial_tp_done: bt.partial_tp_done
      })
    }
    return items
  }, [bot, backtestTrades])

  const filteredTrades = useMemo(() => {
    if (sourceFilter === 'ALL') return allBotTrades
    return allBotTrades.filter((t) => t.source === sourceFilter)
  }, [allBotTrades, sourceFilter])

  useEffect(() => {
    if (initialSelectedTradeId) {
      setSelectedId(initialSelectedTradeId)
      return
    }
    if (!selectedId || !allBotTrades.some((t) => t.id === selectedId)) {
      setSelectedId(allBotTrades[0]?.id || null)
    }
  }, [initialSelectedTradeId, allBotTrades, selectedId])

  const activeTrade = useMemo(
    () => allBotTrades.find((t) => t.id === selectedId) || filteredTrades[0] || null,
    [allBotTrades, filteredTrades, selectedId]
  )

  useEffect(() => {
    if (!activeTrade) {
      setCandles([])
      return
    }
    let cancelled = false
    setLoading(true)
    setErrMsg(null)
    fetchArenaBotTradeCandles(
      bot.id,
      activeTrade.symbol,
      activeTrade.timeframe,
      activeTrade.opened_at,
      activeTrade.closed_at
    )
      .then((res) => {
        if (cancelled) return
        if (res.success && res.candles?.length) {
          setCandles(res.candles)
        } else {
          setCandles([])
          setErrMsg(res.message || 'Data candlestick untuk rentang trade ini tidak tersedia.')
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setCandles([])
          setErrMsg(String(e))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [bot.id, activeTrade?.id])

  // Render isolated lightweight-charts instance strictly inside this panel
  useEffect(() => {
    const container = chartWrapRef.current
    if (!container || !candles.length || !activeTrade) return

    container.innerHTML = ''
    const chart = createChart(container, {
      width: container.clientWidth,
      height: 410,
      layout: {
        background: { type: ColorType.Solid, color: '#0b0f17' },
        textColor: '#94a3b8',
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
        fontSize: 11
      },
      grid: {
        vertLines: { color: '#161e2e' },
        horzLines: { color: '#161e2e' }
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: '#253044' },
      timeScale: { borderColor: '#253044', timeVisible: true, secondsVisible: false }
    })

    const series = chart.addCandlestickSeries({
      upColor: '#10b981',
      downColor: '#f43f5e',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#f43f5e'
    })

    series.setData(
      candles.map((c) => ({
        time: c.time as Time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close
      }))
    )

    // Price Lines: Entry, SL, TP, and Exit (if closed)
    series.createPriceLine({
      price: activeTrade.entry_price,
      color: '#38bdf8',
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: `ENTRY ${activeTrade.side}`
    })
    series.createPriceLine({
      price: activeTrade.stop_loss,
      color: '#f43f5e',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      axisLabelVisible: true,
      title: 'SL'
    })
    series.createPriceLine({
      price: activeTrade.take_profit,
      color: '#10b981',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      axisLabelVisible: true,
      title: 'TP'
    })
    if (activeTrade.exit_price && activeTrade.exit_price > 0) {
      series.createPriceLine({
        price: activeTrade.exit_price,
        color: activeTrade.pnl >= 0 ? '#34d399' : '#fb7185',
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: `EXIT (${activeTrade.pnl >= 0 ? '+' : ''}$${activeTrade.pnl.toFixed(2)})`
      })
    }

    // Markers for Entry & Exit
    const markers: SeriesMarker<Time>[] = []
    const entryBarT = nearestBarTime(candles, activeTrade.opened_at)
    if (entryBarT) {
      const isLong = activeTrade.side === 'LONG'
      markers.push({
        time: entryBarT as Time,
        position: isLong ? 'belowBar' : 'aboveBar',
        color: '#38bdf8',
        shape: isLong ? 'arrowUp' : 'arrowDown',
        text: `${activeTrade.side} @ ${fmtPrice(activeTrade.entry_price)}`
      })
    }
    if (activeTrade.closed_at && activeTrade.exit_price) {
      const exitBarT = nearestBarTime(candles, activeTrade.closed_at)
      if (exitBarT) {
        const isWin = activeTrade.pnl >= 0
        markers.push({
          time: exitBarT as Time,
          position: activeTrade.side === 'LONG' ? 'aboveBar' : 'belowBar',
          color: isWin ? '#10b981' : '#f43f5e',
          shape: 'circle',
          text: `${activeTrade.close_reason ? activeTrade.close_reason.slice(0, 16) : 'EXIT'} (${isWin ? '+' : ''}$${activeTrade.pnl.toFixed(2)})`
        })
      }
    }
    markers.sort((a, b) => Number(a.time) - Number(b.time))
    series.setMarkers(markers)
    chart.timeScale().fitContent()

    const handleResize = () => {
      if (chartWrapRef.current) {
        chart.applyOptions({ width: chartWrapRef.current.clientWidth })
      }
    }
    window.addEventListener('resize', handleResize)
    return () => {
      window.removeEventListener('resize', handleResize)
      chart.remove()
    }
  }, [candles, activeTrade])

  const openCount = allBotTrades.filter((t) => t.source === 'OPEN').length
  const liveCount = allBotTrades.filter((t) => t.source === 'LIVE').length
  const btCount = allBotTrades.filter((t) => t.source === 'BACKTEST').length

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
      {/* Left: Strictly this bot's trade list */}
      <div className="xl:col-span-4 bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden flex flex-col max-h-[560px]">
        <div className="px-3.5 py-2.5 border-b border-[#253044] bg-[#161c28]">
          <div className="text-xs font-bold text-white uppercase tracking-wider flex items-center justify-between">
            <span>Riwayat Khusus {bot.badge}</span>
            <span className="text-[10px] font-mono text-slate-400">{filteredTrades.length} Trade</span>
          </div>
          <div className="flex flex-wrap gap-1 mt-2 text-[10px] font-mono">
            {(
              [
                ['ALL', `Semua (${allBotTrades.length})`],
                ['OPEN', `Aktif (${openCount})`],
                ['LIVE', `Jurnal (${liveCount})`],
                ...(btCount > 0 ? [['BACKTEST', `Backtest (${btCount})`]] : [])
              ] as Array<['ALL' | 'OPEN' | 'LIVE' | 'BACKTEST', string]>
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setSourceFilter(k)}
                className={`px-2 py-0.5 rounded border cursor-pointer ${
                  sourceFilter === k
                    ? 'bg-sky-500/20 border-sky-400/60 text-sky-200 font-bold'
                    : 'bg-[#0e131c] border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="divide-y divide-slate-800/70 overflow-y-auto flex-1">
          {filteredTrades.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              Bot <strong>{bot.name}</strong> belum memiliki posisi atau riwayat trade untuk ditampilkan.
            </div>
          ) : (
            filteredTrades.map((t) => {
              const isSelected = activeTrade?.id === t.id
              const isWin = t.pnl >= 0
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setSelectedId(t.id)}
                  className={`w-full text-left px-3.5 py-2.5 transition-colors cursor-pointer ${
                    isSelected ? 'bg-sky-500/15 border-l-2 border-sky-400' : 'hover:bg-[#171e2b]'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center space-x-1.5">
                      <span className="text-xs font-mono font-bold text-white">{t.symbol}</span>
                      <span
                        className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded ${
                          t.side === 'LONG'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-rose-500/20 text-rose-300'
                        }`}
                      >
                        {t.side}
                      </span>
                      <span
                        className={`text-[9px] font-mono px-1.5 py-0.5 rounded border ${
                          t.source === 'OPEN'
                            ? 'bg-sky-500/15 text-sky-300 border-sky-500/40'
                            : t.source === 'BACKTEST'
                              ? 'bg-violet-500/15 text-violet-300 border-violet-500/40'
                              : 'bg-slate-800 text-slate-300 border-slate-700'
                        }`}
                      >
                        {t.source}
                      </span>
                    </div>
                    <span className={`text-xs font-mono font-bold ${isWin ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {isWin ? '+' : ''}${t.pnl.toFixed(2)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[10px] font-mono text-slate-400 mt-1">
                    <span>{t.closed_at_str || t.opened_at_str || '-'}</span>
                    <span className="truncate max-w-[140px]">{t.close_reason || 'Posisi Berjalan'}</span>
                  </div>
                </button>
              )
            })
          )}
        </div>
      </div>

      {/* Right: Isolated Dedicated Candlestick Chart */}
      <div className="xl:col-span-8 bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden flex flex-col">
        {activeTrade ? (
          <>
            <div className="px-4 py-3 border-b border-[#253044] bg-[#161c28] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2">
                {activeTrade.side === 'LONG' ? (
                  <TrendingUp className="w-4 h-4 text-emerald-400" />
                ) : (
                  <TrendingDown className="w-4 h-4 text-rose-400" />
                )}
                <span className="text-sm font-mono font-black text-white">
                  {activeTrade.symbol} • TF {activeTrade.timeframe}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-sky-300">
                  Khusus {bot.name}
                </span>
              </div>
              <div className="flex items-center space-x-3 text-[11px] font-mono">
                <span className="text-sky-300">Entry: ${fmtPrice(activeTrade.entry_price)}</span>
                <span className="text-rose-400">SL: ${fmtPrice(activeTrade.stop_loss)}</span>
                <span className="text-emerald-400">TP: ${fmtPrice(activeTrade.take_profit)}</span>
                {activeTrade.exit_price && (
                  <span className={activeTrade.pnl >= 0 ? 'text-emerald-300 font-bold' : 'text-rose-300 font-bold'}>
                    Exit: ${fmtPrice(activeTrade.exit_price)}
                  </span>
                )}
              </div>
            </div>

            <div className="relative min-h-[410px] bg-[#0b0f17]">
              {loading && (
                <div className="absolute inset-0 z-10 flex items-center justify-center bg-[#0b0f17]/80 text-xs font-mono text-sky-300 space-x-2">
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>Memuat candle historis {activeTrade.symbol}...</span>
                </div>
              )}
              {!loading && errMsg && (
                <div className="h-[410px] flex flex-col items-center justify-center text-xs text-slate-400 px-6 text-center">
                  <Activity className="w-6 h-6 text-slate-600 mb-2" />
                  <span>{errMsg}</span>
                </div>
              )}
              <div ref={chartWrapRef} className="w-full h-[410px]" />
            </div>

            {/* Trade Audit Footer */}
            <div className="px-4 py-3 border-t border-[#253044] bg-[#10151f] flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <div className="flex items-center space-x-3 font-mono">
                <span className={`font-black ${activeTrade.pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                  PnL: {activeTrade.pnl >= 0 ? '+' : ''}${activeTrade.pnl.toFixed(2)} ({activeTrade.roe_pct >= 0 ? '+' : ''}{activeTrade.roe_pct.toFixed(1)}%)
                </span>
                {activeTrade.fee !== undefined && <span className="text-slate-400">Fee: ${activeTrade.fee.toFixed(2)}</span>}
                {activeTrade.closed_at && activeTrade.opened_at && (
                  <span className="inline-flex items-center space-x-1 text-slate-400">
                    <Clock className="w-3 h-3" />
                    <span>{Math.max(1, Math.round((activeTrade.closed_at - activeTrade.opened_at) / 60))}m</span>
                  </span>
                )}
              </div>
              <div className="text-slate-400 text-[11px] truncate max-w-xl" title={activeTrade.reason}>
                <strong className="text-slate-300">Alasan:</strong> {activeTrade.reason || activeTrade.close_reason || '-'}
              </div>
            </div>
          </>
        ) : (
          <div className="h-[480px] flex flex-col items-center justify-center text-xs text-slate-500">
            <Activity className="w-8 h-8 text-slate-700 mb-2" />
            <span>Pilih salah satu riwayat trade milik {bot.name} di sebelah kiri untuk membuka chart replay.</span>
          </div>
        )}
      </div>
    </div>
  )
}

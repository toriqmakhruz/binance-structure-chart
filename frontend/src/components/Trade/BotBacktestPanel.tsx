import React, { useState } from 'react'
import { Activity, AlertTriangle, Calendar, FlaskConical, LineChart, Play, RefreshCw } from 'lucide-react'
import {
  ArenaBacktestResponse,
  ArenaBacktestTrade,
  ArenaBotDetail,
  ArenaEquityPoint,
  runArenaBotBacktest
} from '../../services/api'

interface BotBacktestPanelProps {
  bot: ArenaBotDetail
  result: ArenaBacktestResponse | null
  onResult: (res: ArenaBacktestResponse) => void
  onReplayTrade: (trade: ArenaBacktestTrade) => void
}

const MiniEquitySvg: React.FC<{ points: ArenaEquityPoint[]; initialBalance: number }> = ({
  points,
  initialBalance
}) => {
  if (!points || points.length < 2) {
    return (
      <div className="h-44 flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">
        Tidak ada cukup trade untuk menggambar kurva equity.
      </div>
    )
  }
  const W = 720
  const H = 175
  const padL = 48
  const padR = 14
  const padT = 14
  const padB = 22
  const eqs = points.map((p) => p.equity)
  const minEq = Math.min(initialBalance, ...eqs)
  const maxEq = Math.max(initialBalance, ...eqs)
  const span = Math.max(1, maxEq - minEq)
  const xAt = (i: number) => padL + (i / Math.max(1, points.length - 1)) * (W - padL - padR)
  const yAt = (v: number) => padT + (1 - (v - minEq) / span) * (H - padT - padB)

  const lineD = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(p.equity).toFixed(1)}`).join(' ')
  const areaD = `${lineD} L ${xAt(points.length - 1).toFixed(1)} ${(H - padB).toFixed(1)} L ${xAt(0).toFixed(1)} ${(H - padB).toFixed(1)} Z`
  const isUp = points[points.length - 1].equity >= initialBalance
  const stroke = isUp ? '#10b981' : '#f43f5e'
  const baseLineY = yAt(initialBalance)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-44 bg-[#0b0f17] rounded-xl border border-[#222d40]">
      <line x1={padL} y1={baseLineY} x2={W - padR} y2={baseLineY} stroke="#475569" strokeDasharray="4 4" strokeWidth="1" />
      <text x={4} y={padT + 8} fill="#94a3b8" fontSize="10" fontFamily="monospace">${maxEq.toFixed(0)}</text>
      <text x={4} y={H - padB} fill="#94a3b8" fontSize="10" fontFamily="monospace">${minEq.toFixed(0)}</text>
      <path d={areaD} fill={stroke} fillOpacity="0.12" />
      <path d={lineD} fill="none" stroke={stroke} strokeWidth="2.2" />
      <text x={padL} y={H - 5} fill="#64748b" fontSize="9" fontFamily="monospace">{points[0].time_str}</text>
      <text x={W - padR - 62} y={H - 5} fill="#64748b" fontSize="9" fontFamily="monospace">{points[points.length - 1].time_str}</text>
    </svg>
  )
}

export const BotBacktestPanel: React.FC<BotBacktestPanelProps> = ({
  bot,
  result,
  onResult,
  onReplayTrade
}) => {
  const [days, setDays] = useState<number>(90)
  const [symbol, setSymbol] = useState<string>('ALL')
  const [capital, setCapital] = useState<string>('500')
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleRun = async () => {
    if (running) return
    setRunning(true)
    setError(null)
    try {
      const cap = Math.max(50, Number(capital) || 500)
      const res = await runArenaBotBacktest(bot.id, days, cap, symbol)
      if (!res.success) {
        setError(res.message || 'Backtest gagal dijalankan.')
      } else {
        onResult(res)
      }
    } catch (e: any) {
      setError(e?.message || 'Gagal menghubungi server backtest.')
    } finally {
      setRunning(false)
    }
  }

  const s = result?.summary

  return (
    <div className="space-y-4">
      {/* Control Bar */}
      <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 flex flex-col lg:flex-row lg:items-end justify-between gap-3">
        <div>
          <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-amber-300">
            <FlaskConical className="w-4 h-4" />
            <span>Historical Walk-Forward Backtest — {bot.name}</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">
            Uji strategi persis milik <strong>{bot.badge}</strong> (TF {bot.config.timeframe}, fee, slippage, Auto-BE &amp; Partial TP) pada data historis Binance 1–12 bulan (hingga 1 Tahun penuh). Tidak mengubah saldo atau posisi live Arena.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Periode Uji</label>
            <div className="flex items-center space-x-1">
              {[
                { d: 30, lbl: '30 Hari' },
                { d: 90, lbl: '3 Bulan' },
                { d: 180, lbl: '6 Bulan' },
                { d: 365, lbl: '1 Tahun' }
              ].map((opt) => (
                <button
                  key={opt.d}
                  type="button"
                  onClick={() => setDays(opt.d)}
                  className={`px-2.5 py-1.5 rounded-lg text-[11px] font-mono font-bold border cursor-pointer ${
                    days === opt.d
                      ? 'bg-amber-500/20 border-amber-400/60 text-amber-200'
                      : 'bg-[#0d1118] border-slate-700 text-slate-400 hover:text-white'
                  }`}
                >
                  {opt.lbl}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Koin</label>
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-white outline-none"
            >
              <option value="ALL">Watchlist ({Math.min(5, bot.config.watchlist.length)} Koin)</option>
              {bot.config.watchlist.map((sym) => (
                <option key={sym} value={sym}>{sym}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono text-slate-400 mb-1">Modal ($)</label>
            <input
              type="number"
              min={50}
              max={100000}
              value={capital}
              onChange={(e) => setCapital(e.target.value)}
              className="w-20 bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-white outline-none"
            />
          </div>

          <button
            type="button"
            onClick={handleRun}
            disabled={running}
            className="flex items-center space-x-1.5 px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
          >
            {running ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            <span>{running ? 'Menghitung...' : 'Jalankan Backtest'}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-500/50 text-rose-200 text-xs flex items-center space-x-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {running && (
        <div className="bg-[#12161f] border border-[#253044] rounded-xl p-8 text-center text-xs font-mono text-amber-300 space-y-2">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto" />
          <div>Menarik candle historis Binance ({days} hari) &amp; mensimulasikan {bot.name} bar-per-bar...</div>
          <div className="text-[11px] text-slate-500">
            {days >= 365
              ? 'Uji 1 Tahun penuh (35.000+ candle per koin) pertama kali butuh ~1–3 menit; setelah tersimpan di disk cache jauh lebih cepat.'
              : 'Proses pertama kali butuh sekitar 10–60 detik (setelah itu tersimpan di disk cache VPS).'}
          </div>
        </div>
      )}

      {!running && result && s && (
        <>
          {/* Meta & Honesty Notes */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-400 bg-[#10151f] border border-[#222d40] rounded-lg px-3.5 py-2">
            <div className="flex items-center space-x-2">
              <Calendar className="w-3.5 h-3.5 text-sky-400" />
              <span>
                Periode Aktual: <strong className="text-white">{result.start_date}</strong> s/d{' '}
                <strong className="text-white">{result.end_date}</strong> ({result.actual_days_tested} hari •{' '}
                {result.bars_evaluated?.toLocaleString()} bar)
              </span>
            </div>
            <span>Koin: {result.symbols_tested?.join(', ')} • Selesai {result.elapsed_sec}s</span>
          </div>

          {result.simulation_notes && result.simulation_notes.length > 0 && (
            <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px] space-y-1">
              {result.simulation_notes.map((n, i) => (
                <div key={i}>ℹ️ {n}</div>
              ))}
            </div>
          )}

          {/* KPI Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2.5 font-mono">
            {[
              { lbl: 'Final Equity', val: `$${s.final_equity.toFixed(2)}`, cls: 'text-white' },
              {
                lbl: 'ROI %',
                val: `${s.roi_pct >= 0 ? '+' : ''}${s.roi_pct.toFixed(2)}%`,
                cls: s.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
              },
              {
                lbl: 'Net PnL',
                val: `${s.net_pnl >= 0 ? '+' : ''}$${s.net_pnl.toFixed(2)}`,
                cls: s.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
              },
              { lbl: 'Win Rate', val: `${s.win_rate_pct.toFixed(1)}% (${s.total_trades})`, cls: 'text-sky-300' },
              { lbl: 'Profit Factor', val: s.profit_factor.toFixed(2), cls: s.profit_factor >= 1.3 ? 'text-emerald-400' : 'text-amber-300' },
              { lbl: 'Max DD', val: `-${s.max_drawdown_pct.toFixed(1)}%`, cls: 'text-rose-400' },
              { lbl: 'Sharpe / RR', val: `${s.sharpe_ratio.toFixed(2)} / ${s.realized_rr.toFixed(2)}`, cls: 'text-violet-300' },
              { lbl: 'Total Fee', val: `$${s.total_fees.toFixed(2)}`, cls: 'text-slate-300' }
            ].map((c) => (
              <div key={c.lbl} className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
                <div className="text-[10px] text-slate-400 uppercase">{c.lbl}</div>
                <div className={`text-sm font-black mt-0.5 ${c.cls}`}>{c.val}</div>
              </div>
            ))}
          </div>

          {/* Equity Curve + Monthly Breakdown */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div className="xl:col-span-7 bg-[#12161f] border border-[#253044] rounded-xl p-4">
              <div className="text-xs font-bold text-white uppercase tracking-wider mb-2.5 flex items-center justify-between">
                <span>Kurva Equity Historis</span>
                <span className="text-[10px] font-mono text-slate-400">
                  Max Win Streak {s.max_win_streak}x • Max Loss Streak {s.max_loss_streak}x
                </span>
              </div>
              <MiniEquitySvg points={result.equity_curve || []} initialBalance={s.initial_balance} />

              {/* LONG vs SHORT strip */}
              {result.direction_stats && (
                <div className="grid grid-cols-2 gap-2.5 mt-3 font-mono text-[11px]">
                  {(['LONG', 'SHORT'] as const).map((side) => {
                    const d = result.direction_stats?.[side]
                    if (!d) return null
                    return (
                      <div key={side} className="bg-[#0e131c] border border-slate-800 rounded-lg p-2.5 flex items-center justify-between">
                        <div>
                          <span className={`font-black ${side === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>{side}</span>
                          <span className="text-slate-400 ml-2">{d.trades}t • WR {d.win_rate_pct}% • PF {d.profit_factor}</span>
                        </div>
                        <span className={`font-bold ${d.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {d.net_pnl >= 0 ? '+' : ''}${d.net_pnl.toFixed(2)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>

            {/* Monthly & Symbol Breakdown */}
            <div className="xl:col-span-5 bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-3">
              <div>
                <div className="text-xs font-bold text-white uppercase tracking-wider mb-2">Performa Per Bulan (Uji Rezim)</div>
                <div className="space-y-1.5 font-mono text-[11px]">
                  {(result.monthly_breakdown || []).map((m) => (
                    <div key={m.month} className="flex items-center justify-between bg-[#0e131c] border border-slate-800 rounded-lg px-2.5 py-1.5">
                      <span className="text-slate-300 font-bold">{m.month}</span>
                      <span className="text-slate-400">{m.trades} trade • WR {m.win_rate_pct}%</span>
                      <span className={`font-bold ${m.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {m.net_pnl >= 0 ? '+' : ''}${m.net_pnl.toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-xs font-bold text-white uppercase tracking-wider mb-2">Breakdown Koin</div>
                <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                  {(result.symbol_breakdown || []).map((sb) => (
                    <div key={sb.symbol} className="bg-[#0e131c] border border-slate-800 rounded-lg px-2.5 py-1">
                      <span className="text-white font-bold">{sb.symbol}</span>{' '}
                      <span className="text-slate-400">({sb.trades}t)</span>{' '}
                      <span className={sb.net_pnl >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                        {sb.net_pnl >= 0 ? '+' : ''}${sb.net_pnl.toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Backtest Trade History Table with 1-Click Replay into Bot's Own Chart */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 border-b border-[#253044] bg-[#161c28] flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-white">
                Riwayat Trade Backtest ({result.trades?.length || 0} Terakhir)
              </span>
              <span className="text-[10px] font-mono text-sky-300">Klik "Chart" untuk replay di panel chart khusus bot ini</span>
            </div>
            <div className="overflow-x-auto max-h-80 overflow-y-auto">
              <table className="w-full text-xs text-left font-mono">
                <thead className="bg-[#10151f] text-[10px] text-slate-400 uppercase sticky top-0">
                  <tr>
                    <th className="px-3 py-2">Tutup (UTC)</th>
                    <th className="px-3 py-2">Koin</th>
                    <th className="px-3 py-2 text-right">Entry → Exit</th>
                    <th className="px-3 py-2 text-right">Net PnL</th>
                    <th className="px-3 py-2">Alasan Exit</th>
                    <th className="px-3 py-2 text-right">Replay</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {(result.trades || []).map((t) => (
                    <tr key={t.id} className="hover:bg-[#182030]/60">
                      <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{t.closed_at_str}</td>
                      <td className="px-3 py-2">
                        <span className="font-bold text-white">{t.symbol}</span>{' '}
                        <span className={`text-[10px] font-bold ${t.side === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {t.side}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right text-slate-300 whitespace-nowrap">
                        ${t.entry_price} → ${t.exit_price}
                      </td>
                      <td className={`px-3 py-2 text-right font-bold whitespace-nowrap ${t.realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {t.realized_pnl >= 0 ? '+' : ''}${t.realized_pnl.toFixed(2)}
                      </td>
                      <td className="px-3 py-2 text-slate-400 text-[11px]">{t.close_reason}</td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => onReplayTrade(t)}
                          className="inline-flex items-center space-x-1 px-2 py-0.5 rounded bg-sky-500/20 hover:bg-sky-500/35 border border-sky-400/45 text-sky-200 text-[10px] font-sans font-bold cursor-pointer"
                        >
                          <LineChart className="w-3 h-3" />
                          <span>Chart</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {!running && !result && !error && (
        <div className="bg-[#12161f] border border-dashed border-[#253044] rounded-xl p-10 text-center text-xs text-slate-400">
          <Activity className="w-7 h-7 text-amber-400/60 mx-auto mb-2" />
          <div>Pilih periode <strong>30 Hari / 3 Bulan / 6 Bulan</strong> di atas lalu klik <strong>Jalankan Backtest</strong> untuk melihat ketahanan bot ini melewati berbagai rezim market.</div>
        </div>
      )}
    </div>
  )
}

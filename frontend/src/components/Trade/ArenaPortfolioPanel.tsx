import React, { useEffect, useState } from 'react'
import { AlertTriangle, Check, GitCompareArrows, Layers, Play, RefreshCw, ShieldCheck } from 'lucide-react'
import {
  ArenaEquityPoint,
  ArenaOverviewResponse,
  ArenaPortfolioSimResponse,
  simulateArenaPortfolio
} from '../../services/api'

interface ArenaPortfolioPanelProps {
  data: ArenaOverviewResponse
}

const PortfolioEquitySvg: React.FC<{ points: ArenaEquityPoint[]; initialCapital: number }> = ({
  points,
  initialCapital
}) => {
  if (!points || points.length < 2) {
    return (
      <div className="h-44 flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">
        Belum cukup riwayat trade gabungan untuk menggambar kurva portofolio.
      </div>
    )
  }
  const W = 720
  const H = 180
  const padL = 50
  const padR = 14
  const padT = 14
  const padB = 22
  const eqs = points.map((p) => p.equity)
  const minEq = Math.min(initialCapital, ...eqs)
  const maxEq = Math.max(initialCapital, ...eqs)
  const span = Math.max(1, maxEq - minEq)
  const xAt = (i: number) => padL + (i / Math.max(1, points.length - 1)) * (W - padL - padR)
  const yAt = (v: number) => padT + (1 - (v - minEq) / span) * (H - padT - padB)
  const lineD = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(p.equity).toFixed(1)}`).join(' ')
  const areaD = `${lineD} L ${xAt(points.length - 1).toFixed(1)} ${(H - padB).toFixed(1)} L ${xAt(0).toFixed(1)} ${(H - padB).toFixed(1)} Z`
  const isUp = points[points.length - 1].equity >= initialCapital
  const color = isUp ? '#10b981' : '#f43f5e'
  const baseY = yAt(initialCapital)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-44 bg-[#0b0f17] rounded-xl border border-[#222d40]">
      <line x1={padL} y1={baseY} x2={W - padR} y2={baseY} stroke="#475569" strokeDasharray="4 4" strokeWidth="1" />
      <text x={4} y={padT + 8} fill="#94a3b8" fontSize="10" fontFamily="monospace">${maxEq.toFixed(0)}</text>
      <text x={4} y={H - padB} fill="#94a3b8" fontSize="10" fontFamily="monospace">${minEq.toFixed(0)}</text>
      <path d={areaD} fill={color} fillOpacity="0.14" />
      <path d={lineD} fill="none" stroke={color} strokeWidth="2.4" />
      <text x={padL} y={H - 5} fill="#64748b" fontSize="9" fontFamily="monospace">{points[0].time_str}</text>
      <text x={W - padR - 66} y={H - 5} fill="#64748b" fontSize="9" fontFamily="monospace">{points[points.length - 1].time_str}</text>
    </svg>
  )
}

function corrCellClass(corr: number, isDiag: boolean): string {
  if (isDiag) return 'bg-slate-800/80 text-slate-400'
  if (corr >= 0.7) return 'bg-rose-500/30 text-rose-200 border-rose-500/50'
  if (corr >= 0.45) return 'bg-amber-500/20 text-amber-200 border-amber-500/40'
  if (corr <= -0.15) return 'bg-emerald-500/25 text-emerald-200 border-emerald-500/45'
  return 'bg-sky-500/15 text-sky-200 border-sky-500/30'
}

export const ArenaPortfolioPanel: React.FC<ArenaPortfolioPanelProps> = ({ data }) => {
  const rows = data.leaderboard || []
  const defaultTopIds = rows
    .filter((r) => r.total_trades >= 3 && r.roi_pct > 0)
    .slice(0, 4)
    .map((r) => r.id)

  const [selectedIds, setSelectedIds] = useState<string[]>(
    defaultTopIds.length >= 2 ? defaultTopIds : rows.slice(0, 4).map((r) => r.id)
  )
  const [totalCapital, setTotalCapital] = useState<string>('500')
  const [allocMode, setAllocMode] = useState<'equal' | 'health_weighted'>('health_weighted')
  const [symbolLock, setSymbolLock] = useState<boolean>(true)
  const [sim, setSim] = useState<ArenaPortfolioSimResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const runSim = async (ids = selectedIds, cap = totalCapital, mode = allocMode, lock = symbolLock) => {
    if (ids.length < 2) {
      setErr('Pilih minimal 2 bot untuk disimulasikan.')
      return
    }
    setLoading(true)
    setErr(null)
    try {
      const res = await simulateArenaPortfolio(ids, Math.max(50, Number(cap) || 500), mode, lock)
      if (!res.success) {
        setErr(res.message || 'Gagal menjalankan simulasi portofolio.')
      } else {
        setSim(res)
      }
    } catch (e: any) {
      setErr(e?.message || 'Error jaringan saat simulasi.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (selectedIds.length >= 2 && !sim) {
      runSim()
    }
  }, [])

  const toggleBot = (id: string) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 8) return prev
      return [...prev, id]
    })
  }

  const applyPreset = (preset: 'top4' | 'diversified' | 'top5') => {
    let next: string[] = []
    if (preset === 'top4') {
      next = rows.slice(0, 4).map((r) => r.id)
    } else if (preset === 'diversified') {
      // Pick distinct strategy families (avoid pairing rsi_master + rsi_range_shift together)
      const preferred = ['rsi_master', 'omega_quant', 'ensemble_committee', 'pair_catchup', 'smc_master']
      next = preferred.filter((id) => rows.some((r) => r.id === id)).slice(0, 4)
    } else {
      next = rows.filter((r) => r.roi_pct > 0).slice(0, 5).map((r) => r.id)
    }
    if (next.length >= 2) {
      setSelectedIds(next)
      runSim(next, totalCapital, allocMode, symbolLock)
    }
  }

  const s = sim?.summary

  return (
    <div className="space-y-4">
      {/* Configuration & Bot Selection */}
      <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2">
          <div>
            <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-sky-300">
              <GitCompareArrows className="w-4 h-4" />
              <span>Portfolio Correlation Matrix &amp; Gabungan Equity Simulator</span>
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Centang 2–8 bot favorit untuk mengukur <strong>korelasi &amp; overlap sinyal antar bot</strong> serta melihat simulasi kurva equity &amp; drawdown gabungan dari riwayat live Arena.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
            <button
              type="button"
              onClick={() => applyPreset('diversified')}
              className="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 font-bold cursor-pointer"
            >
              ✨ Top 4 Terdiversifikasi
            </button>
            <button
              type="button"
              onClick={() => applyPreset('top4')}
              className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-bold cursor-pointer"
            >
              🏆 Top 4 Klasemen
            </button>
            <button
              type="button"
              onClick={() => applyPreset('top5')}
              className="px-2.5 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 font-bold cursor-pointer"
            >
              📈 Top 5 Hijau
            </button>
          </div>
        </div>

        {/* Bot Selector Chips */}
        <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto p-2 rounded-lg bg-[#0c1018] border border-slate-800/80">
          {rows.map((r) => {
            const picked = selectedIds.includes(r.id)
            return (
              <button
                key={r.id}
                type="button"
                onClick={() => toggleBot(r.id)}
                className={`inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono border cursor-pointer transition-all ${
                  picked
                    ? 'bg-sky-500/20 border-sky-400/60 text-white font-bold'
                    : 'bg-[#131926] border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                {picked && <Check className="w-3 h-3 text-sky-300" />}
                <span>#{r.rank} {r.badge}</span>
                <span className={r.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                  {r.roi_pct >= 0 ? '+' : ''}{r.roi_pct.toFixed(1)}%
                </span>
              </button>
            )
          })}
        </div>

        {/* Simulation Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-3 text-xs font-mono">
            <label className="flex items-center space-x-2 text-slate-300">
              <span className="text-slate-400">Total Modal ($):</span>
              <input
                type="number"
                min={50}
                max={1000000}
                value={totalCapital}
                onChange={(e) => setTotalCapital(e.target.value)}
                className="w-24 bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1 text-white outline-none"
              />
            </label>

            <div className="flex items-center space-x-1">
              <button
                type="button"
                onClick={() => setAllocMode('equal')}
                className={`px-2.5 py-1 rounded-lg border text-[11px] cursor-pointer ${
                  allocMode === 'equal'
                    ? 'bg-sky-500/20 border-sky-400/60 text-sky-200 font-bold'
                    : 'bg-[#0d1118] border-slate-700 text-slate-400'
                }`}
              >
                Bagi Rata
              </button>
              <button
                type="button"
                onClick={() => setAllocMode('health_weighted')}
                className={`px-2.5 py-1 rounded-lg border text-[11px] cursor-pointer ${
                  allocMode === 'health_weighted'
                    ? 'bg-emerald-500/20 border-emerald-400/60 text-emerald-200 font-bold'
                    : 'bg-[#0d1118] border-slate-700 text-slate-400'
                }`}
              >
                Bobot Health (PF/DD)
              </button>
            </div>

            <label className="flex items-center space-x-1.5 cursor-pointer text-[11px] text-slate-300">
              <input
                type="checkbox"
                checked={symbolLock}
                onChange={(e) => setSymbolLock(e.target.checked)}
                className="accent-emerald-500"
              />
              <span>Simulasi Symbol Lock (1 Koin = 1 Bot)</span>
            </label>
          </div>

          <button
            type="button"
            onClick={() => runSim()}
            disabled={loading || selectedIds.length < 2}
            className="flex items-center space-x-1.5 px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
          >
            {loading ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            <span>Simulasikan ({selectedIds.length} Bot)</span>
          </button>
        </div>
      </div>

      {err && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-500/50 text-rose-200 text-xs">{err}</div>
      )}

      {sim && s && (
        <>
          {/* High-Overlap Warnings */}
          {sim.overlap_warnings && sim.overlap_warnings.length > 0 ? (
            <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/40 text-amber-200 text-xs space-y-1">
              <div className="font-bold flex items-center space-x-1.5 text-amber-300">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>Peringatan Overlap Tinggi Antar Bot Terpilih ({sim.overlap_warnings.length} Pasangan):</span>
              </div>
              {sim.overlap_warnings.map((w, i) => (
                <div key={i} className="text-[11px] pl-5">• {w.message}</div>
              ))}
            </div>
          ) : (
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-emerald-200 text-xs flex items-center space-x-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>
                Kombinasi bot terdiversifikasi baik! Rata-rata korelasi antar bot hanya <strong>{s.avg_correlation.toFixed(2)}</strong> (tidak ada pasangan overlap ekstrem).
              </span>
            </div>
          )}

          {/* Combined Portfolio KPI Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-7 gap-2.5 font-mono">
            {[
              { lbl: 'Equity Gabungan', val: `$${s.final_equity.toFixed(2)}`, cls: 'text-white' },
              {
                lbl: 'ROI Gabungan',
                val: `${s.combined_roi_pct >= 0 ? '+' : ''}${s.combined_roi_pct.toFixed(2)}%`,
                cls: s.combined_roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
              },
              { lbl: 'Max DD Gabungan', val: `-${s.combined_max_dd_pct.toFixed(1)}%`, cls: 'text-rose-400' },
              {
                lbl: 'Efek Diversifikasi',
                val: `${s.dd_reduction_pct >= 0 ? '-' : '+'}${Math.abs(s.dd_reduction_pct).toFixed(1)}% DD`,
                cls: s.dd_reduction_pct >= 0 ? 'text-emerald-400' : 'text-amber-300'
              },
              { lbl: 'PF Gabungan', val: s.combined_profit_factor.toFixed(2), cls: 'text-amber-300' },
              { lbl: 'WR / Trades', val: `${s.combined_win_rate_pct.toFixed(0)}% (${s.total_trades})`, cls: 'text-sky-300' },
              { lbl: 'Avg Korelasi', val: s.avg_correlation.toFixed(2), cls: s.avg_correlation <= 0.4 ? 'text-emerald-400' : 'text-amber-300' }
            ].map((k) => (
              <div key={k.lbl} className="bg-[#12161f] border border-[#253044] rounded-xl p-3">
                <div className="text-[10px] text-slate-400 uppercase">{k.lbl}</div>
                <div className={`text-sm font-black mt-0.5 ${k.cls}`}>{k.val}</div>
              </div>
            ))}
          </div>

          {/* Combined Equity Curve + Allocation Table */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div className="xl:col-span-6 bg-[#12161f] border border-[#253044] rounded-xl p-4">
              <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wider text-white mb-2.5">
                <span>Kurva Equity Gabungan Portofolio</span>
                {sim.prevent_symbol_collision && (
                  <span className="text-[10px] font-mono text-sky-300">
                    Symbol Lock memblokir {sim.skipped_collisions} bentrok koin
                  </span>
                )}
              </div>
              <PortfolioEquitySvg points={sim.equity_curve || []} initialCapital={s.initial_capital} />
              <div className="text-[11px] font-mono text-slate-400 mt-2 flex justify-between">
                <span>Rata-rata DD Individu: -{s.avg_individual_dd_pct.toFixed(1)}%</span>
                <span>Sharpe Gabungan: {s.combined_sharpe.toFixed(2)} • Total Fee: ${s.total_fees.toFixed(2)}</span>
              </div>
            </div>

            <div className="xl:col-span-6 bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
              <div className="px-4 py-2.5 border-b border-[#253044] bg-[#161c28] text-xs font-bold uppercase tracking-wider text-white flex items-center space-x-1.5">
                <Layers className="w-3.5 h-3.5 text-emerald-400" />
                <span>Alokasi Modal Virtual &amp; Kontribusi Profit</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left font-mono">
                  <thead className="bg-[#10151f] text-[10px] text-slate-400 uppercase">
                    <tr>
                      <th className="px-3 py-2">Bot</th>
                      <th className="px-3 py-2 text-right">Jatah Modal</th>
                      <th className="px-3 py-2 text-right">PF / DD</th>
                      <th className="px-3 py-2 text-right">Kontribusi</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {(sim.allocations || []).map((a) => (
                      <tr key={a.bot_id} className="hover:bg-[#171e2b]">
                        <td className="px-3 py-2">
                          <div className="font-sans font-bold text-white">{a.name}</div>
                          <div className="text-[10px] text-slate-400">{a.badge} • {a.trades_used} trade dipakai</div>
                        </td>
                        <td className="px-3 py-2 text-right text-sky-300 font-bold">
                          ${a.allocated_usd.toFixed(2)} <span className="text-slate-500">({a.weight_pct}%)</span>
                        </td>
                        <td className="px-3 py-2 text-right text-slate-300">
                          {a.standalone_pf.toFixed(2)} / <span className="text-rose-300">-{a.standalone_dd_pct.toFixed(1)}%</span>
                        </td>
                        <td className={`px-3 py-2 text-right font-bold ${a.contribution_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {a.contribution_pnl >= 0 ? '+' : ''}${a.contribution_pnl.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Correlation & Overlap Heatmap Matrix */}
          <div className="bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 border-b border-[#253044] bg-[#161c28] flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-white">
                Matriks Korelasi Return &amp; Overlap Sinyal Antar Bot
              </span>
              <span className="text-[10px] font-mono text-slate-400">
                Format sel: Korelasi (-1..+1) / Overlap Sinyal (±30m) • Merah = Terlalu Mirip
              </span>
            </div>
            <div className="overflow-x-auto p-3">
              <table className="w-full text-[11px] font-mono border-separate border-spacing-1">
                <thead>
                  <tr>
                    <th className="p-2 text-left text-slate-400">Bot</th>
                    {(sim.correlation_matrix || []).map((row) => (
                      <th key={row.bot_id} className="p-2 text-center text-slate-300 whitespace-nowrap">
                        {row.badge}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(sim.correlation_matrix || []).map((row) => (
                    <tr key={row.bot_id}>
                      <td className="p-2 font-bold text-white whitespace-nowrap">{row.badge}</td>
                      {row.cells.map((cell) => {
                        const isDiag = cell.bot_id === row.bot_id
                        return (
                          <td
                            key={cell.bot_id}
                            className={`p-2 text-center rounded-lg border border-transparent ${corrCellClass(cell.correlation, isDiag)}`}
                            title={`${row.badge} vs ${cell.bot_id}: Korelasi ${cell.correlation}, Overlap Sinyal ${cell.overlap_pct}%`}
                          >
                            {isDiag ? (
                              <span>—</span>
                            ) : (
                              <div>
                                <div className="font-black">{cell.correlation >= 0 ? '+' : ''}{cell.correlation.toFixed(2)}</div>
                                <div className="text-[9px] opacity-80">{cell.overlap_pct.toFixed(0)}% ovlp</div>
                              </div>
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

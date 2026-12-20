import React, { useState, useEffect, useCallback } from 'react'
import {
  Bot,
  X,
  Power,
  ShieldAlert,
  Play,
  RefreshCw,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Sliders,
  Activity,
  RotateCcw,
  BookOpen,
  Trash2
} from 'lucide-react'
import {
  AutoBotConfig,
  AutoBotStatusResponse,
  AutoBotJournalResponse,
  fetchAutoBotStatus,
  updateAutoBotConfig,
  scanAutoBotNow,
  approveAutoBotSignal,
  skipAutoBotSignal,
  triggerAutoBotKillSwitch,
  resetPaperTradingWallet,
  fetchAutoBotJournal,
  clearAutoBotJournal,
  closeTradePosition
} from '../../services/api'
import { formatPrice } from '../../utils/formatters'

interface AutoBotModalProps {
  isOpen: boolean
  onClose: () => void
  onStatusChange?: (enabled: boolean) => void
  onTradeExecuted?: () => void
  onSelectSymbol?: (symbol: string) => void
}

export const AutoBotModal: React.FC<AutoBotModalProps> = ({
  isOpen,
  onClose,
  onStatusChange,
  onTradeExecuted,
  onSelectSymbol
}) => {
  const [activeTab, setActiveTab] = useState<'control' | 'journal'>('control')
  const [status, setStatus] = useState<AutoBotStatusResponse | null>(null)
  const [journal, setJournal] = useState<AutoBotJournalResponse | null>(null)
  const [form, setForm] = useState<AutoBotConfig | null>(null)
  const [watchlistText, setWatchlistText] = useState<string>('')
  const [paperResetAmt, setPaperResetAmt] = useState<string>('1000')
  const [busy, setBusy] = useState<boolean>(false)
  const [notice, setNotice] = useState<string | null>(null)

  const loadStatus = useCallback(async (syncForm = false) => {
    try {
      const [res, jRes] = await Promise.all([
        fetchAutoBotStatus(),
        fetchAutoBotJournal()
      ])
      setStatus(res)
      setJournal(jRes)
      onStatusChange?.(Boolean(res.config?.enabled))
      if (syncForm) {
        setForm(res.config)
        setWatchlistText((res.config.watchlist || []).join(', '))
      }
    } catch {
      // ignore transient error
    }
  }, [onStatusChange])

  useEffect(() => {
    if (!isOpen) return
    loadStatus(true)
    const timer = setInterval(() => loadStatus(false), 8000)
    return () => clearInterval(timer)
  }, [isOpen])

  if (!isOpen) return null

  const handleSave = async (overrideEnabled?: boolean) => {
    if (!form || busy) return
    setBusy(true)
    setNotice(null)
    try {
      const parsedWatchlist = watchlistText
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)

      const payload: Partial<AutoBotConfig> = {
        ...form,
        watchlist: parsedWatchlist.length > 0 ? parsedWatchlist : ['BTCUSDT', 'ETHUSDT', 'SOLUSDT'],
        enabled: overrideEnabled !== undefined ? overrideEnabled : form.enabled
      }
      const res = await updateAutoBotConfig(payload)
      setStatus(res)
      setForm(res.config)
      onStatusChange?.(Boolean(res.config.enabled))
      setNotice(
        res.config.enabled
          ? `Bot AKTIF di mode ${res.config.mode.toUpperCase()} (${res.config.execution_style === 'full_auto' ? 'Full-Auto' : 'Semi-Auto'}).`
          : 'Pengaturan disimpan. Bot dalam kondisi STANDBY (Nonaktif).'
      )
    } catch (e: any) {
      setNotice(e?.message || 'Gagal menyimpan pengaturan bot')
    } finally {
      setBusy(false)
    }
  }

  const handleKillSwitch = async () => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await triggerAutoBotKillSwitch()
      setStatus(res)
      setForm(res.config)
      onStatusChange?.(false)
      setNotice('🚨 KILL SWITCH AKTIF: Bot dimatikan seketika.')
    } catch (e: any) {
      setNotice(e?.message || 'Gagal memicu Kill Switch')
    } finally {
      setBusy(false)
    }
  }

  const handleScanNow = async () => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await scanAutoBotNow()
      setStatus(res)
      setNotice(`Scan selesai: ${res.signals_acted} sinyal lolos filter.`)
    } catch (e: any) {
      setNotice(e?.message || 'Gagal menjalankan scan manual')
    } finally {
      setBusy(false)
    }
  }

  const handleApprove = async (pid: string) => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await approveAutoBotSignal(pid)
      if (res.status_data) setStatus(res.status_data)
      setNotice(res.message)
      if (res.success) onTradeExecuted?.()
    } finally {
      setBusy(false)
    }
  }

  const handleSkip = async (pid: string) => {
    if (busy) return
    setBusy(true)
    try {
      const res = await skipAutoBotSignal(pid)
      if (res.status_data) setStatus(res.status_data)
      setNotice(res.message)
    } finally {
      setBusy(false)
    }
  }

  const handleResetPaper = async () => {
    const val = Number(paperResetAmt)
    if (!Number.isFinite(val) || val < 10 || busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await resetPaperTradingWallet(val)
      setNotice(res.message)
      onTradeExecuted?.()
    } finally {
      setBusy(false)
    }
  }

  const isEnabled = Boolean(form?.enabled)
  const breakerTripped = Boolean(status?.daily_stats?.circuit_breaker_tripped)

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 select-none">
      <div className="bg-[#12161f] border border-[#263042] rounded-xl shadow-2xl w-full max-w-3xl max-h-[92vh] flex flex-col overflow-hidden text-slate-200">
        {/* Header */}
        <div className="px-5 py-3.5 bg-[#161c28] border-b border-[#263042] flex items-center justify-between gap-2">
          <div className="flex items-center space-x-2.5 min-w-0">
            <div
              className={`w-8 h-8 rounded-lg border flex items-center justify-center shrink-0 ${
                isEnabled
                  ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-400'
                  : 'bg-slate-800 border-slate-700 text-slate-400'
              }`}
            >
              <Bot className="w-4.5 h-4.5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center space-x-2">
                <h3 className="font-bold text-white text-sm tracking-wide truncate">
                  Auto-Trading Confluence Bot
                </h3>
                <span
                  className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border ${
                    isEnabled
                      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40 animate-pulse'
                      : 'bg-slate-800 text-slate-400 border-slate-700'
                  }`}
                >
                  {isEnabled ? 'RUNNING' : 'STANDBY'}
                </span>
                {form && (
                  <span
                    className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border ${
                      form.mode === 'live'
                        ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                        : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                    }`}
                  >
                    {form.mode.toUpperCase()}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400 truncate">
                SMC + BTC Anchor + News Blackout + Auto-Breakeven SL+ Guardian
              </p>
            </div>
          </div>

          <div className="flex items-center space-x-2 shrink-0">
            <button
              type="button"
              onClick={handleKillSwitch}
              disabled={busy}
              className="flex items-center space-x-1 px-2.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold shadow cursor-pointer disabled:opacity-50"
              title="Matikan bot seketika & batalkan sinyal tertunda"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              <span>Kill Switch</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-[#20293a] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Tab Switcher: Kontrol Bot vs Jurnal Khusus Bot */}
        <div className="px-5 pt-2 bg-[#141923] border-b border-[#212838] flex items-center space-x-3">
          <button
            type="button"
            onClick={() => setActiveTab('control')}
            className={`pb-2.5 px-2 text-xs font-bold border-b-2 flex items-center space-x-1.5 cursor-pointer transition-colors ${
              activeTab === 'control'
                ? 'border-amber-400 text-amber-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>Kontrol & Filter Bot</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab('journal')
              loadStatus(false)
            }}
            className={`pb-2.5 px-2 text-xs font-bold border-b-2 flex items-center space-x-1.5 cursor-pointer transition-colors ${
              activeTab === 'journal'
                ? 'border-cyan-400 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Jurnal Khusus Auto-Bot</span>
            {journal && journal.kpi.total_trades > 0 && (
              <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/30">
                {journal.kpi.total_trades}
              </span>
            )}
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 custom-scrollbar">
          {activeTab === 'journal' ? (
            <div className="space-y-4">
              {/* Bot-Only KPI Summary */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                <div className="bg-[#151b26] p-3 rounded-xl border border-[#222b3b]">
                  <div className="text-[10px] text-slate-400">Total Trade Bot</div>
                  <div className="text-base font-mono font-bold text-white">
                    {journal?.kpi.total_trades || 0}{' '}
                    <span className="text-[10px] text-cyan-400 font-normal">
                      ({journal?.kpi.open_trades || 0} Aktif)
                    </span>
                  </div>
                </div>
                <div className="bg-[#151b26] p-3 rounded-xl border border-[#222b3b]">
                  <div className="text-[10px] text-slate-400">Win Rate Bot</div>
                  <div className="text-base font-mono font-bold text-emerald-400">
                    {journal?.kpi.win_rate_pct ?? 0}%{' '}
                    <span className="text-[10px] text-slate-400 font-normal">
                      ({journal?.kpi.wins || 0}W / {journal?.kpi.losses || 0}L)
                    </span>
                  </div>
                </div>
                <div className="bg-[#151b26] p-3 rounded-xl border border-[#222b3b]">
                  <div className="text-[10px] text-slate-400">Net PnL Bot</div>
                  <div
                    className={`text-base font-mono font-bold ${
                      (journal?.kpi.net_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {(journal?.kpi.net_pnl || 0) >= 0 ? '+' : ''}${(journal?.kpi.net_pnl || 0).toFixed(2)}
                  </div>
                </div>
                <div className="bg-[#151b26] p-3 rounded-xl border border-[#222b3b]">
                  <div className="text-[10px] text-slate-400">Profit Factor</div>
                  <div className="text-base font-mono font-bold text-amber-300">
                    {journal?.kpi.profit_factor ?? 0}
                  </div>
                </div>
              </div>

              {/* Header + Reset */}
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">
                  Terpisah 100% dari Jurnal Trading Manual Anda.
                </span>
                <div className="flex items-center space-x-2">
                  <button
                    type="button"
                    onClick={() => loadStatus(false)}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 font-mono text-[11px] flex items-center space-x-1 cursor-pointer"
                  >
                    <RefreshCw className="w-3 h-3" />
                    <span>Refresh</span>
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await clearAutoBotJournal()
                      await loadStatus(false)
                    }}
                    className="px-2.5 py-1 rounded bg-rose-950/60 hover:bg-rose-900/60 border border-rose-700/50 text-rose-300 font-mono text-[11px] flex items-center space-x-1 cursor-pointer"
                  >
                    <Trash2 className="w-3 h-3" />
                    <span>Reset Jurnal Bot</span>
                  </button>
                </div>
              </div>

              {/* Bot Journal Table */}
              <div className="bg-[#0d111a] border border-[#202838] rounded-xl overflow-hidden">
                <div className="overflow-x-auto max-h-[360px] custom-scrollbar">
                  <table className="w-full text-left text-[11px] font-mono">
                    <thead className="bg-[#151b26] text-slate-400 sticky top-0">
                      <tr>
                        <th className="px-3 py-2">Waktu</th>
                        <th className="px-3 py-2">Pair / Arah</th>
                        <th className="px-3 py-2">Mode</th>
                        <th className="px-3 py-2">Entry → Close</th>
                        <th className="px-3 py-2">SL / TP</th>
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2 text-right">PnL ($)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {journal && journal.records.length > 0 ? (
                        journal.records.map((r) => (
                          <tr key={r.id} className="hover:bg-slate-800/30">
                            <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{r.opened_at_str}</td>
                            <td className="px-3 py-2 whitespace-nowrap">
                              <span className="font-bold text-white">{r.symbol}</span>{' '}
                              <span className={r.direction === 'LONG' ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                                {r.direction} {r.leverage}x
                              </span>
                            </td>
                            <td className="px-3 py-2">
                              <span
                                className={`px-1.5 py-0.5 rounded text-[9.5px] font-bold ${
                                  r.mode === 'live'
                                    ? 'bg-rose-500/20 text-rose-300'
                                    : 'bg-amber-500/20 text-amber-300'
                                }`}
                              >
                                {r.mode.toUpperCase()}
                              </span>
                            </td>
                            <td className="px-3 py-2 text-slate-300 whitespace-nowrap">
                              ${formatPrice(r.entry_price)}
                              {r.close_price ? ` → $${formatPrice(r.close_price)}` : ''}
                            </td>
                            <td className="px-3 py-2 text-slate-400 whitespace-nowrap">
                              {r.stop_loss ? `$${formatPrice(r.stop_loss)}` : '-'} /{' '}
                              {r.take_profit ? `$${formatPrice(r.take_profit)}` : '-'}
                              {r.be_moved && <span className="ml-1 text-emerald-400 font-bold">[BE+]</span>}
                            </td>
                            <td className="px-3 py-2 whitespace-nowrap">
                              <span
                                className={`px-1.5 py-0.5 rounded text-[9.5px] font-bold ${
                                  r.outcome === 'WIN'
                                    ? 'bg-emerald-500/20 text-emerald-300'
                                    : r.outcome === 'LOSS'
                                      ? 'bg-rose-500/20 text-rose-300'
                                      : 'bg-cyan-500/20 text-cyan-300'
                                }`}
                              >
                                {r.status === 'OPEN' ? 'RUNNING' : r.outcome}
                              </span>
                            </td>
                            <td
                              className={`px-3 py-2 text-right font-bold whitespace-nowrap ${
                                r.realized_pnl > 0
                                  ? 'text-emerald-400'
                                  : r.realized_pnl < 0
                                    ? 'text-rose-400'
                                    : 'text-slate-400'
                              }`}
                            >
                              {r.status === 'OPEN'
                                ? '-'
                                : `${r.realized_pnl >= 0 ? '+' : ''}$${r.realized_pnl.toFixed(2)}`}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={7} className="px-3 py-8 text-center text-slate-500 italic">
                            Belum ada riwayat trade dari Auto-Bot.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            <>
          {breakerTripped && (
            <div className="p-3 rounded-xl bg-rose-950/60 border border-rose-500/60 text-rose-200 text-xs flex items-start space-x-2">
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <div>
                <div className="font-bold">Daily Circuit Breaker Aktif</div>
                <div className="text-[11px] text-rose-300">{status?.daily_stats?.circuit_breaker_reason}</div>
              </div>
            </div>
          )}

          {notice && (
            <div className="p-2.5 rounded-lg bg-cyan-950/50 border border-cyan-700/50 text-cyan-200 text-xs font-mono">
              {notice}
            </div>
          )}

          {/* Active Open Positions of Auto-Bot (Click to jump to chart with Entry/SL/TP lines) */}
          {status && Array.isArray(status.active_positions) && status.active_positions.length > 0 && (
            <div className="bg-emerald-950/20 border border-emerald-500/40 rounded-xl p-3 space-y-2">
              <div className="flex items-center justify-between text-xs font-bold text-emerald-300">
                <span>📌 Posisi Terbuka ({status.active_positions.length} Aktif • {form?.mode?.toUpperCase() || 'DEMO'})</span>
                {typeof status.account_equity === 'number' && status.account_equity > 0 && (
                  <span className="text-[10.5px] font-mono text-slate-300">
                    Ekuitas: <b className="text-white">${status.account_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</b>
                  </span>
                )}
              </div>
              <div className="space-y-1.5">
                {status.active_positions.map((pos, idx) => {
                  const isProfit = (pos.unrealizedProfit || 0) >= 0
                  return (
                    <div
                      key={pos.id || `${pos.symbol}_${idx}`}
                      className="flex flex-wrap items-center justify-between gap-2 bg-[#0d111a] px-3 py-2 rounded-lg border border-slate-800 text-[11px] font-mono"
                    >
                      <div className="space-y-0.5">
                        <div className="flex items-center space-x-2">
                          <span className="font-bold text-white">{pos.symbol}</span>
                          <span
                            className={`px-1.5 py-0.2 rounded text-[9.5px] font-bold ${
                              pos.side === 'LONG'
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : 'bg-rose-500/20 text-rose-300'
                            }`}
                          >
                            {pos.side} {pos.leverage || 10}x
                          </span>
                          <span className={`font-bold ${isProfit ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {isProfit ? '+' : ''}${(pos.unrealizedProfit || 0).toFixed(2)} ({isProfit ? '+' : ''}
                            {(pos.roePct || 0).toFixed(2)}%)
                          </span>
                        </div>
                        <div className="text-[10px] text-slate-400">
                          Entry <b className="text-sky-300">${formatPrice(pos.entryPrice)}</b> • Mark{' '}
                          <b className="text-white">${formatPrice(pos.markPrice)}</b> • SL{' '}
                          <b className="text-rose-400">{pos.stopLoss ? `$${formatPrice(pos.stopLoss)}` : '-'}</b> • TP{' '}
                          <b className="text-emerald-400">{pos.takeProfit ? `$${formatPrice(pos.takeProfit)}` : '-'}</b>
                        </div>
                      </div>

                      <div className="flex items-center space-x-1.5">
                        {onSelectSymbol && (
                          <button
                            type="button"
                            onClick={() => onSelectSymbol(pos.symbol)}
                            className="px-2.5 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/50 text-sky-300 text-[10.5px] font-bold cursor-pointer"
                            title="Buka chart koin ini & lihat garis Entry, SL, TP"
                          >
                            📊 Lihat di Chart
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busy}
                          onClick={async () => {
                            if (busy) return
                            setBusy(true)
                            try {
                              const modeNow = form?.mode || 'demo'
                              const res = await closeTradePosition(pos.symbol, form?.market || 'futures', modeNow)
                              setNotice(res.message || `Posisi ${pos.symbol} ditutup.`)
                              await loadStatus(false)
                              onTradeExecuted?.()
                            } finally {
                              setBusy(false)
                            }
                          }}
                          className="px-2 py-1 rounded bg-rose-950/60 hover:bg-rose-900/70 border border-rose-700/50 text-rose-300 text-[10.5px] font-bold cursor-pointer"
                        >
                          Close
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Pending Approvals (Semi-Auto Queue) */}
          {status && status.pending_approvals.length > 0 && (
            <div className="bg-amber-950/25 border border-amber-500/40 rounded-xl p-3 space-y-2">
              <div className="text-xs font-bold text-amber-300 flex items-center justify-between">
                <span>📩 Sinyal Menunggu Persetujuan ({status.pending_approvals.length})</span>
                <span className="text-[10px] font-mono text-slate-400">Berlaku 15 menit</span>
              </div>
              <div className="space-y-2">
                {status.pending_approvals.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-2 bg-[#0d111a] p-2.5 rounded-lg border border-slate-800 text-xs font-mono"
                  >
                    <div>
                      <span className="font-bold text-white">{p.symbol}</span>{' '}
                      <span className={p.direction === 'LONG' ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                        {p.direction}
                      </span>{' '}
                      <span className="text-slate-400">
                        • Qty {p.qty} @ ${formatPrice(p.entry_price)} | SL ${formatPrice(p.stop_loss)} | TP ${formatPrice(p.take_profit)}
                      </span>
                      <div className="text-[10px] text-amber-300">
                        Score {p.confluence_score.toFixed(0)}% • R:R 1:{p.risk_reward_ratio.toFixed(2)}
                      </div>
                    </div>
                    <div className="flex items-center space-x-1.5">
                      <button
                        type="button"
                        onClick={() => handleApprove(p.id)}
                        disabled={busy}
                        className="px-2.5 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-black font-bold text-[11px] flex items-center space-x-1 cursor-pointer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Eksekusi</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSkip(p.id)}
                        disabled={busy}
                        className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 font-bold text-[11px] flex items-center space-x-1 cursor-pointer"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Skip</span>
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {form && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Left Column: Mode & Execution */}
              <div className="bg-[#151b26] p-4 rounded-xl border border-[#222b3b] space-y-3">
                <div className="text-xs font-bold text-white flex items-center space-x-1.5">
                  <Power className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Mode & Eksekusi Bot</span>
                </div>

                {/* Main On/Off Toggle */}
                <div className="flex items-center justify-between p-2.5 rounded-lg bg-[#0e131d] border border-[#202838]">
                  <div>
                    <div className="text-xs font-bold text-white">Aktifkan Auto-Bot</div>
                    <div className="text-[10px] text-slate-400">Scan otomatis tiap 60 detik</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleSave(!form.enabled)}
                    disabled={busy}
                    className={`px-3 py-1.5 rounded-lg font-mono text-xs font-bold cursor-pointer transition-colors ${
                      form.enabled
                        ? 'bg-emerald-500 text-black hover:bg-emerald-400'
                        : 'bg-slate-700 text-slate-200 hover:bg-slate-600'
                    }`}
                  >
                    {form.enabled ? 'ON (AKTIF)' : 'OFF (MATI)'}
                  </button>
                </div>

                {/* Account Mode */}
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, mode: 'demo' })}
                    className={`p-2 rounded-lg border font-bold cursor-pointer ${
                      form.mode === 'demo'
                        ? 'bg-amber-500/20 border-amber-500 text-amber-300'
                        : 'bg-[#0e131d] border-[#202838] text-slate-400'
                    }`}
                  >
                    🧪 DEMO (Paper)
                  </button>
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, mode: 'live' })}
                    className={`p-2 rounded-lg border font-bold cursor-pointer ${
                      form.mode === 'live'
                        ? 'bg-rose-500/20 border-rose-500 text-rose-300'
                        : 'bg-[#0e131d] border-[#202838] text-slate-400'
                    }`}
                  >
                    ⚡ LIVE (Uang Asli)
                  </button>
                </div>

                {/* Execution Style */}
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, execution_style: 'semi_auto' })}
                    className={`p-2 rounded-lg border font-bold cursor-pointer ${
                      form.execution_style === 'semi_auto'
                        ? 'bg-cyan-500/20 border-cyan-500 text-cyan-300'
                        : 'bg-[#0e131d] border-[#202838] text-slate-400'
                    }`}
                  >
                    📩 Semi-Auto (TG)
                  </button>
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, execution_style: 'full_auto' })}
                    className={`p-2 rounded-lg border font-bold cursor-pointer ${
                      form.execution_style === 'full_auto'
                        ? 'bg-emerald-500/20 border-emerald-500 text-emerald-300'
                        : 'bg-[#0e131d] border-[#202838] text-slate-400'
                    }`}
                  >
                    🤖 Full-Auto 24/7
                  </button>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Timeframe Scan</label>
                    <select
                      value={form.timeframe}
                      onChange={(e) => setForm({ ...form, timeframe: e.target.value })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 text-white font-mono"
                    >
                      <option value="5m">5m</option>
                      <option value="15m">15m</option>
                      <option value="1h">1h</option>
                      <option value="4h">4h</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Tipe Order</label>
                    <select
                      value={form.order_type}
                      onChange={(e) => setForm({ ...form, order_type: e.target.value as 'MARKET' | 'LIMIT' })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 text-white font-mono"
                    >
                      <option value="MARKET">MARKET (Instan)</option>
                      <option value="LIMIT">LIMIT (Pending)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="text-[10px] text-slate-400 block mb-1">Engine Strategi Setup</label>
                  <select
                    value={form.setup_mode || 'pro_shield'}
                    onChange={(e) => setForm({ ...form, setup_mode: e.target.value as any })}
                    className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 text-xs text-amber-300 font-mono font-bold"
                  >
                    <option value="pro_shield">🛡️ Pro Shield (Anti-Stop Hunt — Rekomendasi)</option>
                    <option value="smart_risk">🏛️ Smart Risk Institutional (Anti-Inducement)</option>
                    <option value="apex_quant">💎 Apex Quant A++ (Hybrid SMC + Fib OTE)</option>
                    <option value="craig_10x">🎯 Craig 10x Asymmetric (High R:R 3R-8R)</option>
                    <option value="standard">⚡ Standard Momentum</option>
                  </select>
                </div>

                <div>
                  <label className="text-[10px] text-slate-400 block mb-1">Watchlist Koin Bot (pisahkan koma)</label>
                  <input
                    type="text"
                    value={watchlistText}
                    onChange={(e) => setWatchlistText(e.target.value)}
                    className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 text-xs font-mono text-white"
                    placeholder="BTCUSDT, ETHUSDT, SOLUSDT"
                  />
                </div>

                {/* Paper Trading Reset Tool */}
                {form.mode === 'demo' && (
                  <div className="pt-2 border-t border-slate-800 flex items-center space-x-2">
                    <input
                      type="number"
                      value={paperResetAmt}
                      onChange={(e) => setPaperResetAmt(e.target.value)}
                      className="w-24 bg-[#0e131d] border border-[#202838] rounded px-2 py-1 text-xs font-mono text-amber-300"
                      min={10}
                    />
                    <button
                      type="button"
                      onClick={handleResetPaper}
                      disabled={busy}
                      className="flex-1 flex items-center justify-center space-x-1 py-1 px-2 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-bold text-slate-200 cursor-pointer"
                    >
                      <RotateCcw className="w-3 h-3 text-amber-400" />
                      <span>Reset Saldo Paper ($)</span>
                    </button>
                  </div>
                )}
              </div>

              {/* Right Column: Risk Management & Smart Guards */}
              <div className="bg-[#151b26] p-4 rounded-xl border border-[#222b3b] space-y-3">
                <div className="text-xs font-bold text-white flex items-center space-x-1.5">
                  <Sliders className="w-3.5 h-3.5 text-amber-400" />
                  <span>Manajemen Risiko & Filter Pintar</span>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Risk per Trade (%)</label>
                    <input
                      type="number"
                      step="0.25"
                      min="0.1"
                      max="10"
                      value={form.risk_per_trade_pct}
                      onChange={(e) => setForm({ ...form, risk_per_trade_pct: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-white"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Leverage (x)</label>
                    <input
                      type="number"
                      min="1"
                      max="50"
                      value={form.leverage}
                      onChange={(e) => setForm({ ...form, leverage: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-white"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Max Posisi Aktif</label>
                    <input
                      type="number"
                      min="1"
                      max="10"
                      value={form.max_concurrent_positions}
                      onChange={(e) => setForm({ ...form, max_concurrent_positions: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-white"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Batas Rugi Harian (%)</label>
                    <input
                      type="number"
                      step="0.5"
                      min="0.5"
                      max="25"
                      value={form.daily_loss_limit_pct}
                      onChange={(e) => setForm({ ...form, daily_loss_limit_pct: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-rose-300"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Min Confluence (%)</label>
                    <input
                      type="number"
                      min="40"
                      max="99"
                      value={form.min_confluence_score}
                      onChange={(e) => setForm({ ...form, min_confluence_score: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-white"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Min Risk/Reward</label>
                    <input
                      type="number"
                      step="0.1"
                      min="1.0"
                      max="10"
                      value={form.min_rr}
                      onChange={(e) => setForm({ ...form, min_rr: Number(e.target.value) })}
                      className="w-full bg-[#0e131d] border border-[#202838] rounded-lg px-2.5 py-1.5 font-mono text-white"
                    />
                  </div>
                </div>

                {/* Smart Guards */}
                <div className="space-y-2 pt-1 text-xs">
                  <label className="flex items-center space-x-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.btc_anchor_guard}
                      onChange={(e) => setForm({ ...form, btc_anchor_guard: e.target.checked })}
                      className="rounded bg-[#0b0e14] border-slate-600 text-amber-500"
                    />
                    <span>₿ BTC Anchor Guard (Tolak Long altcoin saat BTC Flush)</span>
                  </label>
                  <label className="flex items-center space-x-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.orderflow_guard ?? true}
                      onChange={(e) => setForm({ ...form, orderflow_guard: e.target.checked })}
                      className="rounded bg-[#0b0e14] border-slate-600 text-cyan-500"
                    />
                    <span>🐋 Orderflow & Whale Wall Guard (Hindari Tembok ASLI / CVD melawan)</span>
                  </label>
                  <label className="flex items-center space-x-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.news_blackout_guard}
                      onChange={(e) => setForm({ ...form, news_blackout_guard: e.target.checked })}
                      className="rounded bg-[#0b0e14] border-slate-600 text-amber-500"
                    />
                    <span>📰 News Blackout Guard (±30m saat rilis High Impact USD)</span>
                  </label>
                  <div className="flex items-center justify-between">
                    <label className="flex items-center space-x-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.auto_breakeven_enabled}
                        onChange={(e) => setForm({ ...form, auto_breakeven_enabled: e.target.checked })}
                        className="rounded bg-[#0b0e14] border-slate-600 text-emerald-500"
                      />
                      <span>🛡️ Auto-Breakeven SL+ saat ROE ≥</span>
                    </label>
                    <input
                      type="number"
                      min="5"
                      max="100"
                      value={form.auto_breakeven_roe_pct}
                      onChange={(e) => setForm({ ...form, auto_breakeven_roe_pct: Number(e.target.value) })}
                      className="w-16 bg-[#0e131d] border border-[#202838] rounded px-2 py-0.5 text-xs font-mono text-emerald-300 text-right"
                    />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Action Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 bg-[#151b26] px-4 py-2.5 rounded-xl border border-[#222b3b]">
            <div className="text-[11px] font-mono text-slate-400">
              Eksekusi Hari Ini: <b className="text-white">{status?.daily_stats?.trades_executed || 0}</b> trade
            </div>
            <div className="flex items-center space-x-2">
              <button
                type="button"
                onClick={handleScanNow}
                disabled={busy || !form?.enabled}
                className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-bold cursor-pointer disabled:opacity-40"
              >
                <Play className="w-3.5 h-3.5" />
                <span>Scan Sekarang</span>
              </button>
              <button
                type="button"
                onClick={() => handleSave()}
                disabled={busy}
                className="flex items-center space-x-1.5 px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-black text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
                <span>Simpan Konfigurasi</span>
              </button>
            </div>
          </div>

          {/* Live Bot Logs */}
          <div className="bg-[#0d111a] border border-[#202838] rounded-xl p-3">
            <div className="text-xs font-bold text-slate-300 mb-2 flex items-center space-x-1.5">
              <Activity className="w-3.5 h-3.5 text-cyan-400" />
              <span>Log Aktivitas Bot</span>
            </div>
            <div className="max-h-36 overflow-y-auto space-y-1 font-mono text-[10.5px] custom-scrollbar">
              {status && status.logs.length > 0 ? (
                status.logs.map((log) => (
                  <div key={log.id} className="flex items-start space-x-2 text-slate-300">
                    <span className="text-slate-500 shrink-0">[{log.time_str}]</span>
                    <span
                      className={
                        log.level === 'SUCCESS'
                          ? 'text-emerald-400'
                          : log.level === 'WARN'
                            ? 'text-amber-400'
                            : log.level === 'ERROR'
                              ? 'text-rose-400'
                              : 'text-slate-300'
                      }
                    >
                      {log.message}
                    </span>
                  </div>
                ))
              ) : (
                <div className="text-slate-500 italic">Belum ada aktivitas bot.</div>
              )}
            </div>
          </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

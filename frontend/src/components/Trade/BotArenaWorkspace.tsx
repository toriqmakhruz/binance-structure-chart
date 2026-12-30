import React, { useState, useEffect, useCallback } from 'react'
import {
  Trophy,
  Zap,
  Snowflake,
  Dices,
  Shield,
  Magnet,
  Waves,
  Layers,
  Grid3x3,
  Flame,
  GitCompareArrows,
  Target,
  Clock,
  Shuffle,
  Brain,
  Coins,
  Landmark,
  ShieldCheck,
  Repeat2,
  Gauge,
  Split,
  Compass,
  Sparkles,
  ArrowLeft,
  RefreshCw,
  Power,
  Play,
  RotateCcw,
  Trash2,
  Sliders,
  Activity,
  BookOpen,
  XCircle,
  TrendingUp,
  AlertTriangle,
  Crown,
  BarChart3,
  Crosshair,
  Award,
  Mountain,
  Scale,
  BarChart2,
  Cpu,
  Search,
  ArrowUpDown,
  FlaskConical,
  LineChart
} from 'lucide-react'
import {
  ArenaGlobalAnalyticsDashboard,
  BotDetailAnalyticsView
} from './BotArenaAnalytics'
import { BotBacktestPanel } from './BotBacktestPanel'
import { ArenaPortfolioPanel } from './ArenaPortfolioPanel'
import { BotTradeChartPanel } from './BotTradeChartPanel'
import {
  ArenaOverviewResponse,
  ArenaBacktestResponse,
  ArenaBotDetail,
  ArenaBotConfig,
  ArenaAccent,
  fetchArenaOverview,
  updateArenaBotConfig,
  scanArenaBotNow,
  scanAllArenaBots,
  resetArenaBot,
  clearArenaBotJournal,
  closeArenaPosition,
  closeAllArenaPositions
} from '../../services/api'
import { formatPrice } from '../../utils/formatters'

interface BotArenaWorkspaceProps {
  onBackToChart: () => void
  onSelectSymbol: (symbol: string) => void
}

type ArenaTabId = string

const ARENA_BOT_ORDER = [
  'omega_quant',
  'darwin_meta',
  'macro_turtle',
  'market_neutral',
  'vpvr_auction',
  'apex_quantum',
  'smc_master',
  'smc_sweep_choch',
  'smc_bos_ote',
  'turbo_scalp',
  'snowball',
  'martingale',
  'sweep_sniper',
  'whale_contrarian',
  'wall_bounce',
  'grid_harvester',
  'vol_squeeze',
  'pair_catchup',
  'mtf_pullback',
  'session_killzone',
  'regime_switcher',
  'ensemble_committee',
  'funding_harvester',
  'sr_master',
  'sr_bounce',
  'sr_flip',
  'rsi_master',
  'rsi_divergence',
  'rsi_range_shift',
  'rsi_failure_swing'
] as const

const ACCENT_MAP: Record<ArenaAccent, {
  badge: string
  border: string
  glow: string
  tabActive: string
  icon: React.ComponentType<{ className?: string }>
}> = {
  emerald: {
    badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
    border: 'border-emerald-500/35',
    glow: 'from-emerald-500/10 to-transparent',
    tabActive: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/50',
    icon: Shield
  },
  amber: {
    badge: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    border: 'border-amber-500/35',
    glow: 'from-amber-500/10 to-transparent',
    tabActive: 'bg-amber-500/15 text-amber-300 border-amber-500/50',
    icon: Zap
  },
  cyan: {
    badge: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40',
    border: 'border-cyan-500/35',
    glow: 'from-cyan-500/10 to-transparent',
    tabActive: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/50',
    icon: Snowflake
  },
  rose: {
    badge: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
    border: 'border-rose-500/35',
    glow: 'from-rose-500/10 to-transparent',
    tabActive: 'bg-rose-500/15 text-rose-300 border-rose-500/50',
    icon: Dices
  },
  violet: {
    badge: 'bg-violet-500/15 text-violet-300 border-violet-500/40',
    border: 'border-violet-500/35',
    glow: 'from-violet-500/10 to-transparent',
    tabActive: 'bg-violet-500/15 text-violet-300 border-violet-500/50',
    icon: Magnet
  },
  indigo: {
    badge: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40',
    border: 'border-indigo-500/35',
    glow: 'from-indigo-500/10 to-transparent',
    tabActive: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/50',
    icon: Waves
  },
  teal: {
    badge: 'bg-teal-500/15 text-teal-300 border-teal-500/40',
    border: 'border-teal-500/35',
    glow: 'from-teal-500/10 to-transparent',
    tabActive: 'bg-teal-500/15 text-teal-300 border-teal-500/50',
    icon: Layers
  },
  sky: {
    badge: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
    border: 'border-sky-500/35',
    glow: 'from-sky-500/10 to-transparent',
    tabActive: 'bg-sky-500/15 text-sky-300 border-sky-500/50',
    icon: Grid3x3
  },
  orange: {
    badge: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
    border: 'border-orange-500/35',
    glow: 'from-orange-500/10 to-transparent',
    tabActive: 'bg-orange-500/15 text-orange-300 border-orange-500/50',
    icon: Flame
  },
  lime: {
    badge: 'bg-lime-500/15 text-lime-300 border-lime-500/40',
    border: 'border-lime-500/35',
    glow: 'from-lime-500/10 to-transparent',
    tabActive: 'bg-lime-500/15 text-lime-300 border-lime-500/50',
    icon: GitCompareArrows
  },
  fuchsia: {
    badge: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/40',
    border: 'border-fuchsia-500/35',
    glow: 'from-fuchsia-500/10 to-transparent',
    tabActive: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/50',
    icon: Target
  },
  yellow: {
    badge: 'bg-yellow-500/15 text-yellow-300 border-yellow-500/40',
    border: 'border-yellow-500/35',
    glow: 'from-yellow-500/10 to-transparent',
    tabActive: 'bg-yellow-500/15 text-yellow-300 border-yellow-500/50',
    icon: Clock
  },
  purple: {
    badge: 'bg-purple-500/15 text-purple-300 border-purple-500/40',
    border: 'border-purple-500/35',
    glow: 'from-purple-500/10 to-transparent',
    tabActive: 'bg-purple-500/15 text-purple-300 border-purple-500/50',
    icon: Shuffle
  },
  blue: {
    badge: 'bg-blue-500/15 text-blue-300 border-blue-500/40',
    border: 'border-blue-500/35',
    glow: 'from-blue-500/10 to-transparent',
    tabActive: 'bg-blue-500/15 text-blue-300 border-blue-500/50',
    icon: Brain
  },
  pink: {
    badge: 'bg-pink-500/15 text-pink-300 border-pink-500/40',
    border: 'border-pink-500/35',
    glow: 'from-pink-500/10 to-transparent',
    tabActive: 'bg-pink-500/15 text-pink-300 border-pink-500/50',
    icon: Coins
  },
  sr_green: {
    badge: 'bg-green-500/15 text-green-300 border-green-500/40',
    border: 'border-green-500/35',
    glow: 'from-green-500/10 to-transparent',
    tabActive: 'bg-green-500/15 text-green-300 border-green-500/50',
    icon: Landmark
  },
  sr_mint: {
    badge: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/40',
    border: 'border-emerald-400/35',
    glow: 'from-emerald-400/10 to-transparent',
    tabActive: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/50',
    icon: ShieldCheck
  },
  sr_gold: {
    badge: 'bg-amber-400/15 text-amber-200 border-amber-400/40',
    border: 'border-amber-400/35',
    glow: 'from-amber-400/10 to-transparent',
    tabActive: 'bg-amber-400/15 text-amber-200 border-amber-400/50',
    icon: Repeat2
  },
  rsi_blue: {
    badge: 'bg-blue-400/15 text-blue-200 border-blue-400/40',
    border: 'border-blue-400/35',
    glow: 'from-blue-400/10 to-transparent',
    tabActive: 'bg-blue-400/15 text-blue-200 border-blue-400/50',
    icon: Gauge
  },
  rsi_violet: {
    badge: 'bg-violet-400/15 text-violet-200 border-violet-400/40',
    border: 'border-violet-400/35',
    glow: 'from-violet-400/10 to-transparent',
    tabActive: 'bg-violet-400/15 text-violet-200 border-violet-400/50',
    icon: Split
  },
  rsi_cyan: {
    badge: 'bg-cyan-400/15 text-cyan-200 border-cyan-400/40',
    border: 'border-cyan-400/35',
    glow: 'from-cyan-400/10 to-transparent',
    tabActive: 'bg-cyan-400/15 text-cyan-200 border-cyan-400/50',
    icon: Compass
  },
  rsi_amber: {
    badge: 'bg-yellow-400/15 text-yellow-200 border-yellow-400/40',
    border: 'border-yellow-400/35',
    glow: 'from-yellow-400/10 to-transparent',
    tabActive: 'bg-yellow-400/15 text-yellow-200 border-yellow-400/50',
    icon: Sparkles
  },
  quantum_gold: {
    badge: 'bg-amber-400/20 text-amber-200 border-amber-400/60',
    border: 'border-amber-400/50',
    glow: 'from-amber-500/20 via-emerald-500/10 to-transparent',
    tabActive: 'bg-amber-400/20 text-amber-200 border-amber-400/70',
    icon: Crown
  },
  smc_emerald: {
    badge: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/60',
    border: 'border-emerald-400/50',
    glow: 'from-emerald-500/20 via-teal-500/10 to-transparent',
    tabActive: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/70',
    icon: Landmark
  },
  smc_violet: {
    badge: 'bg-fuchsia-500/20 text-fuchsia-200 border-fuchsia-400/60',
    border: 'border-fuchsia-400/50',
    glow: 'from-fuchsia-500/20 via-violet-500/10 to-transparent',
    tabActive: 'bg-fuchsia-500/20 text-fuchsia-200 border-fuchsia-400/70',
    icon: Crosshair
  },
  smc_cyan: {
    badge: 'bg-cyan-500/20 text-cyan-200 border-cyan-400/60',
    border: 'border-cyan-400/50',
    glow: 'from-cyan-500/20 via-sky-500/10 to-transparent',
    tabActive: 'bg-cyan-500/20 text-cyan-200 border-cyan-400/70',
    icon: Layers
  },
  meta_gold: {
    badge: 'bg-yellow-400/20 text-yellow-200 border-yellow-400/60',
    border: 'border-yellow-400/50',
    glow: 'from-yellow-500/20 via-amber-500/10 to-transparent',
    tabActive: 'bg-yellow-400/20 text-yellow-200 border-yellow-400/70',
    icon: Award
  },
  turtle_emerald: {
    badge: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/60',
    border: 'border-emerald-400/50',
    glow: 'from-emerald-500/20 via-green-500/10 to-transparent',
    tabActive: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/70',
    icon: Mountain
  },
  neutral_slate: {
    badge: 'bg-sky-400/20 text-sky-200 border-sky-400/60',
    border: 'border-sky-400/50',
    glow: 'from-sky-500/20 via-indigo-500/10 to-transparent',
    tabActive: 'bg-sky-400/20 text-sky-200 border-sky-400/70',
    icon: Scale
  },
  vpvr_teal: {
    badge: 'bg-teal-400/20 text-teal-200 border-teal-400/60',
    border: 'border-teal-400/50',
    glow: 'from-teal-500/20 via-cyan-500/10 to-transparent',
    tabActive: 'bg-teal-400/20 text-teal-200 border-teal-400/70',
    icon: BarChart2
  },
  omega_neon: {
    badge: 'bg-emerald-400/25 text-emerald-100 border-cyan-400/70',
    border: 'border-cyan-400/60',
    glow: 'from-cyan-500/20 via-emerald-500/15 to-transparent',
    tabActive: 'bg-cyan-500/25 text-cyan-100 border-cyan-300/80',
    icon: Cpu
  }
}

const formatBotDuration = (seconds?: number): string => {
  const sec = Math.max(0, Math.floor(seconds || 0))
  const days = Math.floor(sec / 86400)
  const hours = Math.floor((sec % 86400) / 3600)
  const mins = Math.floor((sec % 3600) / 60)
  if (days > 0) return `${days}h ${hours}j`
  if (hours > 0) return `${hours}j ${mins}m`
  if (mins > 0) return `${mins}m`
  return '<1m'
}

const formatStartTooltip = (startedAt?: number): string => {
  if (!startedAt) return 'Waktu mulai tidak diketahui'
  const d = new Date(startedAt * 1000)
  return `Berjalan sejak ${d.toLocaleString('id-ID', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit'
  })}`
}

export const BotArenaWorkspace: React.FC<BotArenaWorkspaceProps> = ({
  onBackToChart,
  onSelectSymbol
}) => {
  const [activeTab, setActiveTab] = useState<ArenaTabId>('leaderboard')
  const [lbSearch, setLbSearch] = useState<string>('')
  const [lbFilter, setLbFilter] = useState<'all' | 'profit' | 'active' | 'live_ready' | 'loss'>('all')
  const [lbSortKey, setLbSortKey] = useState<'rank' | 'equity' | 'roi_pct' | 'net_pnl' | 'win_rate_pct' | 'profit_factor' | 'max_drawdown_pct' | 'health_score' | 'running_seconds'>('rank')
  const [lbSortAsc, setLbSortAsc] = useState<boolean>(true)
  const [subView, setSubView] = useState<'overview' | 'analytics' | 'backtest' | 'chart' | 'settings' | 'journal'>('overview')
  const [backtestByBot, setBacktestByBot] = useState<Record<string, ArenaBacktestResponse>>({})
  const [replayTradeId, setReplayTradeId] = useState<string | null>(null)
  const [analyticsBotId, setAnalyticsBotId] = useState<string | null>(null)
  const [data, setData] = useState<ArenaOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  // Editable settings form state per selected bot
  const [form, setForm] = useState<ArenaBotConfig | null>(null)
  const [watchlistText, setWatchlistText] = useState('')
  const [resetAmt, setResetAmt] = useState('500')

  const loadOverview = useCallback(async () => {
    try {
      const res = await fetchArenaOverview()
      setData(res)
    } catch {
      // ignore transient network blip
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadOverview()
    const timer = setInterval(loadOverview, 8000)
    return () => clearInterval(timer)
  }, [loadOverview])

  // Sync settings form whenever user switches bot tab
  useEffect(() => {
    if (activeTab === 'leaderboard' || activeTab === 'analytics' || activeTab === 'portfolio' || !data?.bots?.[activeTab]) {
      setForm(null)
      return
    }
    setReplayTradeId(null)
    const cfg = data.bots[activeTab].config
    setForm({ ...cfg })
    setWatchlistText((cfg.watchlist || []).join(', '))
    setResetAmt(String(data.bots[activeTab].initial_balance || 500))
    setSubView('overview')
  }, [activeTab])

  const selectedBot: ArenaBotDetail | null =
    activeTab !== 'leaderboard' && activeTab !== 'analytics' && data?.bots ? data.bots[activeTab] || null : null

  const handleToggleBot = async (botId: string, nextEnabled: boolean) => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await updateArenaBotConfig(botId, { enabled: nextEnabled })
      if (res.overview) setData(res.overview)
      if (activeTab === botId && res.overview?.bots?.[botId]) {
        setForm({ ...res.overview.bots[botId].config })
      }
      setNotice(nextEnabled ? `Bot ${botId} diaktifkan (RUNNING).` : `Bot ${botId} dijeda (STANDBY).`)
    } finally {
      setBusy(false)
    }
  }

  const handleSaveConfig = async (botId: string) => {
    if (!form || busy) return
    setBusy(true)
    setNotice(null)
    try {
      const wl = watchlistText
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
      const res = await updateArenaBotConfig(botId, {
        ...form,
        watchlist: wl.length > 0 ? wl : ['SOLUSDT', 'DOGEUSDT', 'SUIUSDT', 'ETHUSDT', 'BTCUSDT']
      })
      if (res.overview) setData(res.overview)
      setNotice('Pengaturan bot berhasil disimpan & diterapkan.')
    } finally {
      setBusy(false)
    }
  }

  const handleScanAll = async () => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await scanAllArenaBots()
      if (res.overview) setData(res.overview)
      const total = Object.values(res.signals_acted || {}).reduce((a, b) => a + b, 0)
      setNotice(`Scan semua bot selesai: ${total} posisi baru terbuka.`)
    } finally {
      setBusy(false)
    }
  }

  const handleScanSingle = async (botId: string) => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await scanArenaBotNow(botId)
      if (res.overview) setData(res.overview)
      setNotice(`Scan selesai: ${res.signals_acted} sinyal dieksekusi.`)
    } finally {
      setBusy(false)
    }
  }

  const handleResetBot = async (botId: string) => {
    const val = Number(resetAmt)
    if (!Number.isFinite(val) || val < 10 || busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await resetArenaBot(botId, val)
      if (res.overview) setData(res.overview)
      setNotice(res.message)
    } finally {
      setBusy(false)
    }
  }

  const handleClearJournal = async (botId: string) => {
    if (busy) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await clearArenaBotJournal(botId)
      if (res.overview) setData(res.overview)
      setNotice(res.message)
    } finally {
      setBusy(false)
    }
  }

  const handleClosePos = async (botId: string, posId: string) => {
    if (busy) return
    setBusy(true)
    try {
      const res = await closeArenaPosition(botId, posId)
      if (res.overview) setData(res.overview)
      setNotice(res.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCloseAll = async (botId: string) => {
    if (busy) return
    setBusy(true)
    try {
      const res = await closeAllArenaPositions(botId)
      if (res.overview) setData(res.overview)
      setNotice(res.message)
    } finally {
      setBusy(false)
    }
  }

  const renderLeaderboard = () => {
    const rows = data?.leaderboard || []
    const botsMap = data?.bots || {}
    const top4 = rows.slice(0, 4)

    const profitBots = rows.filter((r) => r.roi_pct > 0)
    const lossBots = rows.filter((r) => r.roi_pct < 0)
    const totalOpenPos = rows.reduce((acc, r) => acc + (r.open_trades || 0), 0)
    const totalFloatingPnl = Object.values(botsMap).reduce((acc, b) => acc + (b.unrealized_pnl || 0), 0)
    const liveCandidates = rows.filter((r) => r.total_trades >= 8 && r.profit_factor >= 1.3 && r.roi_pct > 0)
    const healthiestBot =
      [...liveCandidates].sort((a, b) => (b.health_score || 0) - (a.health_score || 0) || b.profit_factor - a.profit_factor)[0] ||
      [...rows].filter((r) => r.total_trades >= 3 && r.roi_pct > 0).sort((a, b) => (b.health_score || 0) - (a.health_score || 0))[0] ||
      rows[0]

    const toggleSort = (key: typeof lbSortKey) => {
      if (lbSortKey === key) {
        setLbSortAsc((prev) => !prev)
      } else {
        setLbSortKey(key)
        setLbSortAsc(key === 'rank' || key === 'max_drawdown_pct')
      }
    }

    const q = lbSearch.trim().toLowerCase()
    const filteredRows = rows
      .filter((r) => {
        if (q && !r.name.toLowerCase().includes(q) && !r.badge.toLowerCase().includes(q) && !r.timeframe.toLowerCase().includes(q)) {
          return false
        }
        if (lbFilter === 'profit') return r.roi_pct > 0
        if (lbFilter === 'active') return r.open_trades > 0
        if (lbFilter === 'live_ready') return r.total_trades >= 8 && r.profit_factor >= 1.3 && r.roi_pct > 0
        if (lbFilter === 'loss') return r.roi_pct < 0
        return true
      })
      .sort((a, b) => {
        const va = Number((a as any)[lbSortKey] ?? 0)
        const vb = Number((b as any)[lbSortKey] ?? 0)
        return lbSortAsc ? va - vb : vb - va
      })

    const gradeBadgeCls = (grade?: string) => {
      if (grade === 'S') return 'bg-amber-400/20 text-amber-200 border-amber-400/60'
      if (grade === 'A') return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/50'
      if (grade === 'B') return 'bg-sky-500/20 text-sky-300 border-sky-500/40'
      if (grade === 'C') return 'bg-slate-700/60 text-slate-300 border-slate-600'
      return 'bg-rose-500/15 text-rose-300 border-rose-500/40'
    }

    const SortHead: React.FC<{ label: string; col: typeof lbSortKey; align?: 'left' | 'right' }> = ({
      label,
      col,
      align = 'right'
    }) => (
      <th
        onClick={() => toggleSort(col)}
        className={`px-3.5 py-2.5 cursor-pointer hover:text-white select-none transition-colors ${
          align === 'right' ? 'text-right' : 'text-left'
        } ${lbSortKey === col ? 'text-amber-300' : ''}`}
      >
        <span className="inline-flex items-center space-x-1">
          <span>{label}</span>
          <ArrowUpDown className="w-3 h-3 opacity-60" />
        </span>
      </th>
    )

    return (
      <div className="space-y-4">
        {/* Executive Overview KPI Strip */}
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
          <div
            onClick={() => rows[0] && setActiveTab(rows[0].id as ArenaTabId)}
            className="cursor-pointer bg-gradient-to-br from-amber-500/12 to-[#12161f] border border-amber-500/35 hover:border-amber-400/60 rounded-xl p-3.5 transition-all"
          >
            <div className="flex items-center justify-between text-[10px] font-mono uppercase text-amber-300/90 font-bold">
              <span>🏆 Pemimpin Klasemen</span>
              <span>#1</span>
            </div>
            <div className="text-sm font-bold text-white truncate mt-1">{rows[0]?.name || '-'}</div>
            <div className="flex items-baseline justify-between mt-1.5 font-mono">
              <span className="text-base font-black text-emerald-400">
                {rows[0] ? `${rows[0].roi_pct >= 0 ? '+' : ''}${rows[0].roi_pct.toFixed(2)}%` : '-'}
              </span>
              <span className="text-[11px] text-slate-400">
                ${rows[0]?.equity.toFixed(2) || '0.00'} • PF {rows[0]?.profit_factor.toFixed(2) || '0.00'}
              </span>
            </div>
          </div>

          <div
            onClick={() => healthiestBot && setActiveTab(healthiestBot.id as ArenaTabId)}
            className="cursor-pointer bg-gradient-to-br from-emerald-500/12 to-[#12161f] border border-emerald-500/35 hover:border-emerald-400/60 rounded-xl p-3.5 transition-all"
          >
            <div className="flex items-center justify-between text-[10px] font-mono uppercase text-emerald-300/90 font-bold">
              <span>💎 Kandidat Terkuat (Siap Live)</span>
              {healthiestBot?.grade && (
                <span className={`px-1.5 py-0.5 rounded border text-[9px] ${gradeBadgeCls(healthiestBot.grade)}`}>
                  Grade {healthiestBot.grade}
                </span>
              )}
            </div>
            <div className="text-sm font-bold text-white truncate mt-1">{healthiestBot?.name || '-'}</div>
            <div className="flex items-baseline justify-between mt-1.5 font-mono text-[11px]">
              <span className="text-emerald-400 font-black">PF {healthiestBot?.profit_factor.toFixed(2) || '0.00'}</span>
              <span className="text-slate-400">
                WR {healthiestBot?.win_rate_pct.toFixed(0) || 0}% • DD -{healthiestBot?.max_drawdown_pct.toFixed(1) || 0}%
              </span>
            </div>
          </div>

          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3.5">
            <div className="flex items-center justify-between text-[10px] font-mono uppercase text-slate-400 font-bold">
              <span>📈 Rasio Performa Arena</span>
              <span>{rows.length} Bot</span>
            </div>
            <div className="flex items-baseline space-x-2 mt-1 font-mono">
              <span className="text-base font-black text-emerald-400">{profitBots.length} Hijau</span>
              <span className="text-slate-600">/</span>
              <span className="text-sm font-bold text-rose-400">{lossBots.length} Merah</span>
            </div>
            <div className="mt-2 h-1.5 rounded-full bg-slate-800 overflow-hidden flex">
              <div
                className="h-full bg-emerald-500"
                style={{ width: `${rows.length ? Math.round((profitBots.length / rows.length) * 100) : 0}%` }}
              />
              <div
                className="h-full bg-rose-500"
                style={{ width: `${rows.length ? Math.round((lossBots.length / rows.length) * 100) : 0}%` }}
              />
            </div>
          </div>

          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3.5">
            <div className="flex items-center justify-between text-[10px] font-mono uppercase text-sky-300/90 font-bold">
              <span>⚡ Posisi Aktif Live</span>
              <span>{liveCandidates.length} Siap Live</span>
            </div>
            <div className="text-base font-mono font-black text-white mt-1">{totalOpenPos} Posisi Berjalan</div>
            <div className="text-[11px] font-mono mt-1">
              <span className="text-slate-400">Floating uPnL: </span>
              <span className={`font-bold ${totalFloatingPnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                {totalFloatingPnl >= 0 ? '+' : ''}${totalFloatingPnl.toFixed(2)}
              </span>
            </div>
          </div>
        </div>

        {/* Clean Top 4 Leaders Podium */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
          {top4.map((r) => {
            const theme = ACCENT_MAP[r.accent] || ACCENT_MAP.amber
            const Icon = theme.icon
            const roiPos = r.roi_pct >= 0
            return (
              <div
                key={r.id}
                onClick={() => setActiveTab(r.id as ArenaTabId)}
                className={`cursor-pointer rounded-xl bg-gradient-to-br ${theme.glow} bg-[#131823] border ${theme.border} p-4 hover:brightness-110 transition-all relative overflow-hidden`}
              >
                <div className="flex items-start justify-between gap-2 mb-3">
                  <div className="flex items-center space-x-2 min-w-0">
                    <span className="text-xs font-mono font-black px-2 py-0.5 rounded bg-slate-900/90 border border-slate-700 text-amber-300">
                      #{r.rank}
                    </span>
                    <Icon className="w-4 h-4 shrink-0 text-slate-200" />
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-white truncate">{r.name}</div>
                      <div className="text-[10px] font-mono text-slate-400 flex items-center space-x-1.5">
                        <span className="truncate">{r.badge} • {r.step_info}</span>
                        <span
                          className="inline-flex items-center space-x-0.5 text-sky-300/90 shrink-0"
                          title={formatStartTooltip(r.started_at)}
                        >
                          <Clock className="w-2.5 h-2.5" />
                          <span>{formatBotDuration(r.running_seconds)}</span>
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center space-x-1 shrink-0">
                    {r.grade && (
                      <span className={`text-[9px] font-mono font-black px-1.5 py-0.5 rounded border ${gradeBadgeCls(r.grade)}`}>
                        {r.grade}
                      </span>
                    )}
                    <span
                      className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded border ${
                        r.enabled
                          ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                          : 'bg-slate-800 text-slate-400 border-slate-700'
                      }`}
                    >
                      {r.enabled ? 'RUN' : 'OFF'}
                    </span>
                  </div>
                </div>

                <div className="flex items-baseline justify-between mb-2">
                  <div>
                    <div className="text-[10px] text-slate-400">Equity Saat Ini</div>
                    <div className="text-lg font-mono font-black text-white">${r.equity.toFixed(2)}</div>
                  </div>
                  <div className="text-right">
                    <div className="text-[10px] text-slate-400">ROI / Net PnL</div>
                    <div className={`text-sm font-mono font-black ${roiPos ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {roiPos ? '+' : ''}{r.roi_pct.toFixed(2)}% ({r.net_pnl >= 0 ? '+' : ''}${r.net_pnl.toFixed(2)})
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-1 pt-2.5 border-t border-slate-800/80 text-center">
                  <div>
                    <div className="text-[9px] text-slate-500">Win Rate</div>
                    <div className="text-[11px] font-mono font-bold text-slate-200">{r.win_rate_pct.toFixed(0)}%</div>
                  </div>
                  <div>
                    <div className="text-[9px] text-slate-500">PF</div>
                    <div className="text-[11px] font-mono font-bold text-amber-300">{r.profit_factor.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-[9px] text-slate-500">Max DD</div>
                    <div className="text-[11px] font-mono font-bold text-rose-300">-{r.max_drawdown_pct.toFixed(1)}%</div>
                  </div>
                  <div>
                    <div className="text-[9px] text-slate-500">Tr/Aktif</div>
                    <div className="text-[11px] font-mono font-bold text-sky-300">{r.total_trades}/{r.open_trades}</div>
                  </div>
                </div>
              </div>
            )
          })}
        </div>

        {/* Full Head-to-Head Ranking Table with Search, Filter & Column Sorting */}
        <div className="bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-[#253044] flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
            <div className="flex items-center space-x-2">
              <Trophy className="w-4 h-4 text-amber-400 shrink-0" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-white">
                Papan Peringkat Head-to-Head ({filteredRows.length}/{rows.length} Bot)
              </h3>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Filter Pills */}
              <div className="flex items-center flex-wrap gap-1 text-[10px] font-mono">
                {([
                  ['all', `Semua (${rows.length})`],
                  ['profit', `🟢 Profit (${profitBots.length})`],
                  ['active', `⚡ Aktif (${rows.filter((r) => r.open_trades > 0).length})`],
                  ['live_ready', `🏆 Siap Live (${liveCandidates.length})`],
                  ['loss', `🔴 Minus (${lossBots.length})`]
                ] as const).map(([key, lbl]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setLbFilter(key)}
                    className={`px-2 py-1 rounded-md border cursor-pointer transition-all ${
                      lbFilter === key
                        ? 'bg-sky-500/20 border-sky-400/60 text-sky-200 font-bold'
                        : 'bg-[#161c28] border-slate-800 text-slate-400 hover:text-white'
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>

              {/* Search Box */}
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={lbSearch}
                  onChange={(e) => setLbSearch(e.target.value)}
                  placeholder="Cari bot / TF..."
                  className="bg-[#0d1118] border border-slate-700 focus:border-sky-500/60 outline-none rounded-lg pl-7 pr-2.5 py-1 text-[11px] font-mono text-white w-40"
                />
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-[#161c28] text-[10px] font-mono uppercase text-slate-400 border-b border-[#253044]">
                <tr>
                  <SortHead label="Rank" col="rank" align="left" />
                  <th className="px-3.5 py-2.5">Bot & Strategi</th>
                  <th className="px-3.5 py-2.5">Status</th>
                  <SortHead label="Durasi" col="running_seconds" />
                  <SortHead label="Grade" col="health_score" />
                  <SortHead label="Equity" col="equity" />
                  <SortHead label="ROI %" col="roi_pct" />
                  <SortHead label="Net PnL" col="net_pnl" />
                  <SortHead label="Win Rate" col="win_rate_pct" />
                  <SortHead label="PF" col="profit_factor" />
                  <SortHead label="Max DD" col="max_drawdown_pct" />
                  <th className="px-3.5 py-2.5 text-right">Aksi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 font-mono">
                {filteredRows.length === 0 ? (
                  <tr>
                    <td colSpan={12} className="px-4 py-8 text-center text-xs text-slate-500 font-sans">
                      Tidak ada bot yang cocok dengan filter pencarian.
                    </td>
                  </tr>
                ) : (
                  filteredRows.map((r) => {
                    const theme = ACCENT_MAP[r.accent] || ACCENT_MAP.amber
                    return (
                      <tr key={r.id} className="hover:bg-[#182030]/70 transition-colors">
                        <td className="px-3.5 py-2.5 font-black text-amber-300">#{r.rank}</td>
                        <td
                          onClick={() => setActiveTab(r.id as ArenaTabId)}
                          className="px-3.5 py-2.5 cursor-pointer group"
                        >
                          <div className="font-sans font-bold text-white group-hover:text-sky-300 transition-colors flex items-center space-x-1.5">
                            <span>{r.name}</span>
                            {r.open_trades > 0 && (
                              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 border border-sky-500/40">
                                {r.open_trades} Aktif
                              </span>
                            )}
                          </div>
                          <div className="flex items-center space-x-1.5 mt-0.5">
                            <span className={`text-[9px] px-1.5 py-0.5 rounded border ${theme.badge}`}>{r.badge}</span>
                            <span className="text-[10px] text-slate-400">{r.step_info}</span>
                          </div>
                        </td>
                        <td className="px-3.5 py-2.5">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleToggleBot(r.id, !r.enabled)}
                            title={r.enabled ? 'Klik untuk jeda bot' : 'Klik untuk nyalakan bot'}
                            className={`text-[10px] font-bold px-2 py-0.5 rounded border cursor-pointer transition-all disabled:opacity-50 ${
                              r.enabled
                                ? 'bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border-emerald-500/40'
                                : 'bg-slate-800 hover:bg-slate-700 text-slate-400 border-slate-700'
                            }`}
                          >
                            {r.enabled ? '● RUN' : '○ OFF'}
                          </button>
                        </td>
                        <td
                          className="px-3.5 py-2.5 text-right whitespace-nowrap text-slate-300"
                          title={formatStartTooltip(r.started_at)}
                        >
                          <span className="inline-flex items-center space-x-1 text-[11px]">
                            <Clock className="w-3 h-3 text-sky-400/80" />
                            <span>{formatBotDuration(r.running_seconds)}</span>
                          </span>
                        </td>
                        <td className="px-3.5 py-2.5 text-right">
                          <span
                            className={`text-[10px] font-black px-2 py-0.5 rounded border ${gradeBadgeCls(r.grade)}`}
                            title={`Health Score: ${r.health_score ?? 0}/100`}
                          >
                            {r.grade || '-'}
                          </span>
                        </td>
                        <td className="px-3.5 py-2.5 text-right font-bold text-white">${r.equity.toFixed(2)}</td>
                        <td className={`px-3.5 py-2.5 text-right font-bold ${r.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {r.roi_pct >= 0 ? '+' : ''}{r.roi_pct.toFixed(2)}%
                        </td>
                        <td className={`px-3.5 py-2.5 text-right font-bold ${r.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {r.net_pnl >= 0 ? '+' : ''}${r.net_pnl.toFixed(2)}
                        </td>
                        <td className="px-3.5 py-2.5 text-right text-slate-200">{r.win_rate_pct.toFixed(1)}% ({r.total_trades})</td>
                        <td className="px-3.5 py-2.5 text-right text-amber-300">{r.profit_factor.toFixed(2)}</td>
                        <td className="px-3.5 py-2.5 text-right text-rose-300">-{r.max_drawdown_pct.toFixed(1)}%</td>
                        <td className="px-3.5 py-2.5 text-right whitespace-nowrap space-x-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setAnalyticsBotId(r.id)
                              setActiveTab('analytics')
                            }}
                            className="px-2.5 py-1 rounded bg-violet-500/20 hover:bg-violet-500/35 border border-violet-400/45 text-violet-200 text-[11px] font-sans font-bold cursor-pointer"
                          >
                            📊 Analisis
                          </button>
                          <button
                            type="button"
                            onClick={() => setActiveTab(r.id as ArenaTabId)}
                            className="px-2.5 py-1 rounded bg-sky-600/25 hover:bg-sky-600/40 border border-sky-500/40 text-sky-300 text-[11px] font-sans font-bold cursor-pointer"
                          >
                            Dashboard →
                          </button>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    )
  }

  const renderBotDashboard = (bot: ArenaBotDetail) => {
    const theme = ACCENT_MAP[bot.accent] || ACCENT_MAP.amber
    const Icon = theme.icon
    const isRunning = Boolean(bot.config.enabled)
    const kpi = bot.kpi
    const st = bot.strategy_state

    return (
      <div className="space-y-4">
        {/* Bot Header Banner */}
        <div className={`rounded-xl bg-gradient-to-r ${theme.glow} bg-[#131823] border ${theme.border} p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3`}>
          <div className="flex items-start space-x-3">
            <div className={`p-2.5 rounded-xl border ${theme.badge}`}>
              <Icon className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center flex-wrap gap-2">
                <h2 className="text-base font-bold text-white">{bot.name}</h2>
                <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border ${theme.badge}`}>
                  TF {bot.config.timeframe} • {bot.config.leverage}x
                </span>
                <span
                  className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border ${
                    isRunning
                      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40 animate-pulse'
                      : 'bg-slate-800 text-slate-400 border-slate-700'
                  }`}
                >
                  {isRunning ? 'RUNNING 24/7' : 'STANDBY'}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                  {bot.step_label} • Risk Aktif: {bot.effective_risk_pct}%
                </span>
                <span
                  className="inline-flex items-center space-x-1 text-[10px] font-mono px-2 py-0.5 rounded bg-sky-500/10 border border-sky-500/35 text-sky-300"
                  title={formatStartTooltip(bot.started_at)}
                >
                  <Clock className="w-3 h-3" />
                  <span>Berjalan {formatBotDuration(bot.running_seconds)}</span>
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-1">{bot.description}</p>
            </div>
          </div>

          <div className="flex items-center flex-wrap gap-2 shrink-0">
            <button
              type="button"
              onClick={() => handleToggleBot(bot.id, !isRunning)}
              disabled={busy}
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer disabled:opacity-50 ${
                isRunning
                  ? 'bg-rose-600/90 hover:bg-rose-500 text-white'
                  : 'bg-emerald-600 hover:bg-emerald-500 text-white'
              }`}
            >
              <Power className="w-3.5 h-3.5" />
              <span>{isRunning ? 'Matikan Bot' : 'Nyalakan Bot'}</span>
            </button>
            <button
              type="button"
              onClick={() => setSubView('backtest')}
              className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/50 text-amber-200 text-xs font-bold cursor-pointer"
            >
              <FlaskConical className="w-3.5 h-3.5" />
              <span>Backtest 3–6 Bln</span>
            </button>
            <button
              type="button"
              onClick={() => handleScanSingle(bot.id)}
              disabled={busy}
              className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-[#1d2536] hover:bg-[#263147] border border-[#32405c] text-slate-200 text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5 text-sky-400" />
              <span>Scan Sekarang</span>
            </button>
            {bot.positions.length > 0 && (
              <button
                type="button"
                onClick={() => handleCloseAll(bot.id)}
                disabled={busy}
                className="flex items-center space-x-1 px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 text-xs font-semibold cursor-pointer disabled:opacity-50"
              >
                <XCircle className="w-3.5 h-3.5" />
                <span>Tutup Semua ({bot.positions.length})</span>
              </button>
            )}
          </div>
        </div>

        {/* Circuit Breaker Alert */}
        {bot.daily_stats.circuit_breaker_tripped && (
          <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-500/50 text-rose-200 text-xs flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center space-x-2">
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
              <span>
                <strong>CIRCUIT BREAKER AKTIF:</strong> {bot.daily_stats.circuit_breaker_reason} Entry dijeda hari ini &amp; otomatis aktif lagi besok (00:00 UTC / 07:00 WIB).
              </span>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleToggleBot(bot.id, true)}
              className="px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/35 border border-rose-400/50 text-rose-100 text-[11px] font-bold transition-colors cursor-pointer shrink-0"
            >
              Lanjut Hari Ini
            </button>
          </div>
        )}

        {/* Strategy Progress Ladder for Snowball / Martingale */}
        {(bot.strategy_type === 'snowball_anti_martingale' || bot.strategy_type === 'martingale_recovery') && (
          <div className="bg-[#12161f] border border-[#253044] rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <div className="text-[11px] font-bold text-white uppercase tracking-wider">
                {bot.strategy_type === 'snowball_anti_martingale'
                  ? `❄️ Tangga Snowball (Target Jackpot ${bot.config.max_steps} Win Beruntun • Pengali ${bot.config.multiplier}x)`
                  : `🎲 Tangga Martingale Terkontrol (Hard-Cap Max ${bot.config.max_steps} Step • Pengali ${bot.config.multiplier}x)`}
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                {bot.strategy_type === 'snowball_anti_martingale'
                  ? `Jackpot Tercapai: ${st.jackpots_hit}x • Streak Terbaik: ${st.best_streak} Win`
                  : `Hard-Reset Tercapai: ${st.hard_resets}x • Streak Menang Terbaik: ${st.best_streak} Win`}
              </div>
            </div>
            <div className="flex items-center space-x-1.5">
              {Array.from({ length: Math.max(1, bot.config.max_steps) }).map((_, idx) => {
                const stepNum = idx + 1
                const isCur = stepNum === st.current_step
                const isDone = stepNum < st.current_step
                const stepRisk = (bot.config.risk_per_trade_pct * Math.pow(bot.config.multiplier, idx)).toFixed(1)
                return (
                  <div
                    key={stepNum}
                    className={`px-2.5 py-1.5 rounded-lg border text-center font-mono ${
                      isCur
                        ? theme.tabActive + ' ring-1 ring-white/20'
                        : isDone
                        ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
                        : 'bg-[#0d1118] border-slate-800 text-slate-500'
                    }`}
                  >
                    <div className="text-[9px] font-bold">STEP {stepNum}</div>
                    <div className="text-[11px] font-black">{stepRisk}%</div>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {/* OMEGA Glass-Box Self-Learning AI Brain Panel */}
        {bot.omega_brain && (
          <div className="bg-gradient-to-br from-[#0e1a24] via-[#12161f] to-[#0f1722] border border-cyan-500/40 rounded-xl p-4 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2">
                <Cpu className="w-4 h-4 text-cyan-300" />
                <span className="text-xs font-black uppercase tracking-wider text-cyan-200">
                  Glass-Box Self-Learning Brain (Online-ML Live Telemetry)
                </span>
              </div>
              <div className="flex items-center flex-wrap gap-2 text-[10px] font-mono">
                <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-200">
                  Siklus Belajar: {bot.omega_brain.learning_updates}x
                </span>
                <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-200">
                  Quarter-Kelly: {bot.omega_brain.kelly_risk_pct.toFixed(2)}%
                </span>
                <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/40 text-sky-200">
                  Portfolio Heat: {bot.omega_brain.portfolio_heat_pct.toFixed(1)}% / {bot.omega_brain.max_heat_pct}%
                </span>
                <span
                  className={`px-2 py-0.5 rounded border ${
                    bot.omega_brain.survival_mode
                      ? 'bg-rose-500/20 border-rose-400/50 text-rose-200'
                      : 'bg-slate-800/80 border-slate-700 text-slate-300'
                  }`}
                >
                  {bot.omega_brain.survival_mode ? '🛡️ SURVIVAL MODE' : '✅ NORMAL MODE'}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
              {/* Live 5-Alpha Adaptive Weights */}
              <div className="bg-[#0b0f17]/90 border border-slate-800 rounded-lg p-3 space-y-2">
                <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                  Bobot Adaptif 5 Alpha (Naik saat WIN • Turun saat LOSS)
                </div>
                {bot.omega_brain.alphas.map((a) => {
                  const pct = Math.min(100, Math.max(12, (a.weight / 2.4) * 100))
                  const delta = a.weight - a.prior
                  return (
                    <div key={a.id} className="space-y-1">
                      <div className="flex items-center justify-between text-[11px] font-mono">
                        <span className="text-slate-200">{a.label}</span>
                        <div className="flex items-center space-x-2">
                          <span className="text-[10px] text-slate-500">{a.wins}W/{a.losses}L</span>
                          <span className={`font-bold ${delta >= 0 ? 'text-cyan-300' : 'text-amber-300'}`}>
                            {a.weight.toFixed(2)}x
                          </span>
                        </div>
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-emerald-400 transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>

              {/* Per-Coin Trust & Auto-Blacklist Matrix */}
              <div className="bg-[#0b0f17]/90 border border-slate-800 rounded-lg p-3 flex flex-col justify-between space-y-2.5">
                <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                  Memori Kepercayaan Per-Koin (Auto-Throttle Koin Boncos)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {bot.omega_brain.coins.map((c) => {
                    const cls = c.throttled
                      ? 'bg-rose-500/20 border-rose-500/50 text-rose-200'
                      : c.trust_score >= 68
                      ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                      : c.trust_score >= 55
                      ? 'bg-sky-500/15 border-sky-500/35 text-sky-200'
                      : 'bg-amber-500/15 border-amber-500/40 text-amber-200'
                    return (
                      <div key={c.symbol} className={`px-2 py-1 rounded-md border text-[10px] font-mono ${cls}`}>
                        <span className="font-bold">{c.symbol.replace('USDT', '')}</span>{' '}
                        <span>{c.trust_score.toFixed(0)}%</span>{' '}
                        <span>{c.throttled ? '⛔' : c.trust_score >= 68 ? '✅' : ''}</span>
                      </div>
                    )
                  })}
                </div>
                <div className="text-[11px] font-mono text-cyan-200/90 bg-cyan-950/30 border border-cyan-500/20 rounded px-2.5 py-1.5">
                  {bot.omega_brain.last_learn_note}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* KPI Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2.5">
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Equity</div>
            <div className="text-sm font-mono font-black text-white">${bot.equity.toFixed(2)}</div>
            <div className="text-[10px] font-mono text-slate-500">Free ${bot.wallet_usdt.toFixed(1)}</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">ROI %</div>
            <div className={`text-sm font-mono font-black ${kpi.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
              {kpi.roi_pct >= 0 ? '+' : ''}{kpi.roi_pct.toFixed(2)}%
            </div>
            <div className="text-[10px] font-mono text-slate-500">Modal ${bot.initial_balance}</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Net PnL</div>
            <div className={`text-sm font-mono font-black ${kpi.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
              {kpi.net_pnl >= 0 ? '+' : ''}${kpi.net_pnl.toFixed(2)}
            </div>
            <div className="text-[10px] font-mono text-slate-500">uPnL {bot.unrealized_pnl >= 0 ? '+' : ''}${bot.unrealized_pnl.toFixed(2)}</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Win Rate</div>
            <div className="text-sm font-mono font-black text-sky-300">{kpi.win_rate_pct.toFixed(1)}%</div>
            <div className="text-[10px] font-mono text-slate-500">{kpi.wins}W / {kpi.losses}L</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Realized R:R</div>
            <div className="text-sm font-mono font-black text-white">1 : {kpi.realized_rr.toFixed(2)}</div>
            <div className="text-[10px] font-mono text-slate-500">+${kpi.avg_win} / -${kpi.avg_loss}</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Profit Factor</div>
            <div className="text-sm font-mono font-black text-amber-300">{kpi.profit_factor.toFixed(2)}</div>
            <div className="text-[10px] font-mono text-slate-500">{kpi.total_trades} closed</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Total Fee</div>
            <div className="text-sm font-mono font-black text-slate-300">${kpi.total_fees.toFixed(2)}</div>
            <div className="text-[10px] font-mono text-slate-500">{bot.config.order_type}</div>
          </div>
          <div className="bg-[#12161f] border border-[#253044] rounded-lg p-3">
            <div className="text-[10px] text-slate-400">Max Drawdown</div>
            <div className="text-sm font-mono font-black text-rose-400">-{kpi.max_drawdown_pct.toFixed(2)}%</div>
            <div className="text-[10px] font-mono text-slate-500">Limit -{bot.config.daily_loss_limit_pct}%/hr</div>
          </div>
        </div>

        {/* Sub-Tabs inside Bot Dashboard */}
        <div className="flex items-center flex-wrap gap-2 border-b border-[#253044] pb-2">
          <button
            type="button"
            onClick={() => setSubView('overview')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'overview'
                ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Activity className="w-3.5 h-3.5" />
            <span>Posisi Aktif ({bot.positions.length}) & Log Live</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('analytics')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'analytics'
                ? 'bg-violet-500/20 text-violet-200 border border-violet-400/50'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            <span>Analisis Performa Detail</span>
            {bot.analytics?.grade && bot.analytics.grade !== 'N/A' && (
              <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-violet-500/25 text-violet-100">
                {bot.analytics.grade}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setSubView('journal')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'journal'
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Jurnal Trade ({bot.journal.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('chart')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'chart'
                ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/50'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <LineChart className="w-3.5 h-3.5" />
            <span>Chart Riwayat Bot</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('backtest')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'backtest'
                ? 'bg-amber-500/25 text-amber-200 border border-amber-400/60'
                : 'text-amber-300/80 hover:text-white'
            }`}
          >
            <FlaskConical className="w-3.5 h-3.5" />
            <span>Backtest 3–6 Bln</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('settings')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer ${
              subView === 'settings'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>Pengaturan & Reset Modal</span>
          </button>
        </div>

        {/* Sub-View 1: Active Positions + Logs */}
        {subView === 'overview' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Active Positions */}
            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
              <div className="flex items-center justify-between mb-3">
                <h4 className="text-xs font-bold uppercase tracking-wider text-white flex items-center space-x-1.5">
                  <TrendingUp className="w-4 h-4 text-emerald-400" />
                  <span>Posisi Aktif ({bot.positions.length}/{bot.config.max_concurrent_positions})</span>
                </h4>
              </div>
              {bot.positions.length === 0 ? (
                <div className="text-center py-8 text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
                  Belum ada posisi terbuka. Bot sedang memindai market TF {bot.config.timeframe} tiap 35 detik.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {bot.positions.map((p) => {
                    const isLong = p.side === 'LONG'
                    const posPnl = p.unrealized_pnl >= 0
                    return (
                      <div key={p.id} className="bg-[#0d1118] border border-slate-800 rounded-lg p-3 space-y-2">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center space-x-2">
                            <span className="font-mono font-black text-sm text-white">{p.symbol}</span>
                            <span
                              className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded ${
                                isLong ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                              }`}
                            >
                              {p.side} {p.leverage}x
                            </span>
                            <span className="text-[10px] font-mono text-slate-400">{p.step_label}</span>
                            {p.status === 'NEW' && (
                              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40">
                                📌 LIMIT PENDING
                              </span>
                            )}
                            {p.partial_tp_done && (
                              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                                💰 PARTIAL 50% (+${(p.partial_realized_pnl || 0).toFixed(2)})
                              </span>
                            )}
                            {p.trailing_active ? (
                              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-orange-500/20 text-orange-300 border border-orange-500/40">
                                📈 TRAILING
                              </span>
                            ) : p.be_moved ? (
                              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 border border-sky-500/40">
                                SL+ BE
                              </span>
                            ) : null}
                          </div>
                          <div className={`font-mono text-xs font-black ${posPnl ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {posPnl ? '+' : ''}${p.unrealized_pnl.toFixed(2)} ({p.roe_pct >= 0 ? '+' : ''}{p.roe_pct.toFixed(1)}%)
                          </div>
                        </div>

                        <div className="grid grid-cols-4 gap-2 text-[11px] font-mono">
                          <div>
                            <div className="text-[9px] text-slate-500">Entry</div>
                            <div className="text-slate-200">${formatPrice(p.entry_price)}</div>
                          </div>
                          <div>
                            <div className="text-[9px] text-slate-500">Mark</div>
                            <div className="text-sky-300">${formatPrice(p.mark_price)}</div>
                          </div>
                          <div>
                            <div className="text-[9px] text-rose-400">Stop Loss</div>
                            <div className="text-rose-300">${formatPrice(p.stop_loss)}</div>
                          </div>
                          <div>
                            <div className="text-[9px] text-emerald-400">Take Profit</div>
                            <div className="text-emerald-300">${formatPrice(p.take_profit)}</div>
                          </div>
                        </div>

                        <div className="flex items-center justify-between pt-2 border-t border-slate-800/80">
                          <span className="text-[10px] text-slate-400 truncate max-w-[60%]">{p.reason}</span>
                          <div className="flex items-center space-x-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setReplayTradeId(`open_${p.id}`)
                                setSubView('chart')
                              }}
                              className="px-2 py-1 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[10px] font-bold cursor-pointer"
                              title="Lihat posisi ini di Panel Chart Khusus Bot"
                            >
                              📈 Chart Bot
                            </button>
                            <button
                              type="button"
                              onClick={() => handleClosePos(bot.id, p.id)}
                              disabled={busy}
                              className="px-2 py-1 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 text-[10px] font-bold cursor-pointer"
                            >
                              Tutup
                            </button>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>

            {/* Live Activity Logs */}
            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4">
              <h4 className="text-xs font-bold uppercase tracking-wider text-white mb-3 flex items-center space-x-1.5">
                <Activity className="w-4 h-4 text-sky-400" />
                <span>Log Aktivitas {bot.name}</span>
              </h4>
              <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-1 font-mono text-[11px]">
                {bot.logs.map((lg) => (
                  <div key={lg.id} className="p-2 rounded bg-[#0d1118] border border-slate-800/70 flex items-start space-x-2">
                    <span className="text-slate-500 shrink-0">[{lg.time_str}]</span>
                    <span
                      className={
                        lg.level === 'SUCCESS'
                          ? 'text-emerald-300'
                          : lg.level === 'WARN'
                          ? 'text-amber-300'
                          : lg.level === 'ERROR'
                          ? 'text-rose-400'
                          : 'text-slate-300'
                      }
                    >
                      {lg.message}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Sub-View 1B: Deep Per-Bot Performance Analytics */}
        {subView === 'analytics' && (
          <BotDetailAnalyticsView bot={bot} onSelectSymbol={onSelectSymbol} />
        )}

        {/* Sub-View 2: Independent Journal */}
        {subView === 'journal' && (
          <div className="bg-[#12161f] border border-[#253044] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#253044] flex items-center justify-between">
              <span className="text-xs font-bold text-white">Riwayat Trade Tertutup — {bot.name}</span>
              <button
                type="button"
                onClick={() => handleClearJournal(bot.id)}
                disabled={busy}
                className="flex items-center space-x-1 px-2.5 py-1 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 text-[11px] font-bold cursor-pointer"
              >
                <Trash2 className="w-3 h-3" />
                <span>Bersihkan Jurnal</span>
              </button>
            </div>
            {bot.journal.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">Belum ada trade yang selesai ditutup.</div>
            ) : (
              <div className="overflow-x-auto max-h-[420px]">
                <table className="w-full text-[11px] font-mono text-left">
                  <thead className="bg-[#161c28] text-[10px] uppercase text-slate-400 sticky top-0">
                    <tr>
                      <th className="px-3 py-2">Waktu</th>
                      <th className="px-3 py-2">Pair</th>
                      <th className="px-3 py-2">Step</th>
                      <th className="px-3 py-2 text-right">Entry</th>
                      <th className="px-3 py-2 text-right">Exit</th>
                      <th className="px-3 py-2 text-right">Fee</th>
                      <th className="px-3 py-2 text-right">Net PnL</th>
                      <th className="px-3 py-2 text-right">ROE</th>
                      <th className="px-3 py-2">Alasan</th>
                      <th className="px-3 py-2 text-right">Chart</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {bot.journal.map((j) => (
                      <tr key={j.id} className="hover:bg-[#182030]/60">
                        <td className="px-3 py-2 text-slate-400">{j.closed_at_str}</td>
                        <td className="px-3 py-2">
                          <span className="font-bold text-white">{j.symbol}</span>{' '}
                          <span className={j.side === 'LONG' ? 'text-emerald-400' : 'text-rose-400'}>{j.side}</span>
                        </td>
                        <td className="px-3 py-2 text-slate-300">{j.step_label}</td>
                        <td className="px-3 py-2 text-right text-slate-300">${formatPrice(j.entry_price)}</td>
                        <td className="px-3 py-2 text-right text-slate-300">${formatPrice(j.close_price)}</td>
                        <td className="px-3 py-2 text-right text-slate-400">-${j.fee.toFixed(2)}</td>
                        <td className={`px-3 py-2 text-right font-bold ${j.realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {j.realized_pnl >= 0 ? '+' : ''}${j.realized_pnl.toFixed(2)}
                        </td>
                        <td className={`px-3 py-2 text-right ${j.roe_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {j.roe_pct >= 0 ? '+' : ''}{j.roe_pct.toFixed(1)}%
                        </td>
                        <td className="px-3 py-2 font-sans text-slate-400">{j.close_reason}</td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              setReplayTradeId(`live_${j.id}`)
                              setSubView('chart')
                            }}
                            className="inline-flex items-center space-x-1 px-2 py-0.5 rounded bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/45 text-cyan-200 text-[10px] font-sans font-bold cursor-pointer"
                          >
                            <LineChart className="w-3 h-3" />
                            <span>Replay</span>
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* Sub-View 2B: Dedicated Isolated Bot Trade History Chart Panel */}
        {subView === 'chart' && (
          <BotTradeChartPanel
            bot={bot}
            backtestTrades={backtestByBot[bot.id]?.trades || []}
            initialSelectedTradeId={replayTradeId}
          />
        )}

        {/* Sub-View 2C: Historical 3-6 Month Walk-Forward Backtest Panel */}
        {subView === 'backtest' && (
          <BotBacktestPanel
            bot={bot}
            result={backtestByBot[bot.id] || null}
            onResult={(res) => setBacktestByBot((prev) => ({ ...prev, [bot.id]: res }))}
            onReplayTrade={(t) => {
              setReplayTradeId(`bt_${t.id}`)
              setSubView('chart')
            }}
          />
        )}

        {/* Sub-View 3: Per-Bot Settings & Reset Wallet */}
        {subView === 'settings' && form && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-4">
              <h4 className="text-xs font-bold uppercase tracking-wider text-white">Pengaturan Strategi — {bot.name}</h4>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Timeframe</span>
                  <select
                    value={form.timeframe}
                    onChange={(e) => setForm({ ...form, timeframe: e.target.value as any })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  >
                    <option value="1m">1m (Ekstrem)</option>
                    <option value="3m">3m (Turbo)</option>
                    <option value="5m">5m (Scalp Ideal)</option>
                    <option value="15m">15m (Stabil)</option>
                    <option value="1h">1h (Macro Swing)</option>
                    <option value="4h">4h (Position Swing)</option>
                  </select>
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Base Risk / Trade (%)</span>
                  <input
                    type="number"
                    step="0.5"
                    min="0.2"
                    max="25"
                    value={form.risk_per_trade_pct}
                    onChange={(e) => setForm({ ...form, risk_per_trade_pct: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Leverage (x)</span>
                  <input
                    type="number"
                    min="1"
                    max="50"
                    value={form.leverage}
                    onChange={(e) => setForm({ ...form, leverage: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Target Net R:R</span>
                  <input
                    type="number"
                    step="0.05"
                    min="1.0"
                    max="10.0"
                    value={form.min_rr}
                    onChange={(e) => setForm({ ...form, min_rr: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Max Posisi Bersamaan</span>
                  <input
                    type="number"
                    min="1"
                    max="6"
                    value={form.max_concurrent_positions}
                    onChange={(e) => setForm({ ...form, max_concurrent_positions: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Daily Loss Limit (%)</span>
                  <input
                    type="number"
                    min="1"
                    max="50"
                    value={form.daily_loss_limit_pct}
                    onChange={(e) => setForm({ ...form, daily_loss_limit_pct: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400">Cooldown / Pair (Menit)</span>
                  <input
                    type="number"
                    min="1"
                    max="240"
                    value={form.cooldown_minutes}
                    onChange={(e) => setForm({ ...form, cooldown_minutes: Number(e.target.value) })}
                    className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                  />
                </label>

                {(bot.strategy_type === 'snowball_anti_martingale' || bot.strategy_type === 'martingale_recovery') && (
                  <>
                    <label className="space-y-1">
                      <span className="text-[11px] text-slate-400">Pengali Lot (Multiplier)</span>
                      <input
                        type="number"
                        step="0.1"
                        min="1.0"
                        max="3.0"
                        value={form.multiplier}
                        onChange={(e) => setForm({ ...form, multiplier: Number(e.target.value) })}
                        className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                      />
                    </label>

                    <label className="space-y-1">
                      <span className="text-[11px] text-slate-400">
                        {bot.strategy_type === 'snowball_anti_martingale' ? 'Target Streak Jackpot' : 'Max Step Hard-Cap'}
                      </span>
                      <input
                        type="number"
                        min="2"
                        max="6"
                        value={form.max_steps}
                        onChange={(e) => setForm({ ...form, max_steps: Number(e.target.value) })}
                        className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-2.5 py-1.5 text-white font-mono"
                      />
                    </label>
                  </>
                )}
              </div>

              <label className="block space-y-1 text-xs">
                <span className="text-[11px] text-slate-400">Watchlist Koin (pisahkan koma)</span>
                <input
                  type="text"
                  value={watchlistText}
                  onChange={(e) => setWatchlistText(e.target.value)}
                  className="w-full bg-[#0d1118] border border-slate-700 rounded-lg px-3 py-1.5 text-white font-mono"
                />
              </label>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
                <div className="space-y-1.5">
                  <label className="flex items-center space-x-2 text-xs text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(form.partial_tp_enabled)}
                      onChange={(e) => setForm({ ...form, partial_tp_enabled: e.target.checked })}
                      className="rounded border-slate-600"
                    />
                    <span>Partial TP 50% di +{form.partial_tp_r ?? 1.2}R (amankan setengah profit lalu SL+ BE)</span>
                  </label>
                  <label className="flex items-center space-x-2 text-xs text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.auto_be_enabled}
                      onChange={(e) => setForm({ ...form, auto_be_enabled: e.target.checked })}
                      className="rounded border-slate-600"
                    />
                    <span>Auto-Breakeven SL+ (+0.16% setelah profit {form.auto_be_r_trigger}R)</span>
                  </label>
                </div>

                <button
                  type="button"
                  onClick={() => handleSaveConfig(bot.id)}
                  disabled={busy}
                  className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold cursor-pointer disabled:opacity-50 shrink-0"
                >
                  Simpan Pengaturan
                </button>
              </div>
            </div>

            {/* Reset Modal Card */}
            <div className="bg-[#12161f] border border-[#253044] rounded-xl p-4 space-y-3 h-fit">
              <h4 className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center space-x-1.5">
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reset Saldo Khusus Bot Ini</span>
              </h4>
              <p className="text-[11px] text-slate-400">
                Mereset saldo virtual, posisi aktif, streak/step, dan jurnal khusus untuk <strong>{bot.name}</strong> saja tanpa mengganggu bot lainnya.
              </p>
              <div className="flex items-center space-x-2">
                <input
                  type="number"
                  min="10"
                  value={resetAmt}
                  onChange={(e) => setResetAmt(e.target.value)}
                  className="flex-1 bg-[#0d1118] border border-slate-700 rounded-lg px-3 py-1.5 text-white font-mono text-xs"
                />
                <button
                  type="button"
                  onClick={() => handleResetBot(bot.id)}
                  disabled={busy}
                  className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  Reset $
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="w-full h-full flex flex-col bg-[#0b0e14] text-slate-200 overflow-hidden select-none">
      {/* Top Arena Header (Primary Bot Trading Home) */}
      <div className="px-5 py-3 bg-[#111621] border-b border-[#253044] flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-amber-500 to-yellow-300 flex items-center justify-center shadow-md shadow-amber-500/20 shrink-0">
            <Trophy className="w-4.5 h-4.5 text-slate-950" />
          </div>
          <div>
            <h1 className="text-sm font-black tracking-wide text-white">
              Bot Arena Control Center — {(data?.leaderboard?.length || 37)} Bot Independen
            </h1>
            <p className="text-[11px] text-slate-400">
              Semua bot berjalan otomatis 24/7 secara terpisah dengan modal virtual masing-masing &amp; hitungan fee asli Binance Futures
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-2">
          <button
            type="button"
            onClick={onBackToChart}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-[#1a2232] hover:bg-[#232e44] border border-[#2f3d58] text-slate-200 text-xs font-semibold cursor-pointer"
            title="Buka Chart Analisa & Indikator"
          >
            <TrendingUp className="w-3.5 h-3.5 text-sky-400" />
            <span>Chart Analisa</span>
          </button>
          <button
            type="button"
            onClick={handleScanAll}
            disabled={busy}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-amber-600/20 hover:bg-amber-600/30 border border-amber-500/40 text-amber-300 text-xs font-bold cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            <span>Scan Semua Bot</span>
          </button>
          <button
            type="button"
            onClick={loadOverview}
            disabled={busy}
            className="p-1.5 rounded-lg bg-[#1a2232] hover:bg-[#232e44] border border-[#2f3d58] text-slate-300 cursor-pointer"
            title="Refresh Data Arena"
          >
            <RefreshCw className={`w-4 h-4 ${busy ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Clean Navigation Bar: Primary Views + Quick Bot Jump Dropdown + Top Ranked Shortcuts */}
      <div className="px-5 py-2.5 bg-[#0f131d] border-b border-[#20293b] flex items-center space-x-2 overflow-x-auto shrink-0">
        <button
          type="button"
          onClick={() => setActiveTab('leaderboard')}
          className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap cursor-pointer transition-all ${
            activeTab === 'leaderboard'
              ? 'bg-amber-500/20 text-amber-300 border-amber-500/50'
              : 'bg-[#151b28] text-slate-400 border-slate-800 hover:text-white'
          }`}
        >
          <Trophy className="w-3.5 h-3.5" />
          <span>🏆 Leaderboard ({data?.leaderboard?.length || 30})</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('analytics')}
          className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap cursor-pointer transition-all ${
            activeTab === 'analytics'
              ? 'bg-violet-500/20 text-violet-200 border-violet-400/60'
              : 'bg-[#151b28] text-violet-300/80 border-slate-800 hover:text-white'
          }`}
        >
          <BarChart3 className="w-3.5 h-3.5" />
          <span>📊 Dashboard Analisis</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('portfolio')}
          className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap cursor-pointer transition-all ${
            activeTab === 'portfolio'
              ? 'bg-sky-500/20 text-sky-200 border-sky-400/60'
              : 'bg-[#151b28] text-sky-300/80 border-slate-800 hover:text-white'
          }`}
        >
          <GitCompareArrows className="w-3.5 h-3.5" />
          <span>🧩 Portfolio &amp; Korelasi</span>
        </button>

        {/* Quick 1-Click Jump Dropdown for ALL Bots (sorted by live Rank) */}
        <select
          value={activeTab !== 'leaderboard' && activeTab !== 'analytics' && activeTab !== 'portfolio' ? activeTab : ''}
          onChange={(e) => {
            if (e.target.value) setActiveTab(e.target.value)
          }}
          className="bg-[#151b28] border border-sky-500/40 hover:border-sky-400 rounded-lg px-2.5 py-1.5 text-xs font-mono font-bold text-sky-200 outline-none cursor-pointer shrink-0"
        >
          <option value="">⚡ Pilih Bot Cepat ({data?.leaderboard?.length || 30})...</option>
          {(data?.leaderboard || []).map((r) => (
            <option key={r.id} value={r.id}>
              #{r.rank} {r.badge} — {r.roi_pct >= 0 ? '+' : ''}{r.roi_pct.toFixed(1)}% ({r.enabled ? 'RUN' : 'OFF'})
            </option>
          ))}
        </select>

        <div className="h-5 w-px bg-slate-800 shrink-0 mx-1" />

        {/* Dynamic Top-5 Live Leaders + Flagship OMEGA AI + Currently Selected Bot */}
        {(() => {
          const topIds = (data?.leaderboard || []).slice(0, 5).map((r) => r.id)
          const pinned = Array.from(
            new Set([
              'hyper_aegis',
              'aegis_sovereign',
              'titan_sovereign',
              'omega_quant',
              ...topIds,
              ...(activeTab !== 'leaderboard' && activeTab !== 'analytics' && activeTab !== 'portfolio' ? [activeTab] : [])
            ])
          ).filter((id) => Boolean(data?.bots?.[id]))
          const displayIds = pinned.length > 0 ? pinned : ARENA_BOT_ORDER.slice(0, 6)
          return displayIds.map((id) => {
            const b = data?.bots?.[id]
            const theme = ACCENT_MAP[b?.accent || 'amber'] || ACCENT_MAP.amber
            const Icon = theme.icon
            const active = activeTab === id
            return (
              <button
                key={id}
                type="button"
                onClick={() => setActiveTab(id)}
                className={`flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-bold border whitespace-nowrap cursor-pointer transition-all ${
                  active ? theme.tabActive : 'bg-[#151b28] text-slate-400 border-slate-800 hover:text-white'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{b ? b.badge : id}</span>
                {b && (
                  <span
                    className={`text-[10px] font-mono px-1 py-0.5 rounded ${
                      b.kpi.roi_pct >= 0 ? 'bg-emerald-500/15 text-emerald-300' : 'bg-rose-500/15 text-rose-300'
                    }`}
                  >
                    {b.kpi.roi_pct >= 0 ? '+' : ''}{b.kpi.roi_pct.toFixed(1)}%
                  </span>
                )}
                {b?.config.enabled && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />}
              </button>
            )
          })
        })()}
      </div>

      {/* Notice Toast Bar */}
      {notice && (
        <div className="px-5 py-2 bg-sky-950/60 border-b border-sky-500/30 text-sky-200 text-xs flex items-center justify-between shrink-0">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="text-sky-400 hover:text-white text-xs cursor-pointer">
            ✕
          </button>
        </div>
      )}

      {/* Main Scrollable Content */}
      <div className="flex-1 overflow-y-auto p-5">
        {loading && !data ? (
          <div className="h-48 flex items-center justify-center text-xs text-slate-400 font-mono">
            Memuat data Multi-Bot Scalping Arena...
          </div>
        ) : activeTab === 'leaderboard' ? (
          renderLeaderboard()
        ) : activeTab === 'analytics' && data ? (
          <ArenaGlobalAnalyticsDashboard
            data={data}
            selectedBotId={analyticsBotId}
            onSelectBotId={setAnalyticsBotId}
            onSelectSymbol={onSelectSymbol}
            onOpenBotControl={(botId) => setActiveTab(botId)}
          />
        ) : activeTab === 'portfolio' && data ? (
          <ArenaPortfolioPanel data={data} />
        ) : selectedBot ? (
          renderBotDashboard(selectedBot)
        ) : null}
      </div>
    </div>
  )
}

import React, { useState, useMemo, useEffect } from 'react'
import {
  Swords,
  Crown,
  Shield,
  Flame,
  Heart,
  Crosshair,
  Play,
  ExternalLink,
  Trophy,
  Sparkles,
  Activity,
  Skull
} from 'lucide-react'
import {
  ArenaOverviewResponse,
  ArenaLeaderboardRow,
  ArenaBotDetail
} from '../../services/api'

interface BattleArenaStageProps {
  data: ArenaOverviewResponse
  busy: boolean
  onOpenBot: (botId: string) => void
  onScanBot: (botId: string) => void
  onSelectSymbol: (symbol: string) => void
}

type RingFilter = 'all' | 'fighting' | 'profit' | 'critical'
type RightPanelMode = 'inspector' | 'duel'

interface CombatStats {
  hpPct: number
  atk: number
  crit: number
  def: number
  eff: number
  powerScore: number
  tierClass: string
  statusTag: 'OVERDRIVE' | 'COMBAT' | 'PATROL' | 'CRITICAL' | 'STUNNED'
}

function computeCombatStats(row: ArenaLeaderboardRow, detail?: ArenaBotDetail): CombatStats {
  const initBal = row.initial_balance || 500
  const hpPct = Math.max(0, Math.round((row.equity / initBal) * 100))

  // ATK: Profit Factor + ROI momentum (0..100)
  const pfCapped = Math.min(3.0, row.profit_factor || 0)
  const roiBoost = Math.max(-25, Math.min(40, row.roi_pct))
  const atk = Math.round(Math.max(8, Math.min(100, pfCapped * 24 + (roiBoost + 25) * 0.45)))

  // CRIT: Win Rate (0..100)
  const crit = Math.round(Math.max(5, Math.min(100, row.total_trades > 0 ? row.win_rate_pct : 50)))

  // DEF: Low Drawdown resilience (0..100)
  const def = Math.round(Math.max(5, Math.min(100, 100 - row.max_drawdown_pct * 2.6)))

  // EFF: Realized R:R + Low Fee Burn
  const rr = detail?.kpi?.realized_rr || 0
  const feeRatio = initBal > 0 ? ((row.total_fees || detail?.kpi?.total_fees || 0) / initBal) * 100 : 0
  const eff = Math.round(Math.max(10, Math.min(100, rr * 42 + 35 - feeRatio * 1.1)))

  const powerScore = Math.round(atk * 0.34 + crit * 0.24 + def * 0.24 + eff * 0.18)

  const id = row.id
  let tierClass = 'QUANT'
  if (id.includes('omega')) tierClass = 'AI BOSS'
  else if (id.includes('apex')) tierClass = 'SNIPER'
  else if (id.includes('smc')) tierClass = 'SMART MONEY'
  else if (id.includes('rsi')) tierClass = 'MOMENTUM'
  else if (id.includes('sr_')) tierClass = 'STRUCTURE'
  else if (id.includes('turbo') || id.includes('snowball') || id.includes('martingale')) tierClass = 'BERSERKER'
  else if (id.includes('darwin') || id.includes('ensemble')) tierClass = 'COMMANDER'
  else if (id.includes('turtle') || id.includes('neutral') || id.includes('vpvr')) tierClass = 'HEDGE FUND'
  else if (id.includes('whale') || id.includes('wall') || id.includes('funding')) tierClass = 'ORDERFLOW'

  let statusTag: CombatStats['statusTag'] = 'PATROL'
  if (!row.enabled || detail?.daily_stats?.circuit_breaker_tripped) statusTag = 'STUNNED'
  else if (row.roi_pct <= -12) statusTag = 'CRITICAL'
  else if (row.roi_pct >= 12) statusTag = 'OVERDRIVE'
  else if (row.open_trades > 0) statusTag = 'COMBAT'

  return { hpPct, atk, crit, def, eff, powerScore, tierClass, statusTag }
}

interface KillFeedItem {
  id: string
  time: number
  timeStr: string
  botId: string
  botBadge: string
  kind: 'ATTACK' | 'CRIT' | 'HIT' | 'BRAIN' | 'INFO'
  text: string
}

export const BattleArenaStage: React.FC<BattleArenaStageProps> = ({
  data,
  busy,
  onOpenBot,
  onScanBot,
  onSelectSymbol
}) => {
  const rows = data.leaderboard || []
  const bots = data.bots || {}

  const [ringFilter, setRingFilter] = useState<RingFilter>('all')
  const [rightMode, setRightMode] = useState<RightPanelMode>('inspector')
  const [selectedId, setSelectedId] = useState<string>(() => rows[0]?.id || 'omega_quant')
  const [duelAId, setDuelAId] = useState<string>(() => rows[0]?.id || 'omega_quant')
  const [duelBId, setDuelBId] = useState<string>(() => rows[1]?.id || rows[0]?.id || 'turbo_scalp')
  const [pickingSlot, setPickingSlot] = useState<'A' | 'B' | null>(null)

  useEffect(() => {
    if (rows.length > 0 && !rows.some((r) => r.id === selectedId)) {
      setSelectedId(rows[0].id)
    }
    if (rows.length > 0 && !rows.some((r) => r.id === duelAId)) {
      setDuelAId(rows[0].id)
    }
    if (rows.length > 1 && !rows.some((r) => r.id === duelBId)) {
      setDuelBId(rows[1].id)
    }
  }, [rows, selectedId, duelAId, duelBId])

  // Global Arena HUD counters
  const hud = useMemo(() => {
    const activeFighters = rows.filter((r) => r.enabled).length
    const totalOpenBattles = rows.reduce((s, r) => s + (r.open_trades || 0), 0)
    const greenCount = rows.filter((r) => r.roi_pct > 0).length
    const criticalCount = rows.filter((r) => r.roi_pct <= -10).length
    const champion = rows[0] || null
    return { activeFighters, totalOpenBattles, greenCount, criticalCount, champion }
  }, [rows])

  // Filtered fighters positioned across 3 concentric Colosseum rings (0% overlap!)
  const placedFighters = useMemo(() => {
    const filtered = rows.filter((r) => {
      if (ringFilter === 'fighting') return r.open_trades > 0
      if (ringFilter === 'profit') return r.roi_pct > 0
      if (ringFilter === 'critical') return r.roi_pct <= -10
      return true
    })

    const topRing = filtered.filter((r) => r.rank <= 3)
    const midRing = filtered.filter((r) => r.rank > 3 && r.roi_pct > 0)
    const outerRing = filtered.filter((r) => r.rank > 3 && r.roi_pct <= 0)

    const result: Array<{
      row: ArenaLeaderboardRow
      detail?: ArenaBotDetail
      stats: CombatStats
      xPct: number
      yPct: number
      tier: 'top' | 'mid' | 'outer'
    }> = []

    // Ring 1: Champion Core (radius ~17%)
    topRing.forEach((row, idx) => {
      const n = Math.max(1, topRing.length)
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / n
      const rad = n === 1 ? 0 : 17.5
      result.push({
        row,
        detail: bots[row.id],
        stats: computeCombatStats(row, bots[row.id]),
        xPct: 50 + rad * Math.cos(angle),
        yPct: 50 + rad * Math.sin(angle),
        tier: 'top'
      })
    })

    // Ring 2: Profit Combat Ring (radius ~31%)
    midRing.forEach((row, idx) => {
      const n = Math.max(1, midRing.length)
      const angle = -Math.PI / 2 + 0.25 + (idx * 2 * Math.PI) / n
      const rad = 31.5
      result.push({
        row,
        detail: bots[row.id],
        stats: computeCombatStats(row, bots[row.id]),
        xPct: 50 + rad * Math.cos(angle),
        yPct: 50 + rad * Math.sin(angle),
        tier: 'mid'
      })
    })

    // Ring 3: Outer Survival Ring (radius ~43.5%)
    outerRing.forEach((row, idx) => {
      const n = Math.max(1, outerRing.length)
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / n
      const rad = 43.5
      result.push({
        row,
        detail: bots[row.id],
        stats: computeCombatStats(row, bots[row.id]),
        xPct: 50 + rad * Math.cos(angle),
        yPct: 50 + rad * Math.sin(angle),
        tier: 'outer'
      })
    })

    return result
  }, [rows, bots, ringFilter])

  // Live Battle Kill-Feed merged across all 30 bots
  const killFeed = useMemo<KillFeedItem[]>(() => {
    const items: KillFeedItem[] = []
    Object.values(bots).forEach((b) => {
      ;(b.logs || []).slice(0, 6).forEach((lg) => {
        const msg = lg.message || ''
        let kind: KillFeedItem['kind'] = 'INFO'
        if (msg.includes('OMEGA Belajar')) kind = 'BRAIN'
        else if (msg.includes('Partial TP') || msg.includes('Take Profit') || msg.includes('JACKPOT') || msg.includes('RECOVERY WIN') || msg.includes('Trailing Stop Hit')) kind = 'CRIT'
        else if (msg.includes('Stop Loss') || msg.includes('SL ') || msg.includes('CIRCUIT BREAKER') || msg.includes('Hard-Cap') || msg.includes('Liquidated')) kind = 'HIT'
        else if (msg.includes('Eksekusi') || msg.includes('Pasang LIMIT') || msg.includes('🚀') || msg.includes('⚖️')) kind = 'ATTACK'
        else return // keep kill-feed strictly exciting combat events!

        items.push({
          id: `${b.id}_${lg.id}`,
          time: lg.time || 0,
          timeStr: lg.time_str || '',
          botId: b.id,
          botBadge: b.badge,
          kind,
          text: msg
        })
      })
    })
    items.sort((a, b) => b.time - a.time)
    return items.slice(0, 14)
  }, [bots])

  const selectedRow = rows.find((r) => r.id === selectedId) || rows[0]
  const selectedDetail = selectedRow ? bots[selectedRow.id] : undefined
  const selectedStats = selectedRow ? computeCombatStats(selectedRow, selectedDetail) : null

  const duelARow = rows.find((r) => r.id === duelAId) || rows[0]
  const duelBRow = rows.find((r) => r.id === duelBId) || rows[1] || rows[0]
  const duelAStats = duelARow ? computeCombatStats(duelARow, bots[duelARow.id]) : null
  const duelBStats = duelBRow ? computeCombatStats(duelBRow, bots[duelBRow.id]) : null

  const handleFighterClick = (botId: string) => {
    if (rightMode === 'duel' && pickingSlot) {
      if (pickingSlot === 'A') setDuelAId(botId)
      else setDuelBId(botId)
      setPickingSlot(null)
      return
    }
    setSelectedId(botId)
  }

  const renderStatBar = (label: string, val: number, colorCls: string) => (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[10px] font-mono">
        <span className="text-slate-400 font-bold">{label}</span>
        <span className="text-white font-black">{val}/100</span>
      </div>
      <div className="h-2 rounded-full bg-slate-900 border border-slate-800 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${colorCls}`}
          style={{ width: `${Math.max(4, Math.min(100, val))}%` }}
        />
      </div>
    </div>
  )

  const renderTugBar = (label: string, valA: number, valB: number, fmtA: string, fmtB: string, higherWins = true) => {
    const aWins = higherWins ? valA > valB : valA < valB
    const bWins = higherWins ? valB > valA : valB < valA
    const absA = Math.max(0.01, Math.abs(valA))
    const absB = Math.max(0.01, Math.abs(valB))
    const shareA = Math.max(12, Math.min(88, Math.round((absA / (absA + absB)) * 100)))
    return (
      <div className="space-y-1">
        <div className="flex items-center justify-between text-[10px] font-mono">
          <span className={aWins ? 'text-cyan-300 font-black' : 'text-slate-400'}>{fmtA}</span>
          <span className="text-slate-500 uppercase tracking-wider text-[9px] font-bold">{label}</span>
          <span className={bWins ? 'text-amber-300 font-black' : 'text-slate-400'}>{fmtB}</span>
        </div>
        <div className="h-2 rounded-full bg-slate-900 overflow-hidden flex border border-slate-800">
          <div
            className={`h-full transition-all duration-500 ${aWins ? 'bg-gradient-to-r from-cyan-500 to-emerald-400' : 'bg-cyan-900/70'}`}
            style={{ width: `${shareA}%` }}
          />
          <div className="w-0.5 bg-white/70 shrink-0" />
          <div
            className={`h-full flex-1 transition-all duration-500 ${bWins ? 'bg-gradient-to-l from-amber-500 to-rose-500' : 'bg-amber-900/60'}`}
          />
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Inline keyframes for subtle Colosseum radar sweep & combat pulse */}
      <style>{`
        @keyframes arenaRadarSpin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @keyframes arenaFloat {
          0%, 100% { transform: translate(-50%, -50%) translateY(0px); }
          50% { transform: translate(-50%, -50%) translateY(-3px); }
        }
        .arena-radar-sweep {
          animation: arenaRadarSpin 14s linear infinite;
          transform-origin: center;
        }
        .arena-node-combat {
          animation: arenaFloat 2.8s ease-in-out infinite;
        }
      `}</style>

      {/* Top Colosseum Status HUD */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
        <div className="bg-gradient-to-r from-amber-500/15 via-[#131824] to-[#12161f] border border-amber-500/40 rounded-xl p-3 flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-amber-500/20 border border-amber-400/50 flex items-center justify-center shrink-0">
            <Crown className="w-5 h-5 text-amber-300" />
          </div>
          <div className="min-w-0">
            <div className="text-[10px] font-mono uppercase text-amber-300/90 font-bold">Raja Arena (#1)</div>
            <div className="text-xs font-black text-white truncate">{hud.champion?.name || '-'}</div>
            <div className="text-[11px] font-mono font-black text-emerald-400">
              {hud.champion ? `${hud.champion.roi_pct >= 0 ? '+' : ''}${hud.champion.roi_pct.toFixed(2)}% ($${hud.champion.equity.toFixed(2)})` : '-'}
            </div>
          </div>
        </div>

        <div className="bg-[#12161f] border border-cyan-500/35 rounded-xl p-3 flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center shrink-0">
            <Swords className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-400">Duel Live di Market</div>
            <div className="text-base font-mono font-black text-white">{hud.totalOpenBattles} Posisi Aktif</div>
            <div className="text-[10px] font-mono text-cyan-300">{hud.activeFighters}/{rows.length} Fighter ON</div>
          </div>
        </div>

        <div className="bg-[#12161f] border border-emerald-500/35 rounded-xl p-3 flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center shrink-0">
            <Flame className="w-5 h-5 text-emerald-300" />
          </div>
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-400">Zona Profit (Hijau)</div>
            <div className="text-base font-mono font-black text-emerald-400">{hud.greenCount} Fighter</div>
            <div className="text-[10px] font-mono text-slate-400">Dari {rows.length} petarung</div>
          </div>
        </div>

        <div className="bg-[#12161f] border border-rose-500/35 rounded-xl p-3 flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg bg-rose-500/15 border border-rose-500/40 flex items-center justify-center shrink-0">
            <Skull className="w-5 h-5 text-rose-300" />
          </div>
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-400">Zona Kritis (&lt; -10%)</div>
            <div className="text-base font-mono font-black text-rose-400">{hud.criticalCount} Fighter</div>
            <div className="text-[10px] font-mono text-slate-400">Bertahan hidup di ring luar</div>
          </div>
        </div>
      </div>

      {/* Main Battle Colosseum + Fighter Inspector / 1v1 Duel */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* LEFT (7 cols): Interactive Colosseum Battle Ring */}
        <div className="xl:col-span-7 bg-[#0c1018] border border-[#25334a] rounded-2xl overflow-hidden flex flex-col">
          {/* Ring Controls Header */}
          <div className="px-4 py-2.5 bg-[#111724] border-b border-[#202c40] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center space-x-2">
              <Swords className="w-4 h-4 text-amber-400" />
              <span className="text-xs font-black uppercase tracking-wider text-white">
                Colosseum Pertarungan Live
              </span>
              {pickingSlot && (
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-500/20 border border-cyan-400 text-cyan-200 animate-pulse">
                  Klik Fighter di Ring untuk Slot {pickingSlot}!
                </span>
              )}
            </div>
            <div className="flex items-center space-x-1 text-[10px] font-mono">
              {([
                ['all', `Semua (${rows.length})`],
                ['fighting', `⚔️ Tarung`],
                ['profit', `🟢 Profit`],
                ['critical', `🔴 Kritis`]
              ] as const).map(([key, lbl]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setRingFilter(key)}
                  className={`px-2 py-1 rounded-md border cursor-pointer transition-all ${
                    ringFilter === key
                      ? 'bg-amber-500/20 border-amber-400/60 text-amber-200 font-bold'
                      : 'bg-[#161e2e] border-slate-800 text-slate-400 hover:text-white'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {/* Interactive Radial Colosseum Stage */}
          <div className="relative w-full h-[500px] sm:h-[540px] overflow-hidden bg-[radial-gradient(circle_at_center,_rgba(16,185,129,0.09)_0%,_rgba(14,22,36,0.92)_46%,_rgba(7,10,16,1)_100%)]">
            {/* SVG Concentric Arena Rings, Radar Sweep & Live Combat Laser Beams */}
            <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox="0 0 100 100" preserveAspectRatio="none">
              <defs>
                <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="#f59e0b" stopOpacity="0.28" />
                  <stop offset="60%" stopColor="#10b981" stopOpacity="0.06" />
                  <stop offset="100%" stopColor="#000000" stopOpacity="0" />
                </radialGradient>
                <linearGradient id="radarGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                  <stop offset="0%" stopColor="#22d3ee" stopOpacity="0" />
                  <stop offset="100%" stopColor="#22d3ee" stopOpacity="0.18" />
                </linearGradient>
              </defs>

              {/* Ambient core glow */}
              <circle cx="50" cy="50" r="24" fill="url(#coreGlow)" />

              {/* Crosshair grid lines */}
              <line x1="50" y1="3" x2="50" y2="97" stroke="#1e293b" strokeWidth="0.2" strokeDasharray="1,1.5" />
              <line x1="3" y1="50" x2="97" y2="50" stroke="#1e293b" strokeWidth="0.2" strokeDasharray="1,1.5" />

              {/* 3 Arena Tier Rings */}
              <circle cx="50" cy="50" r="44" fill="none" stroke="#334155" strokeWidth="0.28" strokeDasharray="1.5,1.5" />
              <circle cx="50" cy="50" r="31.5" fill="none" stroke="#10b981" strokeOpacity="0.35" strokeWidth="0.3" />
              <circle cx="50" cy="50" r="18" fill="none" stroke="#f59e0b" strokeOpacity="0.5" strokeWidth="0.35" />

              {/* Rotating Subtle Radar Sweep */}
              <g className="arena-radar-sweep">
                <path d="M50,50 L50,6 A44,44 0 0,1 81,19 Z" fill="url(#radarGrad)" />
              </g>

              {/* Live Combat Energy Beams for fighters currently in active trades */}
              {placedFighters
                .filter((f) => f.row.open_trades > 0)
                .map((f) => (
                  <line
                    key={`beam_${f.row.id}`}
                    x1="50"
                    y1="50"
                    x2={f.xPct}
                    y2={f.yPct}
                    stroke={f.row.roi_pct >= 0 ? '#34d399' : '#fb7185'}
                    strokeOpacity="0.28"
                    strokeWidth="0.3"
                    strokeDasharray="1.2,1.2"
                  />
                ))}

              {/* VS Duel Connector Beam when in Duel Mode */}
              {rightMode === 'duel' && (() => {
                const pA = placedFighters.find((f) => f.row.id === duelAId)
                const pB = placedFighters.find((f) => f.row.id === duelBId)
                if (!pA || !pB) return null
                return (
                  <line
                    x1={pA.xPct}
                    y1={pA.yPct}
                    x2={pB.xPct}
                    y2={pB.yPct}
                    stroke="#f59e0b"
                    strokeOpacity="0.85"
                    strokeWidth="0.55"
                  />
                )
              })()}
            </svg>

            {/* Zone Labels */}
            <div className="absolute top-2.5 left-3 text-[9px] font-mono text-slate-500 uppercase pointer-events-none">
              Ring Luar: Survival • Ring Tengah: Profit • Pusat: Top 3 Champion
            </div>
            <div className="absolute bottom-2.5 right-3 text-[9px] font-mono text-slate-500 pointer-events-none">
              Klik fighter untuk inspeksi / duel
            </div>

            {/* Central Arena Core Crest */}
            <div
              className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-14 h-14 rounded-full bg-[#0d1420]/90 border border-amber-400/50 shadow-[0_0_25px_rgba(245,158,11,0.3)] flex flex-col items-center justify-center pointer-events-none z-10"
            >
              <Swords className="w-5 h-5 text-amber-300" />
              <span className="text-[7px] font-mono font-black text-amber-200 tracking-widest mt-0.5">ARENA</span>
            </div>

            {/* Placed Interactive Fighter Nodes */}
            {placedFighters.map(({ row, stats, xPct, yPct, tier }) => {
              const isSelected = rightMode === 'inspector' && row.id === selectedId
              const isDuelA = rightMode === 'duel' && row.id === duelAId
              const isDuelB = rightMode === 'duel' && row.id === duelBId
              const inCombat = row.open_trades > 0

              let borderStyle = 'border-slate-600/80 bg-[#121826]/95'
              if (row.rank === 1) borderStyle = 'border-amber-400 bg-gradient-to-b from-amber-500/30 to-[#151a26] shadow-[0_0_20px_rgba(251,191,36,0.45)]'
              else if (row.rank === 2) borderStyle = 'border-slate-300 bg-gradient-to-b from-slate-300/20 to-[#151a26] shadow-[0_0_14px_rgba(203,213,225,0.3)]'
              else if (row.rank === 3) borderStyle = 'border-orange-400 bg-gradient-to-b from-orange-500/25 to-[#151a26] shadow-[0_0_14px_rgba(251,146,60,0.3)]'
              else if (row.id === 'omega_quant') borderStyle = 'border-cyan-400 bg-gradient-to-b from-cyan-500/25 to-[#111b28] shadow-[0_0_16px_rgba(34,211,238,0.4)]'
              else if (row.roi_pct > 0) borderStyle = 'border-emerald-400/70 bg-[#101c1e]/95'
              else if (row.roi_pct <= -12) borderStyle = 'border-rose-500/75 bg-[#201118]/95'

              const ringHighlight = isSelected
                ? 'ring-2 ring-cyan-300 scale-115 z-30'
                : isDuelA
                ? 'ring-2 ring-cyan-400 scale-115 z-30'
                : isDuelB
                ? 'ring-2 ring-amber-400 scale-115 z-30'
                : tier === 'top'
                ? 'z-20'
                : 'z-10'

              const hpWidth = Math.max(8, Math.min(100, stats.hpPct))
              const hpBarColor =
                stats.hpPct >= 110
                  ? 'bg-amber-400'
                  : stats.hpPct >= 100
                  ? 'bg-emerald-400'
                  : stats.hpPct >= 88
                  ? 'bg-sky-400'
                  : 'bg-rose-500'

              return (
                <button
                  key={row.id}
                  type="button"
                  onClick={() => handleFighterClick(row.id)}
                  style={{ left: `${xPct}%`, top: `${yPct}%` }}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 group cursor-pointer transition-transform duration-200 hover:scale-125 hover:z-40 ${
                    inCombat ? 'arena-node-combat' : ''
                  } ${ringHighlight}`}
                  title={`#${row.rank} ${row.name} | ROI ${row.roi_pct >= 0 ? '+' : ''}${row.roi_pct.toFixed(2)}% | Eq $${row.equity.toFixed(2)} | Aktif: ${row.open_trades}`}
                >
                  <div
                    className={`relative rounded-xl border px-2 py-1 min-w-[66px] sm:min-w-[74px] backdrop-blur-sm text-center ${borderStyle}`}
                  >
                    {/* Top badges: Rank / Crown / Combat Swords / VS Tag */}
                    <div className="flex items-center justify-between gap-1 -mt-0.5 mb-0.5">
                      <span
                        className={`text-[8px] font-mono font-black px-1 rounded ${
                          row.rank === 1
                            ? 'bg-amber-400 text-black'
                            : row.rank <= 3
                            ? 'bg-slate-200 text-black'
                            : 'bg-slate-900/90 text-slate-300'
                        }`}
                      >
                        #{row.rank}
                      </span>
                      {isDuelA && <span className="text-[8px] font-mono font-black px-1 rounded bg-cyan-400 text-black">P1</span>}
                      {isDuelB && <span className="text-[8px] font-mono font-black px-1 rounded bg-amber-400 text-black">P2</span>}
                      {!isDuelA && !isDuelB && inCombat && (
                        <span className="text-[9px] leading-none animate-pulse" title={`${row.open_trades} posisi aktif`}>
                          ⚔️
                        </span>
                      )}
                      {row.rank === 1 && !inCombat && <span className="text-[9px] leading-none">👑</span>}
                    </div>

                    {/* Short Fighter Badge */}
                    <div className="text-[9px] font-mono font-black text-white leading-tight truncate max-w-[70px]">
                      {row.badge.replace(' 15m', '').replace(' 5m', '').replace(' 3m', '')}
                    </div>

                    {/* Live ROI % */}
                    <div
                      className={`text-[9px] font-mono font-bold leading-tight ${
                        row.roi_pct > 0 ? 'text-emerald-300' : row.roi_pct < 0 ? 'text-rose-300' : 'text-slate-400'
                      }`}
                    >
                      {row.roi_pct >= 0 ? '+' : ''}{row.roi_pct.toFixed(1)}%
                    </div>

                    {/* Mini HP Bar */}
                    <div className="mt-1 h-1 w-full rounded-full bg-slate-950 overflow-hidden">
                      <div className={`h-full rounded-full ${hpBarColor}`} style={{ width: `${hpWidth}%` }} />
                    </div>
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* RIGHT (5 cols): Interactive Fighter Card OR 1v1 VS Duel */}
        <div className="xl:col-span-5 bg-[#12161f] border border-[#25334a] rounded-2xl overflow-hidden flex flex-col">
          {/* Mode Switcher */}
          <div className="px-4 py-2.5 bg-[#161d2b] border-b border-[#222f45] flex items-center justify-between gap-2">
            <div className="flex items-center space-x-1.5">
              <button
                type="button"
                onClick={() => {
                  setRightMode('inspector')
                  setPickingSlot(null)
                }}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer transition-all ${
                  rightMode === 'inspector'
                    ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/50'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Shield className="w-3.5 h-3.5" />
                <span>Kartu Fighter</span>
              </button>
              <button
                type="button"
                onClick={() => setRightMode('duel')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center space-x-1.5 cursor-pointer transition-all ${
                  rightMode === 'duel'
                    ? 'bg-amber-500/20 text-amber-200 border border-amber-400/50'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <Swords className="w-3.5 h-3.5" />
                <span>Duel 1v1 VS</span>
              </button>
            </div>
            {rightMode === 'inspector' && selectedStats && (
              <span className="text-[10px] font-mono font-black px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300">
                PWR {selectedStats.powerScore}
              </span>
            )}
          </div>

          {/* RIGHT BODY */}
          <div className="p-4 flex-1 flex flex-col justify-between space-y-4">
            {rightMode === 'inspector' && selectedRow && selectedStats ? (
              <>
                <div className="space-y-4">
                  {/* Fighter Banner */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center flex-wrap gap-1.5">
                        <span className="text-xs font-mono font-black px-2 py-0.5 rounded bg-amber-400 text-black">
                          RANK #{selectedRow.rank}
                        </span>
                        <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-200">
                          {selectedStats.tierClass}
                        </span>
                        <span
                          className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded border ${
                            selectedStats.statusTag === 'OVERDRIVE'
                              ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                              : selectedStats.statusTag === 'COMBAT'
                              ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200 animate-pulse'
                              : selectedStats.statusTag === 'CRITICAL'
                              ? 'bg-rose-500/20 border-rose-400 text-rose-200'
                              : 'bg-slate-800 border-slate-700 text-slate-300'
                          }`}
                        >
                          {selectedStats.statusTag === 'COMBAT'
                            ? `⚔️ TARUNG (${selectedRow.open_trades})`
                            : selectedStats.statusTag}
                        </span>
                      </div>
                      <h3 className="text-base font-black text-white mt-2 truncate">{selectedRow.name}</h3>
                      <p className="text-[11px] text-slate-400 line-clamp-2 mt-0.5">
                        {selectedDetail?.description || selectedRow.step_info}
                      </p>
                    </div>
                  </div>

                  {/* HP (Equity Health) Bar */}
                  <div className="bg-[#0d111a] border border-slate-800 rounded-xl p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-1.5 text-xs font-mono font-bold text-rose-300">
                        <Heart className="w-3.5 h-3.5 fill-rose-500/60" />
                        <span>HP (EQUITY)</span>
                      </div>
                      <div className="font-mono text-xs font-black text-white">
                        ${selectedRow.equity.toFixed(2)}{' '}
                        <span className={selectedRow.roi_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          ({selectedRow.roi_pct >= 0 ? '+' : ''}{selectedRow.roi_pct.toFixed(2)}%)
                        </span>
                      </div>
                    </div>
                    <div className="h-3 rounded-full bg-slate-950 border border-slate-800 overflow-hidden relative">
                      <div
                        className={`h-full rounded-full transition-all duration-500 ${
                          selectedStats.hpPct >= 110
                            ? 'bg-gradient-to-r from-emerald-500 via-cyan-400 to-amber-300'
                            : selectedStats.hpPct >= 100
                            ? 'bg-gradient-to-r from-emerald-600 to-emerald-400'
                            : selectedStats.hpPct >= 88
                            ? 'bg-gradient-to-r from-sky-600 to-sky-400'
                            : 'bg-gradient-to-r from-rose-700 to-rose-400'
                        }`}
                        style={{ width: `${Math.min(100, selectedStats.hpPct)}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                      <span>Modal Awal: ${selectedRow.initial_balance}</span>
                      <span>
                        {selectedRow.total_trades} Duel • PF {selectedRow.profit_factor.toFixed(2)} • DD -{selectedRow.max_drawdown_pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>

                  {/* 4 RPG Combat Attributes */}
                  <div className="grid grid-cols-2 gap-3 bg-[#0d111a] border border-slate-800 rounded-xl p-3">
                    {renderStatBar('⚔️ ATK (Profit)', selectedStats.atk, 'bg-gradient-to-r from-amber-500 to-orange-400')}
                    {renderStatBar('🎯 CRIT (WinRate)', selectedStats.crit, 'bg-gradient-to-r from-cyan-500 to-sky-400')}
                    {renderStatBar('🛡️ DEF (Anti-DD)', selectedStats.def, 'bg-gradient-to-r from-emerald-500 to-teal-400')}
                    {renderStatBar('⚡ EFF (R:R & Fee)', selectedStats.eff, 'bg-gradient-to-r from-violet-500 to-fuchsia-400')}
                  </div>

                  {/* Active Weapons / Live Open Positions */}
                  <div className="space-y-1.5">
                    <div className="text-[10px] font-mono uppercase text-slate-400 font-bold">
                      Pertarungan Aktif ({selectedDetail?.positions?.length || 0})
                    </div>
                    {selectedDetail?.positions && selectedDetail.positions.length > 0 ? (
                      <div className="space-y-1.5 max-h-[110px] overflow-y-auto pr-1">
                        {selectedDetail.positions.map((p) => (
                          <div
                            key={p.id}
                            onClick={() => onSelectSymbol(p.symbol)}
                            className="cursor-pointer px-2.5 py-1.5 rounded-lg bg-[#0d121c] hover:bg-[#151e30] border border-slate-800 flex items-center justify-between text-[11px] font-mono"
                          >
                            <div className="flex items-center space-x-2">
                              <span className={p.side === 'LONG' ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                                {p.side}
                              </span>
                              <span className="text-white font-bold">{p.symbol}</span>
                              {p.partial_tp_done && <span className="text-[9px] text-amber-300">💰P50</span>}
                            </div>
                            <span className={p.unrealized_pnl >= 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                              {p.unrealized_pnl >= 0 ? '+' : ''}${p.unrealized_pnl.toFixed(2)} ({p.roe_pct >= 0 ? '+' : ''}{p.roe_pct.toFixed(1)}%)
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="text-[11px] text-slate-500 font-mono bg-[#0d111a] border border-dashed border-slate-800 rounded-lg px-3 py-2">
                        Sedang memantau market TF {selectedRow.timeframe}...
                      </div>
                    )}
                  </div>
                </div>

                {/* Action Buttons */}
                <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-800">
                  <button
                    type="button"
                    onClick={() => {
                      setDuelAId(selectedRow.id)
                      setDuelBId(rows.find((r) => r.id !== selectedRow.id)?.id || selectedRow.id)
                      setRightMode('duel')
                    }}
                    className="px-2.5 py-2 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-[11px] font-bold flex items-center justify-center space-x-1 cursor-pointer"
                  >
                    <Swords className="w-3.5 h-3.5" />
                    <span>Duel VS</span>
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onScanBot(selectedRow.id)}
                    className="px-2.5 py-2 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-[11px] font-bold flex items-center justify-center space-x-1 cursor-pointer disabled:opacity-50"
                  >
                    <Play className="w-3.5 h-3.5" />
                    <span>Serang</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenBot(selectedRow.id)}
                    className="px-2.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-bold flex items-center justify-center space-x-1 cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    <span>Dashboard</span>
                  </button>
                </div>
              </>
            ) : duelARow && duelBRow && duelAStats && duelBStats ? (
              /* 1v1 VS DUEL PANEL */
              <div className="space-y-3.5 flex-1 flex flex-col justify-between">
                <div className="space-y-3.5">
                  {/* Quick Duel Presets */}
                  <div className="flex items-center flex-wrap gap-1.5 text-[10px] font-mono">
                    <span className="text-slate-400">Duel Cepat:</span>
                    <button
                      type="button"
                      onClick={() => {
                        if (rows[0]) setDuelAId(rows[0].id)
                        if (rows[1]) setDuelBId(rows[1].id)
                      }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 cursor-pointer"
                    >
                      #1 vs #2
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDuelAId('omega_quant')
                        if (rows[0]) setDuelBId(rows[0].id === 'omega_quant' ? (rows[1]?.id || 'turbo_scalp') : rows[0].id)
                      }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 cursor-pointer"
                    >
                      OMEGA vs #1
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDuelAId('rsi_master')
                        setDuelBId('smc_master')
                      }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-emerald-300 cursor-pointer"
                    >
                      RSI vs SMC
                    </button>
                  </div>

                  {/* Fighter A vs Fighter B Selectors */}
                  <div className="grid grid-cols-11 items-center gap-2">
                    <div className="col-span-5 bg-[#0d1320] border border-cyan-500/50 rounded-xl p-2.5 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[9px] font-mono font-black text-cyan-300">FIGHTER P1 (#{duelARow.rank})</span>
                        <button
                          type="button"
                          onClick={() => setPickingSlot(pickingSlot === 'A' ? null : 'A')}
                          className="text-[9px] font-mono text-cyan-400 hover:underline cursor-pointer"
                        >
                          <Crosshair className="w-3 h-3 inline" /> Ring
                        </button>
                      </div>
                      <select
                        value={duelAId}
                        onChange={(e) => setDuelAId(e.target.value)}
                        className="w-full bg-[#090d14] border border-slate-700 rounded px-1.5 py-1 text-[11px] font-bold text-white"
                      >
                        {rows.map((r) => (
                          <option key={r.id} value={r.id}>
                            #{r.rank} {r.badge}
                          </option>
                        ))}
                      </select>
                      <div className="text-xs font-mono font-black text-cyan-200">PWR {duelAStats.powerScore}</div>
                    </div>

                    <div className="col-span-1 flex items-center justify-center">
                      <span className="text-sm font-black text-amber-400 italic">VS</span>
                    </div>

                    <div className="col-span-5 bg-[#19130d] border border-amber-500/50 rounded-xl p-2.5 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[9px] font-mono font-black text-amber-300">FIGHTER P2 (#{duelBRow.rank})</span>
                        <button
                          type="button"
                          onClick={() => setPickingSlot(pickingSlot === 'B' ? null : 'B')}
                          className="text-[9px] font-mono text-amber-400 hover:underline cursor-pointer"
                        >
                          <Crosshair className="w-3 h-3 inline" /> Ring
                        </button>
                      </div>
                      <select
                        value={duelBId}
                        onChange={(e) => setDuelBId(e.target.value)}
                        className="w-full bg-[#090d14] border border-slate-700 rounded px-1.5 py-1 text-[11px] font-bold text-white"
                      >
                        {rows.map((r) => (
                          <option key={r.id} value={r.id}>
                            #{r.rank} {r.badge}
                          </option>
                        ))}
                      </select>
                      <div className="text-xs font-mono font-black text-amber-200">PWR {duelBStats.powerScore}</div>
                    </div>
                  </div>

                  {/* Tug-of-War Power Comparisons */}
                  <div className="bg-[#0d111a] border border-slate-800 rounded-xl p-3 space-y-2.5">
                    {renderTugBar(
                      'ROI %',
                      duelARow.roi_pct + 50,
                      duelBRow.roi_pct + 50,
                      `${duelARow.roi_pct >= 0 ? '+' : ''}${duelARow.roi_pct.toFixed(1)}%`,
                      `${duelBRow.roi_pct >= 0 ? '+' : ''}${duelBRow.roi_pct.toFixed(1)}%`
                    )}
                    {renderTugBar(
                      'WIN RATE (CRIT)',
                      duelARow.win_rate_pct,
                      duelBRow.win_rate_pct,
                      `${duelARow.win_rate_pct.toFixed(1)}%`,
                      `${duelBRow.win_rate_pct.toFixed(1)}%`
                    )}
                    {renderTugBar(
                      'PROFIT FACTOR (ATK)',
                      Math.min(5, duelARow.profit_factor),
                      Math.min(5, duelBRow.profit_factor),
                      duelARow.profit_factor.toFixed(2),
                      duelBRow.profit_factor.toFixed(2)
                    )}
                    {renderTugBar(
                      'ANTI-DRAWDOWN (DEF)',
                      duelAStats.def,
                      duelBStats.def,
                      `-${duelARow.max_drawdown_pct.toFixed(1)}%`,
                      `-${duelBRow.max_drawdown_pct.toFixed(1)}%`
                    )}
                    {renderTugBar(
                      'EQUITY (HP)',
                      duelARow.equity,
                      duelBRow.equity,
                      `$${duelARow.equity.toFixed(0)}`,
                      `$${duelBRow.equity.toFixed(0)}`
                    )}
                  </div>
                </div>

                {/* Winner Verdict Banner */}
                {(() => {
                  const winner = duelAStats.powerScore >= duelBStats.powerScore ? duelARow : duelBRow
                  const isA = winner.id === duelARow.id
                  return (
                    <div
                      className={`p-3 rounded-xl border flex items-center justify-between ${
                        isA
                          ? 'bg-cyan-500/15 border-cyan-400/50 text-cyan-100'
                          : 'bg-amber-500/15 border-amber-400/50 text-amber-100'
                      }`}
                    >
                      <div className="flex items-center space-x-2">
                        <Trophy className="w-4 h-4 text-amber-300" />
                        <div className="text-xs font-bold">
                          Unggul: <span className="font-black">{winner.name}</span>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenBot(winner.id)}
                        className="px-2.5 py-1 rounded bg-white/10 hover:bg-white/20 text-[11px] font-bold cursor-pointer"
                      >
                        Buka →
                      </button>
                    </div>
                  )
                })()}
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {/* Live Battle Kill-Feed Ticker */}
      <div className="bg-[#0e131d] border border-[#243147] rounded-xl overflow-hidden">
        <div className="px-4 py-2 bg-[#141b29] border-b border-[#202c40] flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <Activity className="w-3.5 h-3.5 text-emerald-400 animate-pulse" />
            <span className="text-[11px] font-black uppercase tracking-wider text-white">
              Live Battle Kill-Feed (Semua 30 Fighter)
            </span>
          </div>
          <span className="text-[10px] font-mono text-slate-400 flex items-center space-x-1">
            <Sparkles className="w-3 h-3 text-amber-300" />
            <span>Klik event untuk lihat fighter</span>
          </span>
        </div>
        <div className="p-2.5 grid grid-cols-1 md:grid-cols-2 gap-1.5 max-h-[168px] overflow-y-auto">
          {killFeed.length === 0 ? (
            <div className="col-span-2 text-center py-4 text-xs font-mono text-slate-500">
              Menunggu aksi serangan berikutnya dari 30 fighter di market...
            </div>
          ) : (
            killFeed.map((ev) => {
              const tagStyle =
                ev.kind === 'CRIT'
                  ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                  : ev.kind === 'HIT'
                  ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                  : ev.kind === 'BRAIN'
                  ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40'
                  : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
              const label =
                ev.kind === 'CRIT'
                  ? 'CRIT HIT'
                  : ev.kind === 'HIT'
                  ? 'KENA HIT'
                  : ev.kind === 'BRAIN'
                  ? 'LEVEL UP'
                  : 'SERANG'
              return (
                <div
                  key={ev.id}
                  onClick={() => {
                    setSelectedId(ev.botId)
                    setRightMode('inspector')
                  }}
                  className="cursor-pointer px-2.5 py-1.5 rounded-lg bg-[#0b0f17] hover:bg-[#151e2e] border border-slate-800/80 flex items-center space-x-2 text-[11px] font-mono"
                >
                  <span className="text-[10px] text-slate-500 shrink-0">{ev.timeStr}</span>
                  <span className={`text-[9px] font-black px-1.5 py-0.5 rounded border shrink-0 ${tagStyle}`}>
                    {label}
                  </span>
                  <span className="text-sky-300 font-bold shrink-0">[{ev.botBadge}]</span>
                  <span className="text-slate-300 truncate">{ev.text}</span>
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}

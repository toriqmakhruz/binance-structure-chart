import React, { useState, useEffect } from 'react'
import {
  X,
  Compass,
  FlaskConical,
  CalendarClock,
  Newspaper,
  CheckCircle2,
  XCircle,
  Activity,
  ShieldAlert,
  TrendingUp,
  TrendingDown,
  Minus,
  Eye,
  EyeOff,
  Loader2
} from 'lucide-react'
import {
  ForecastResult,
  ForecastBacktest1YResponse,
  ForecastBacktestMarker
} from '../../types/analysis'
import { fetchForecastBacktest1Y } from '../../services/api'
import { formatPrice } from '../../utils/formatters'

interface ForecastQuantModalProps {
  isOpen: boolean
  onClose: () => void
  symbol: string
  timeframe: string
  market: 'spot' | 'futures'
  forecast?: ForecastResult
  showMarkersOnChart: boolean
  onToggleMarkersOnChart: (enabled: boolean) => void
  onBacktestResult?: (markers: ForecastBacktestMarker[]) => void
}

export const ForecastQuantModal: React.FC<ForecastQuantModalProps> = ({
  isOpen,
  onClose,
  symbol,
  timeframe,
  market,
  forecast,
  showMarkersOnChart,
  onToggleMarkersOnChart,
  onBacktestResult
}) => {
  const defaultTf: '15m' | '1h' | '4h' =
    timeframe === '15m' || timeframe === '1h' || timeframe === '4h' ? timeframe : '1h'

  const [btTf, setBtTf] = useState<'15m' | '1h' | '4h'>(defaultTf)
  const [btHorizon, setBtHorizon] = useState<number>(defaultTf === '15m' ? 16 : 12)
  const [btDays, setBtDays] = useState<number>(365)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [btData, setBtData] = useState<ForecastBacktest1YResponse | null>(null)

  useEffect(() => {
    if (timeframe === '15m' || timeframe === '1h' || timeframe === '4h') {
      setBtTf(timeframe)
      setBtHorizon(timeframe === '15m' ? 16 : 12)
    }
  }, [timeframe, symbol])

  if (!isOpen) return null

  const runBacktest = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchForecastBacktest1Y(symbol, btTf, btHorizon, btDays, market)
      if (!res.success) {
        setError(res.message || 'Gagal menjalankan backtest forecast.')
      } else {
        setBtData(res)
        if (onBacktestResult) {
          onBacktestResult(res.recent_markers || [])
        }
      }
    } catch (e: any) {
      setError(e?.message || 'Error koneksi ke server backtest forecast.')
    } finally {
      setLoading(false)
    }
  }

  const diag = forecast?.quant_diagnostics
  const news = forecast?.news_impact
  const upcoming = forecast?.upcoming_events || []
  const trend = forecast?.predicted_trend || 'NEUTRAL'
  const tier = forecast?.conviction_tier || 'NEUTRAL'

  const trendColor =
    trend === 'BULLISH'
      ? 'text-emerald-400 border-emerald-500/40 bg-emerald-500/10'
      : trend === 'BEARISH'
        ? 'text-rose-400 border-rose-500/40 bg-rose-500/10'
        : 'text-amber-300 border-amber-500/40 bg-amber-500/10'

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-5xl max-h-[90vh] bg-[#0d1117] border border-slate-700/80 rounded-xl shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 py-3 bg-[#151b26] border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-amber-500/15 border border-amber-500/40 flex items-center justify-center shrink-0">
              <Compass className="w-4 h-4 text-amber-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-black text-white tracking-wide truncate">
                QUANTUM MACRO FORECAST &amp; 1-YEAR AUDIT — {symbol} ({timeframe.toUpperCase()})
              </h2>
              <p className="text-[11px] text-slate-400 truncate">
                Triple-Barrier Matematis + EWMA Fat-Tail Cone + Kalender Berita Makro (0.0s Zero-Lookahead)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800/80 hover:bg-slate-700 text-slate-300 hover:text-white cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          {/* SECTION 1: LIVE CALIBRATED FORECAST + UPCOMING MACRO NEWS */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            {/* Live Signal Card */}
            <div className="bg-[#131924] border border-slate-800 rounded-xl p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Live Forecast Saat Ini
                </span>
                <span className={`px-2 py-0.5 rounded text-[10px] font-black border ${trendColor} flex items-center gap-1`}>
                  {trend === 'BULLISH' ? <TrendingUp className="w-3 h-3" /> : trend === 'BEARISH' ? <TrendingDown className="w-3 h-3" /> : <Minus className="w-3 h-3" />}
                  {trend} {tier !== 'NEUTRAL' ? `(${tier})` : '(RANGE)'}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div className="bg-[#0b0e14] rounded-lg p-2 border border-slate-800/80">
                  <div className="text-[10px] text-slate-400">Prob. Arah (1:1 Barrier)</div>
                  <div className="text-base font-black font-mono text-white">
                    {forecast?.forecast_probability != null ? `${forecast.forecast_probability.toFixed(1)}%` : '50.0%'}
                  </div>
                  <div className="text-[10px] text-slate-500 font-mono">
                    Naik {forecast?.p_up_pct ?? 50}% | Turun {forecast?.p_down_pct ?? 50}%
                  </div>
                </div>
                <div className="bg-[#0b0e14] rounded-lg p-2 border border-slate-800/80">
                  <div className="text-[10px] text-slate-400">Peluang Sentuh Target</div>
                  <div className="text-base font-black font-mono text-cyan-300">
                    {forecast?.target_reach_prob_pct != null ? `${forecast.target_reach_prob_pct.toFixed(1)}%` : '50.0%'}
                  </div>
                  <div className="text-[10px] text-slate-500 font-mono">
                    Vol {diag ? `${diag.ewma_sigma_horizon_pct}%` : '-'} ({forecast?.horizon_candles || 12} bar)
                  </div>
                </div>
              </div>

              {forecast?.target_price_zone && forecast?.invalidation_price_zone && (
                <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                  <div className="bg-emerald-950/30 border border-emerald-500/30 rounded px-2 py-1.5">
                    <span className="text-slate-400 block text-[9px]">TARGET ZONE (+0.8σ)</span>
                    <span className="text-emerald-300 font-bold">${formatPrice(forecast.target_price_zone)}</span>
                  </div>
                  <div className="bg-rose-950/30 border border-rose-500/30 rounded px-2 py-1.5">
                    <span className="text-slate-400 block text-[9px]">INVALIDASI (-0.8σ)</span>
                    <span className="text-rose-300 font-bold">${formatPrice(forecast.invalidation_price_zone)}</span>
                  </div>
                </div>
              )}

              {diag && (
                <div className="text-[10px] text-slate-400 space-y-1 pt-1 border-t border-slate-800/80 font-mono">
                  <div className="flex justify-between">
                    <span>BTC 4H Compass:</span>
                    <span className="text-slate-200 font-bold">{diag.btc_4h_regime} (ADX {diag.btc_4h_adx})</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Struktur Koin 4H / 1H:</span>
                    <span className="text-slate-200 font-bold">{diag.coin_4h_bias} / {diag.coin_1h_bias}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Fat-Tail Quantiles:</span>
                    <span className="text-amber-300">q80={diag.q80_mult}σ | q95={diag.q95_mult}σ</span>
                  </div>
                </div>
              )}
            </div>

            {/* Upcoming Macro Calendar Card */}
            <div className="bg-[#131924] border border-slate-800 rounded-xl p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                  <CalendarClock className="w-3.5 h-3.5" />
                  Jadwal Berita Makro Mendatang
                </span>
                {diag?.event_variance_expanded && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40 text-[9px] font-bold">
                    CONE +22% AKTIF
                  </span>
                )}
              </div>

              {diag?.event_warning && (
                <div className="p-2 rounded-lg bg-amber-950/40 border border-amber-500/40 text-amber-200 text-[10.5px] flex items-start gap-1.5">
                  <ShieldAlert className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                  <span>{diag.event_warning}</span>
                </div>
              )}

              {upcoming.length === 0 ? (
                <div className="text-[11px] text-slate-500 py-4 text-center">
                  Tidak ada jadwal rilis HIGH/MEDIUM USD dalam 7 hari ke depan.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                  {upcoming.slice(0, 5).map((ev, i) => (
                    <div
                      key={`${ev.timestamp}_${i}`}
                      className={`p-2 rounded-lg border flex items-center justify-between gap-2 ${
                        ev.in_horizon
                          ? 'bg-amber-950/30 border-amber-500/40'
                          : 'bg-[#0b0e14] border-slate-800/80'
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`px-1 py-0.5 rounded text-[9px] font-black ${
                              ev.impact === 'HIGH'
                                ? 'bg-rose-500/25 text-rose-300'
                                : 'bg-amber-500/20 text-amber-300'
                            }`}
                          >
                            {ev.impact}
                          </span>
                          <span className="font-bold text-slate-200 truncate">{ev.short_label || ev.title}</span>
                        </div>
                        <div className="text-[9.5px] text-slate-500 truncate mt-0.5">{ev.title}</div>
                      </div>
                      <div className="text-right shrink-0 font-mono">
                        <div className="text-[11px] font-bold text-amber-300">
                          {ev.hours_away != null ? (ev.hours_away < 24 ? `${ev.hours_away}j` : `${(ev.hours_away / 24).toFixed(1)}h`) : '-'}
                        </div>
                        <div className="text-[9px] text-slate-500">
                          {ev.in_horizon ? 'DI HORIZON' : 'MENDATANG'}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Live Breaking News Overlay */}
            <div className="bg-[#131924] border border-slate-800 rounded-xl p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                  <Newspaper className="w-3.5 h-3.5" />
                  Live Breaking News (6 Jam)
                </span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">
                  LIVE OVERLAY
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="bg-[#0b0e14] rounded-lg p-2 border border-slate-800/80">
                  <div className="text-[10px] text-slate-400">Sentimen RSS</div>
                  <div
                    className={`text-sm font-black font-mono ${
                      news?.bias === 'BULLISH'
                        ? 'text-emerald-400'
                        : news?.bias === 'BEARISH'
                          ? 'text-rose-400'
                          : 'text-slate-300'
                    }`}
                  >
                    {news?.bias || 'NEUTRAL'} ({news ? `${news.score >= 0 ? '+' : ''}${news.score}` : '0'})
                  </div>
                  <div className="text-[9.5px] text-slate-500">
                    Tilt dibatasi: {news ? `${(news.live_prob_tilt * 100).toFixed(1)}%` : '0.0%'}
                  </div>
                </div>
                <div className="bg-[#0b0e14] rounded-lg p-2 border border-slate-800/80">
                  <div className="text-[10px] text-slate-400">Fear &amp; Greed</div>
                  <div className="text-sm font-black font-mono text-white">
                    {news?.fear_greed_value ?? 50}
                  </div>
                  <div className="text-[9.5px] text-slate-400 truncate">
                    {news?.fear_greed_label || 'Neutral'}
                  </div>
                </div>
              </div>
              <div className="bg-[#0b0e14] rounded-lg p-2 border border-slate-800/80 text-[10.5px] text-slate-300">
                <div className="text-[9px] uppercase text-slate-500 font-bold mb-0.5">
                  Headline Terbaru ({news?.recent_articles_6h ?? 0} artikel 6j)
                </div>
                <div className="line-clamp-3 leading-relaxed">
                  {news?.top_headline || 'Belum ada berita Tier-1 berdampak tinggi dalam 6 jam terakhir.'}
                </div>
              </div>
            </div>
          </div>

          {/* SECTION 2: 1-YEAR PURGED WALK-FORWARD BACKTEST ENGINE */}
          <div className="bg-[#131924] border border-slate-700/80 rounded-xl p-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-xs sm:text-sm font-black text-white flex items-center gap-2">
                  <FlaskConical className="w-4 h-4 text-emerald-400" />
                  AUDIT BACKTEST FORECAST 1 TAHUN (0.0s ZERO-LOOKAHEAD)
                </h3>
                <p className="text-[10.5px] text-slate-400 mt-0.5">
                  Menghitung jujur berapa kali prediksi <span className="text-emerald-300 font-bold">BENAR</span> vs{' '}
                  <span className="text-rose-300 font-bold">SALAH</span> pada jendela non-overlapping sepanjang 365 hari + jadwal historis FOMC/CPI/NFP.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={btTf}
                  onChange={(e) => {
                    const v = e.target.value as '15m' | '1h' | '4h'
                    setBtTf(v)
                    setBtHorizon(v === '15m' ? 16 : 12)
                  }}
                  className="bg-[#0b0e14] border border-slate-700 rounded-lg px-2 py-1.5 text-[11px] font-mono text-white"
                >
                  <option value="15m">TF 15m</option>
                  <option value="1h">TF 1H (Rekomendasi)</option>
                  <option value="4h">TF 4H</option>
                </select>

                <select
                  value={btHorizon}
                  onChange={(e) => setBtHorizon(Number(e.target.value))}
                  className="bg-[#0b0e14] border border-slate-700 rounded-lg px-2 py-1.5 text-[11px] font-mono text-white"
                >
                  <option value={12}>Horizon 12 Bar</option>
                  <option value={16}>Horizon 16 Bar</option>
                  <option value={24}>Horizon 24 Bar</option>
                </select>

                <select
                  value={btDays}
                  onChange={(e) => setBtDays(Number(e.target.value))}
                  className="bg-[#0b0e14] border border-slate-700 rounded-lg px-2 py-1.5 text-[11px] font-mono text-white"
                >
                  <option value={90}>90 Hari</option>
                  <option value={180}>180 Hari</option>
                  <option value={365}>365 Hari (1 Tahun)</option>
                </select>

                <button
                  type="button"
                  onClick={runBacktest}
                  disabled={loading}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-black font-black text-[11px] flex items-center gap-1.5 cursor-pointer transition-colors"
                >
                  {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Activity className="w-3.5 h-3.5" />}
                  {loading ? 'Menghitung 365 Hari...' : 'Jalankan Backtest 1 Tahun'}
                </button>
              </div>
            </div>

            {error && (
              <div className="p-3 rounded-lg bg-rose-950/50 border border-rose-500/40 text-rose-300 text-xs">
                {error}
              </div>
            )}

            {btData && btData.success && (
              <div className="space-y-4">
                {/* Main KPI Row */}
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
                  <div className="bg-[#0b0e14] border border-emerald-500/35 rounded-xl p-3">
                    <div className="text-[10px] text-slate-400 font-bold uppercase">
                      Symmetric 1:1 Barrier (±0.8σ)
                    </div>
                    <div className="text-xl font-black font-mono text-emerald-400 mt-1">
                      {btData.summary.sym_accuracy_pct}%
                    </div>
                    <div className="flex items-center gap-2 mt-1 text-[11px] font-mono">
                      <span className="text-emerald-300 flex items-center gap-0.5">
                        <CheckCircle2 className="w-3 h-3" /> {btData.summary.sym_right} Benar
                      </span>
                      <span className="text-rose-400 flex items-center gap-0.5">
                        <XCircle className="w-3 h-3" /> {btData.summary.sym_wrong} Salah
                      </span>
                    </div>
                  </div>

                  <div className="bg-[#0b0e14] border border-cyan-500/35 rounded-xl p-3">
                    <div className="text-[10px] text-slate-400 font-bold uppercase">
                      Target-Zone Reach (+0.6σ / -1σ)
                    </div>
                    <div className="text-xl font-black font-mono text-cyan-300 mt-1">
                      {btData.summary.target_accuracy_pct}%
                    </div>
                    <div className="flex items-center gap-2 mt-1 text-[11px] font-mono">
                      <span className="text-emerald-300">{btData.summary.target_right} Benar</span>
                      <span className="text-rose-400">{btData.summary.target_wrong} Salah</span>
                    </div>
                  </div>

                  <div className="bg-[#0b0e14] border border-amber-500/35 rounded-xl p-3">
                    <div className="text-[10px] text-slate-400 font-bold uppercase">
                      Kalibrasi Kerucut (80% / 95%)
                    </div>
                    <div className="text-xl font-black font-mono text-amber-300 mt-1">
                      {btData.summary.cone80_coverage_pct}% / {btData.summary.cone95_coverage_pct}%
                    </div>
                    <div className="text-[10px] text-slate-400 mt-1 font-mono">
                      {btData.summary.total_windows} jendela ({btData.actual_days} hari)
                    </div>
                  </div>

                  <div className="bg-[#0b0e14] border border-violet-500/35 rounded-xl p-3">
                    <div className="text-[10px] text-slate-400 font-bold uppercase">
                      Brier Score (vs 0.2500 Acak)
                    </div>
                    <div className="text-xl font-black font-mono text-violet-300 mt-1">
                      {btData.summary.brier_score.toFixed(4)}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-1 font-mono">
                      Skill: {btData.summary.brier_skill_pct >= 0 ? '+' : ''}{btData.summary.brier_skill_pct}% | Skip: {btData.summary.neutral_skipped}
                    </div>
                  </div>
                </div>

                {/* Chart Marker Toggle */}
                <div className="flex flex-wrap items-center justify-between gap-2 bg-[#0b0e14] border border-slate-800 rounded-lg px-3 py-2">
                  <span className="text-[11px] text-slate-300">
                    Selesai dalam <span className="font-mono text-white font-bold">{btData.elapsed_sec}s</span> • Horizon{' '}
                    <span className="font-mono text-amber-300 font-bold">{btData.horizon_hours} jam</span> ({btData.horizon_candles} bar {btData.timeframe.toUpperCase()}) •{' '}
                    <span className="text-emerald-400 font-bold">0.0s Zero-Lookahead Verified</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => onToggleMarkersOnChart(!showMarkersOnChart)}
                    className={`px-2.5 py-1 rounded-lg border text-[11px] font-bold flex items-center gap-1.5 cursor-pointer transition-all ${
                      showMarkersOnChart
                        ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/50'
                        : 'bg-slate-800 text-slate-300 border-slate-700 hover:text-white'
                    }`}
                  >
                    {showMarkersOnChart ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                    {showMarkersOnChart ? 'Titik ✅/❌ Aktif di Chart' : 'Tampilkan Titik ✅/❌ di Chart'}
                  </button>
                </div>

                {/* Breakdown Grids: Tier + Direction + Event Days */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {/* By Conviction Tier */}
                  <div className="bg-[#0b0e14] border border-slate-800 rounded-xl p-3 space-y-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Akurasi per Conviction Tier</div>
                    {(['HIGH', 'MODERATE'] as const).map((tk) => {
                      const row = btData.tier_stats[tk]
                      if (!row) return null
                      return (
                        <div key={tk} className="flex items-center justify-between text-[11px] font-mono border-b border-slate-800/60 pb-1.5">
                          <span className={tk === 'HIGH' ? 'text-emerald-300 font-bold' : 'text-cyan-300 font-bold'}>
                            {tk === 'HIGH' ? 'TIER A+ (ADX≥24)' : 'TIER B (ADX≥20)'}
                          </span>
                          <span className="text-white">
                            {row.sym_right}W/{row.sym_wrong}L (<b>{row.sym_accuracy_pct}%</b>)
                          </span>
                        </div>
                      )
                    })}
                    <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
                      <span>NEUTRAL / CHOP (Skip)</span>
                      <span>{btData.summary.neutral_skipped} jendela</span>
                    </div>
                  </div>

                  {/* By Direction */}
                  <div className="bg-[#0b0e14] border border-slate-800 rounded-xl p-3 space-y-2">
                    <div className="text-[10px] font-bold uppercase text-slate-400">Akurasi BULLISH vs BEARISH</div>
                    {(['BULLISH', 'BEARISH'] as const).map((dk) => {
                      const row = btData.direction_stats[dk]
                      if (!row) return null
                      return (
                        <div key={dk} className="flex items-center justify-between text-[11px] font-mono border-b border-slate-800/60 pb-1.5">
                          <span className={dk === 'BULLISH' ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                            {dk}
                          </span>
                          <span className="text-white">
                            {row.sym_right}W/{row.sym_wrong}L (<b>{row.sym_accuracy_pct}%</b>) | Tgt {row.tgt_accuracy_pct}%
                          </span>
                        </div>
                      )
                    })}
                  </div>

                  {/* Normal vs Macro Event Days */}
                  <div className="bg-[#0b0e14] border border-slate-800 rounded-xl p-3 space-y-2">
                    <div className="text-[10px] font-bold uppercase text-amber-300">Hari Normal vs Hari Berita (FOMC/CPI/NFP)</div>
                    {(['normal', 'macro_event'] as const).map((ek) => {
                      const row = btData.event_comparison[ek]
                      if (!row) return null
                      return (
                        <div key={ek} className="flex items-center justify-between text-[11px] font-mono border-b border-slate-800/60 pb-1.5">
                          <span className={ek === 'macro_event' ? 'text-amber-300 font-bold' : 'text-slate-300'}>
                            {ek === 'macro_event' ? `⚡ Berita (${row.windows})` : `Normal (${row.windows})`}
                          </span>
                          <span className="text-white">
                            Cone80: <b>{row.cone80_pct}%</b> | 1:1: {row.sym_accuracy_pct}%
                          </span>
                        </div>
                      )
                    })}
                  </div>
                </div>

                {/* Monthly Breakdown Table */}
                {btData.monthly_stats.length > 0 && (
                  <div className="bg-[#0b0e14] border border-slate-800 rounded-xl overflow-hidden">
                    <div className="px-3 py-2 border-b border-slate-800 text-[10px] font-bold uppercase text-slate-400">
                      Rincian Per Bulan (1 Tahun Penuh)
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left font-mono text-[11px]">
                        <thead className="bg-[#151b26] text-slate-400 text-[10px]">
                          <tr>
                            <th className="px-3 py-1.5">Bulan</th>
                            <th className="px-3 py-1.5 text-right">Jendela</th>
                            <th className="px-3 py-1.5 text-right">1:1 Benar</th>
                            <th className="px-3 py-1.5 text-right">1:1 Salah</th>
                            <th className="px-3 py-1.5 text-right">Akurasi 1:1</th>
                            <th className="px-3 py-1.5 text-right">Target Zone</th>
                            <th className="px-3 py-1.5 text-right">Cone 80%</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {btData.monthly_stats.map((m) => (
                            <tr key={m.month} className="hover:bg-slate-800/30">
                              <td className="px-3 py-1.5 text-slate-200 font-bold">{m.month}</td>
                              <td className="px-3 py-1.5 text-right text-slate-400">{m.windows}</td>
                              <td className="px-3 py-1.5 text-right text-emerald-400">{m.sym_right}</td>
                              <td className="px-3 py-1.5 text-right text-rose-400">{m.sym_wrong}</td>
                              <td className={`px-3 py-1.5 text-right font-bold ${m.sym_accuracy_pct >= 55 ? 'text-emerald-300' : m.sym_accuracy_pct >= 50 ? 'text-amber-300' : 'text-rose-300'}`}>
                                {m.sym_right + m.sym_wrong > 0 ? `${m.sym_accuracy_pct}%` : '-'}
                              </td>
                              <td className="px-3 py-1.5 text-right text-cyan-300">
                                {m.tgt_right + m.tgt_wrong > 0 ? `${m.tgt_accuracy_pct}%` : '-'}
                              </td>
                              <td className="px-3 py-1.5 text-right text-amber-200">{m.cone80_pct}%</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

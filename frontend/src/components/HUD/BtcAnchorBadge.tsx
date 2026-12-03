import React, { useState, useEffect, useCallback } from 'react'
import { fetchMarketXray } from '../../services/api'
import { MarketXrayData } from '../../types/marketXray'
import { formatPrice, formatCompactDeltaUsd } from '../../utils/formatters'

interface BtcAnchorBadgeProps {
  market: 'spot' | 'futures'
}

export const BtcAnchorBadge: React.FC<BtcAnchorBadgeProps> = ({ market = 'futures' }) => {
  const [btcData, setBtcData] = useState<MarketXrayData | null>(null)

  const loadBtc = useCallback(async () => {
    try {
      const res = await fetchMarketXray('BTCUSDT', market)
      if (res && res.current_price > 0) {
        setBtcData(res)
      }
    } catch {
      // Silent fallback on transient network hiccup
    }
  }, [market])

  useEffect(() => {
    loadBtc()
    const timer = setInterval(loadBtc, 20000)
    return () => clearInterval(timer)
  }, [loadBtc])

  if (!btcData) return null

  const price = btcData.current_price
  const chg30m = btcData.spot_vs_futures?.price_change_30m_pct ?? btcData.oi_regime?.price_change_pct ?? 0
  const oiRegime = btcData.oi_regime?.regime || 'NEUTRAL'
  const cvdRegime = btcData.spot_vs_futures?.regime || 'NEUTRAL'

  let tag = 'CHOP / NETRAL'
  let badgeClass = 'bg-slate-800/70 text-slate-300 border-slate-700/60'
  let dotClass = 'bg-amber-400'

  if (oiRegime === 'LONG_LIQUIDATION_FLUSH') {
    tag = 'LONG FLUSH'
    badgeClass = 'bg-rose-950/75 text-rose-300 border-rose-500/60 animate-pulse'
    dotClass = 'bg-rose-400'
  } else if (oiRegime === 'SHORT_COVERING_SQUEEZE') {
    tag = 'SHORT SQUEEZE'
    badgeClass = 'bg-emerald-950/75 text-emerald-300 border-emerald-500/60'
    dotClass = 'bg-emerald-400'
  } else if (
    oiRegime === 'LONG_BUILD_UP' ||
    cvdRegime === 'ALIGNED_BULLISH' ||
    cvdRegime === 'SPOT_ABSORPTION_BULLISH'
  ) {
    tag = 'BULLISH'
    badgeClass = 'bg-emerald-950/60 text-emerald-300 border-emerald-600/50'
    dotClass = 'bg-emerald-400'
  } else if (
    oiRegime === 'SHORT_BUILD_UP' ||
    cvdRegime === 'ALIGNED_BEARISH' ||
    cvdRegime === 'SPOT_DISTRIBUTION_BEARISH'
  ) {
    tag = 'BEARISH'
    badgeClass = 'bg-rose-950/60 text-rose-300 border-rose-600/50'
    dotClass = 'bg-rose-400'
  }

  const spotCvd = btcData.spot_vs_futures?.spot_cvd_30m_usd ?? 0
  const futCvd = btcData.spot_vs_futures?.futures_cvd_30m_usd ?? 0
  const tooltip = [
    `BTC Anchor (${market.toUpperCase()})`,
    `Harga: $${formatPrice(price)} (${chg30m >= 0 ? '+' : ''}${chg30m.toFixed(2)}% / 30m)`,
    `OI Regime: ${oiRegime.replace(/_/g, ' ')}`,
    `CVD Spot: ${formatCompactDeltaUsd(spotCvd)} | Futures: ${formatCompactDeltaUsd(futCvd)}`,
    `Panduan: Hindari Long altcoin saat BTC LONG FLUSH / BEARISH.`
  ].join('\n')

  return (
    <div
      title={tooltip}
      className={`hidden sm:flex items-center space-x-1.5 px-2 py-0.5 md:py-1 rounded-md border text-[10px] md:text-[11px] font-mono select-none shrink-0 cursor-help transition-all ${badgeClass}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotClass}`} />
      <span className="font-extrabold text-[#f7931a]">₿</span>
      <span className="font-bold text-white">${formatPrice(price)}</span>
      <span className={`text-[9.5px] font-bold ${chg30m >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
        {chg30m >= 0 ? '+' : ''}{chg30m.toFixed(2)}%
      </span>
      <span className="text-slate-500 hidden lg:inline">•</span>
      <span className="font-extrabold tracking-tight hidden lg:inline">{tag}</span>
    </div>
  )
}

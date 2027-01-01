import {
  FullAnalysisResponse,
  AppSettings,
  ValidSetupsResponse,
  TradeBalanceResponse,
  TradeOrderRequest,
  TradeOrderResponse,
  OpenInterestData,
  FundingRateData
} from '../types/analysis'

const API_BASE = '/api'

export const defaultAppSettings: AppSettings = {
  swingLength: 5,
  fvgMinPct: 0.05,
  forecastHorizon: 20,
  htf: '4h',
  setupMode: 'standard'
}

export async function fetchSymbols(market: 'spot' | 'futures' = 'futures') {
  const resp = await fetch(`${API_BASE}/symbols?market=${market}`)
  if (!resp.ok) {
    throw new Error(`Failed to fetch symbols: ${resp.statusText}`)
  }
  const data = await resp.json()
  return data.symbols || []
}

export async function fetchAnalysis(
  symbol: string,
  timeframe: string,
  market: 'spot' | 'futures' = 'futures',
  settings: AppSettings = defaultAppSettings
): Promise<FullAnalysisResponse> {
  const activeSettings = settings || defaultAppSettings
  const params = new URLSearchParams({
    symbol,
    timeframe,
    market,
    swing_length: (activeSettings.swingLength || 5).toString(),
    fvg_min_pct: (activeSettings.fvgMinPct || 0.05).toString(),
    forecast_horizon: (activeSettings.forecastHorizon || 20).toString(),
  })

  if (activeSettings.htf && activeSettings.htf !== 'none') {
    params.append('htf', activeSettings.htf)
  }

  if (activeSettings.setupMode) {
    params.append('setup_mode', activeSettings.setupMode)
  }

  const resp = await fetch(`${API_BASE}/analysis?${params.toString()}`)
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : (err.detail?.message || 'Analysis request failed'))
  }

  return await resp.json()
}

export async function fetchOpenInterest(symbol: string, timeframe: string = '15m'): Promise<OpenInterestData | null> {
  try {
    const resp = await fetch(`${API_BASE}/open-interest?symbol=${encodeURIComponent(symbol.toUpperCase())}&timeframe=${encodeURIComponent(timeframe)}`)
    if (!resp.ok) return null
    return await resp.json()
  } catch (err) {
    console.debug('Failed to fetch open interest:', err)
    return null
  }
}

export async function fetchFundingRate(symbol: string): Promise<FundingRateData | null> {
  try {
    const resp = await fetch(`${API_BASE}/funding-rate?symbol=${encodeURIComponent(symbol.toUpperCase())}`)
    if (!resp.ok) return null
    return await resp.json()
  } catch (err) {
    console.debug('Failed to fetch funding rate:', err)
    return null
  }
}

export async function fetchValidSetups(
  timeframe: string,
  market: 'spot' | 'futures' = 'futures',
  settings: AppSettings = defaultAppSettings,
  forceRefresh = false
): Promise<ValidSetupsResponse> {
  const activeSettings = settings || defaultAppSettings
  const params = new URLSearchParams({
    timeframe,
    market,
    swing_length: (activeSettings.swingLength || 5).toString(),
    fvg_min_pct: (activeSettings.fvgMinPct || 0.05).toString(),
    forecast_horizon: (activeSettings.forecastHorizon || 20).toString(),
    scan_limit: '24',
    force_refresh: forceRefresh ? 'true' : 'false'
  })

  if (activeSettings.htf && activeSettings.htf !== 'none') {
    params.append('htf', activeSettings.htf)
  }

  if (activeSettings.setupMode) {
    params.append('setup_mode', activeSettings.setupMode)
  }

  const resp = await fetch(`${API_BASE}/setups?${params.toString()}`)
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : (err.detail?.message || 'Setup scan failed'))
  }

  return await resp.json()
}

export async function testTradeConnection(
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string
): Promise<{ success: boolean; message: string; canTrade?: boolean }> {
  const resp = await fetch(`${API_BASE}/trade/test-connection`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || ''
    })
  })
  return await resp.json()
}

export async function fetchTradeBalance(
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string
): Promise<TradeBalanceResponse> {
  const resp = await fetch(`${API_BASE}/trade/balance`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || ''
    })
  })
  return await resp.json()
}

export async function fetchTradeRules(
  symbol: string,
  market: 'spot' | 'futures' = 'futures',
  mode: 'demo' | 'live' = 'demo'
) {
  const params = new URLSearchParams({ symbol, market, mode })
  const resp = await fetch(`${API_BASE}/trade/rules?${params.toString()}`)
  if (!resp.ok) return null
  return await resp.json()
}

export async function executeTradeOrder(req: TradeOrderRequest): Promise<TradeOrderResponse> {
  const resp = await fetch(`${API_BASE}/trade/order`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req)
  })
  return await resp.json()
}

export async function fetchOpenPositions(
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string,
  symbol?: string
): Promise<{ success: boolean; total_unrealized_pnl: number; positions: any[]; message?: string }> {
  const resp = await fetch(`${API_BASE}/trade/positions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || '',
      symbol: symbol || undefined
    })
  })
  return await resp.json()
}

export async function fetchOpenOrders(
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string,
  symbol?: string
): Promise<{ success: boolean; orders: any[]; message?: string }> {
  const resp = await fetch(`${API_BASE}/trade/open-orders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || '',
      symbol: symbol || undefined
    })
  })
  return await resp.json()
}

export async function closeTradePosition(
  symbol: string,
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string
): Promise<{ success: boolean; message: string }> {
  const resp = await fetch(`${API_BASE}/trade/close-position`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      symbol,
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || ''
    })
  })
  return await resp.json()
}

export async function cancelTradeOrder(
  symbol: string,
  orderId: number,
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string
): Promise<{ success: boolean; message: string }> {
  const resp = await fetch(`${API_BASE}/trade/cancel-order`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      symbol,
      order_id: orderId,
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || ''
    })
  })
  return await resp.json()
}

export async function setPositionBrackets(
  symbol: string,
  stopLoss: number | null,
  takeProfit: number | null,
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string
): Promise<{ success: boolean; message: string; bracket_orders?: any }> {
  const resp = await fetch(`${API_BASE}/trade/set-brackets`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      symbol,
      stop_loss: stopLoss,
      take_profit: takeProfit,
      market,
      mode,
      api_key: apiKey || '',
      api_secret: apiSecret || ''
    })
  })
  return await resp.json()
}

export interface ServerCredentialsData {
  demoApiKey?: string
  demoApiSecret?: string
  liveApiKey?: string
  liveApiSecret?: string
  mode?: 'demo' | 'live'
  useSimulatedDemo?: boolean
}

export async function fetchServerCredentials(): Promise<ServerCredentialsData> {
  try {
    const resp = await fetch(`${API_BASE}/trade/credentials`)
    if (resp.ok) {
      return await resp.json()
    }
  } catch (err) {
    console.warn('Failed to fetch server credentials:', err)
  }
  return {}
}

export async function saveServerCredentials(data: ServerCredentialsData): Promise<{ success: boolean; credentials?: ServerCredentialsData }> {
  try {
    const resp = await fetch(`${API_BASE}/trade/credentials`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    })
    if (resp.ok) {
      return await resp.json()
    }
  } catch (err) {
    console.warn('Failed to save server credentials:', err)
  }
  return { success: false }
}

export interface UserPreferencesPayload {
  layout?: string
  market?: 'spot' | 'futures'
  symbol?: string
  timeframe?: string
  setupMode?: string
  visibility?: any
  paneVisibility?: any
  appSettings?: any
  marketSessionSettings?: any
  autoFibSettings?: any
  vpvrSettings?: any
  orderflowSettings?: any
  drawingsBySymbol?: any
  updated_at?: number
  [key: string]: any
}

export async function fetchUserPreferences(): Promise<UserPreferencesPayload> {
  try {
    const resp = await fetch(`${API_BASE}/user-preferences`)
    if (resp.ok) {
      return await resp.json()
    }
  } catch (err) {
    console.warn('Failed to fetch user preferences from server:', err)
  }
  return {}
}

export async function saveUserPreferences(data: UserPreferencesPayload): Promise<{ success: boolean; updated_at?: number }> {
  try {
    const resp = await fetch(`${API_BASE}/user-preferences`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    })
    if (resp.ok) {
      return await resp.json()
    }
  } catch (err) {
    console.warn('Failed to save user preferences to server:', err)
  }
  return { success: false }
}


export interface TradeHistoryItem {
  id: string
  symbol: string
  side: 'LONG' | 'SHORT' | 'BUY' | 'SELL' | 'PROFIT' | 'LOSS' | 'WIN'
  entryPrice?: number | null
  closePrice?: number | null
  price?: number | null
  quantity?: number
  margin?: number
  leverage?: number
  realizedPnl: number
  grossPnl?: number
  fee?: number
  netPnl?: number
  roePct?: number | null
  commission?: number
  time: number
  reason?: string
  is_simulated?: boolean
}

export interface TradeHistoryResponse {
  success: boolean
  mode: string
  market: string
  is_simulated?: boolean
  total_realized_pnl: number
  total_fee?: number
  net_realized_pnl?: number
  win_rate_pct: number
  total_trades: number
  winning_trades: number
  losing_trades: number
  trades: TradeHistoryItem[]
  warning?: string
  message?: string
}

export async function fetchTradeHistory(
  market: 'spot' | 'futures',
  mode: 'demo' | 'live',
  apiKey?: string,
  apiSecret?: string,
  symbol?: string,
  limit: number = 50
): Promise<TradeHistoryResponse> {
  try {
    const resp = await fetch(`${API_BASE}/trade/history`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        market,
        mode,
        api_key: apiKey || '',
        api_secret: apiSecret || '',
        symbol: symbol || undefined,
        limit
      })
    })
    return await resp.json()
  } catch (err: any) {
    return {
      success: false,
      mode,
      market,
      total_realized_pnl: 0,
      win_rate_pct: 0,
      total_trades: 0,
      winning_trades: 0,
      losing_trades: 0,
      trades: [],
      message: err?.message || 'Gagal mengambil riwayat trade'
    }
  }
}

export async function clearTradeHistory(): Promise<{ success: boolean; message?: string }> {
  try {
    const resp = await fetch(`${API_BASE}/trade/history/clear`, {
      method: 'POST'
    })
    return await resp.json()
  } catch (err: any) {
    return { success: false, message: err?.message || 'Gagal membersihkan riwayat trade' }
  }
}


export interface TelegramSettings {
  enabled: boolean
  bot_token?: string
  bot_token_masked?: string
  has_token?: boolean
  chat_id: string
  min_rr: number
  market: 'spot' | 'futures'
  timeframe: string
  scan_interval_seconds: number
  min_confluence_score: number
  is_running?: boolean
  notify_setup_radar?: boolean
  notify_smart_div?: boolean
  notify_squeeze?: boolean
  notify_news?: boolean
}

export async function fetchTelegramSettings(): Promise<TelegramSettings | null> {
  try {
    const resp = await fetch(`${API_BASE}/telegram/settings`)
    if (!resp.ok) return null
    return await resp.json()
  } catch (err) {
    console.error('Failed to fetch Telegram settings:', err)
    return null
  }
}

export async function saveTelegramSettings(settings: Partial<TelegramSettings>): Promise<{ status: string; message: string; data?: TelegramSettings }> {
  const resp = await fetch(`${API_BASE}/telegram/settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(settings)
  })
  const data = await resp.json()
  if (!resp.ok) {
    throw new Error(data?.detail || 'Gagal menyimpan pengaturan Telegram')
  }
  return data
}

export async function testTelegramNotification(params: { bot_token?: string; chat_id?: string }): Promise<{ status: string; message: string }> {
  const resp = await fetch(`${API_BASE}/telegram/test`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params)
  })
  const data = await resp.json()
  if (!resp.ok) {
    throw new Error(data?.detail || 'Gagal mengirim pesan uji coba Telegram')
  }
  return data
}

import { LiquidityMatrixResponse } from '../types/liquidityMatrix'
import { MarketXrayData } from '../types/marketXray'
import { ITITelemetryResponse, ITIDataHealth } from '../types/iti'

export async function fetchLiquidityMatrix(
  symbol: string,
  market: 'spot' | 'futures' = 'futures',
  bins: number = 24
): Promise<LiquidityMatrixResponse> {
  const resp = await fetch(`${API_BASE}/market/liquidity-matrix?symbol=${encodeURIComponent(symbol)}&market=${market}&bins=${bins}`)
  if (!resp.ok) {
    throw new Error(`Failed to fetch liquidity matrix: ${resp.statusText}`)
  }
  return resp.json()
}

export async function fetchMarketXray(
  symbol: string,
  market: 'spot' | 'futures' = 'futures'
): Promise<MarketXrayData> {
  const resp = await fetch(`${API_BASE}/market/xray?symbol=${encodeURIComponent(symbol)}&market=${market}`)
  if (!resp.ok) {
    throw new Error(`Failed to fetch market xray: ${resp.statusText}`)
  }
  return resp.json()
}

export async function fetchItiTelemetry(
  symbol?: string,
  market: 'spot' | 'futures' = 'futures'
): Promise<ITITelemetryResponse> {
  const query = symbol ? `?symbol=${encodeURIComponent(symbol)}&market=${market}` : `?market=${market}`
  const resp = await fetch(`${API_BASE}/iti/telemetry${query}`)
  if (!resp.ok) {
    throw new Error(`Failed to fetch ITI telemetry: ${resp.statusText}`)
  }
  return resp.json()
}

export async function selectItiPair(
  symbol: string,
  market: 'spot' | 'futures' = 'futures'
): Promise<{ status: string; active_symbol: string; generation_id: number }> {
  const resp = await fetch(`${API_BASE}/iti/select-pair`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, market })
  })
  if (!resp.ok) {
    throw new Error(`Failed to switch active ITI pair: ${resp.statusText}`)
  }
  return resp.json()
}

export async function fetchItiDataHealth(): Promise<ITIDataHealth> {
  const resp = await fetch(`${API_BASE}/iti/data-health`)
  if (!resp.ok) {
    throw new Error(`Failed to fetch ITI data health: ${resp.statusText}`)
  }
  return resp.json()
}

export interface SmartDivergenceScanItem {
  symbol: string
  baseAsset: string
  direction: 'BULLISH' | 'BEARISH'
  grade: 'A' | 'B'
  timeframe: string
  current_price: number
  price_change_pct: number
  quote_volume: number
  entry_price: number
  stop_loss_price: number
  take_profit_price: number
  rr_ratio: number
  confirming_metrics: string[]
  reasons: string[]
  rsi_value: number
  wick_ratio_pct: number
  has_liquidity_sweep: boolean
  has_rejection_wick: boolean
  confirm_time: number
  is_active: boolean
}

export interface SmartDivergenceScanResponse {
  market: string
  timeframe: string
  scanned_count: number
  detected_count: number
  updated_at: number
  signals: SmartDivergenceScanItem[]
}

export async function fetchSmartDivergenceScan(
  timeframe: string = '15m',
  market: 'spot' | 'futures' = 'futures',
  forceRefresh: boolean = false
): Promise<SmartDivergenceScanResponse> {
  const resp = await fetch(
    `${API_BASE}/scanner/smart-divergence?market=${market}&timeframe=${timeframe}&force_refresh=${forceRefresh}`
  )
  if (!resp.ok) {
    throw new Error(`Gagal memuat scanner smart divergence: HTTP ${resp.status}`)
  }
  return resp.json()
}

export interface SqueezeCandidateItem {
  symbol: string
  baseAsset: string
  mark_price: number
  index_price: number
  funding_rate_pct: number
  funding_rate_abs: number
  annualized_apr: number
  next_funding_time: number
  time_left_str: string
  squeeze_type: 'SHORT_SQUEEZE' | 'LONG_SQUEEZE'
  bias_label: string
  grade: string
  score: number
  est_liquidation_target: number
  rationale: string
}

export interface SqueezeHunterResponse {
  market: string
  scanned_count: number
  updated_at: number
  candidates: SqueezeCandidateItem[]
}

export async function fetchSqueezeHunterScan(
  minFundingPct: number = 0.03,
  limit: number = 30
): Promise<SqueezeHunterResponse> {
  const resp = await fetch(
    `${API_BASE}/scanner/squeeze-hunter?min_funding_pct=${minFundingPct}&limit=${limit}`
  )
  if (!resp.ok) {
    throw new Error(`Gagal memuat scanner Squeeze Hunter: HTTP ${resp.status}`)
  }
  return resp.json()
}

export * from '../types/sentiment'

export async function fetchWhaleSentimentMatrix(
  symbol: string,
  market: 'spot' | 'futures' = 'futures',
  period: string = '5m'
): Promise<import('../types/sentiment').WhaleSentimentMatrixResponse> {
  const resp = await fetch(
    `${API_BASE}/market/sentiment-matrix?symbol=${symbol}&market=${market}&period=${period}`
  )
  if (!resp.ok) {
    throw new Error(`Gagal memuat Whale Sentiment Matrix: HTTP ${resp.status}`)
  }
  return resp.json()
}

export * from '../types/news'

export async function fetchNewsHub(params?: {
  symbol?: string
  category?: string
  impact?: string
  sentiment?: string
  source?: string
  q?: string
  limit?: number
  refresh?: boolean
}): Promise<import('../types/news').NewsHubResponse> {
  const qs = new URLSearchParams()
  if (params?.symbol) qs.set('symbol', params.symbol)
  if (params?.category && params.category !== 'all') qs.set('category', params.category)
  if (params?.impact && params.impact !== 'all') qs.set('impact', params.impact)
  if (params?.sentiment && params.sentiment !== 'all') qs.set('sentiment', params.sentiment)
  if (params?.source && params.source !== 'all') qs.set('source', params.source)
  if (params?.q) qs.set('q', params.q)
  if (params?.limit) qs.set('limit', String(params.limit))
  if (params?.refresh) qs.set('refresh', 'true')

  const resp = await fetch(`${API_BASE}/news/feed?${qs.toString()}`)
  if (!resp.ok) {
    throw new Error(`Gagal memuat News & Sentiment Center: HTTP ${resp.status}`)
  }
  return resp.json()
}

export interface AutoBotConfig {
  enabled: boolean
  mode: 'demo' | 'live'
  execution_style: 'semi_auto' | 'full_auto'
  setup_mode?: 'pro_shield' | 'smart_risk' | 'apex_quant' | 'craig_10x' | 'standard'
  market: 'spot' | 'futures'
  timeframe: string
  watchlist: string[]
  risk_per_trade_pct: number
  leverage: number
  max_concurrent_positions: number
  daily_loss_limit_pct: number
  min_confluence_score: number
  min_rr: number
  btc_anchor_guard: boolean
  orderflow_guard?: boolean
  news_blackout_guard: boolean
  auto_breakeven_enabled: boolean
  auto_breakeven_roe_pct: number
  cooldown_minutes: number
  order_type: 'MARKET' | 'LIMIT'
}

export interface AutoBotPendingSignal {
  id: string
  symbol: string
  direction: 'LONG' | 'SHORT'
  entry_price: number
  stop_loss: number
  take_profit: number
  risk_reward_ratio: number
  confluence_score: number
  qty: number
  created_at: number
}

export interface AutoBotLogItem {
  id: string
  time: number
  time_str: string
  level: 'INFO' | 'SUCCESS' | 'WARN' | 'ERROR'
  symbol: string
  message: string
}

export interface AutoBotStatusResponse {
  config: AutoBotConfig
  daily_stats: {
    date: string
    start_equity: number
    realized_pnl: number
    trades_executed: number
    circuit_breaker_tripped: boolean
    circuit_breaker_reason: string
  }
  pending_approvals: AutoBotPendingSignal[]
  logs: AutoBotLogItem[]
  is_worker_running: boolean
  account_equity?: number
  active_positions?: import('../types/analysis').TradePositionItem[]
}

export async function fetchAutoBotStatus(): Promise<AutoBotStatusResponse> {
  const resp = await fetch(`${API_BASE}/bot/status`)
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function updateAutoBotConfig(updates: Partial<AutoBotConfig>): Promise<AutoBotStatusResponse> {
  const resp = await fetch(`${API_BASE}/bot/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates)
  })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function scanAutoBotNow(): Promise<AutoBotStatusResponse & { success: boolean; signals_acted: number }> {
  const resp = await fetch(`${API_BASE}/bot/scan-now`, { method: 'POST' })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function approveAutoBotSignal(pendingId: string): Promise<{ success: boolean; message: string; status_data?: AutoBotStatusResponse }> {
  const resp = await fetch(`${API_BASE}/bot/approve/${pendingId}`, { method: 'POST' })
  return resp.json()
}

export async function skipAutoBotSignal(pendingId: string): Promise<{ success: boolean; message: string; status_data?: AutoBotStatusResponse }> {
  const resp = await fetch(`${API_BASE}/bot/skip/${pendingId}`, { method: 'POST' })
  return resp.json()
}

export async function triggerAutoBotKillSwitch(): Promise<AutoBotStatusResponse & { success: boolean }> {
  const resp = await fetch(`${API_BASE}/bot/kill-switch`, { method: 'POST' })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function resetPaperTradingWallet(balanceUsdt: number): Promise<{ success: boolean; balance_usdt: number; message: string }> {
  const resp = await fetch(`${API_BASE}/bot/paper-reset`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ balance_usdt: balanceUsdt })
  })
  return resp.json()
}

export interface AutoBotJournalRecord {
  id: string
  symbol: string
  direction: 'LONG' | 'SHORT'
  mode: 'demo' | 'live'
  execution_style: string
  timeframe: string
  entry_price: number
  stop_loss: number | null
  take_profit: number | null
  qty: number
  leverage: number
  confluence_score: number
  risk_reward_ratio: number
  opened_at: number
  opened_at_str: string
  status: 'OPEN' | 'CLOSED'
  be_moved: boolean
  close_price: number | null
  closed_at: number | null
  realized_pnl: number
  roe_pct: number
  outcome: 'RUNNING' | 'WIN' | 'LOSS' | 'BE'
  close_reason: string
}

export interface AutoBotJournalResponse {
  records: AutoBotJournalRecord[]
  kpi: {
    total_trades: number
    open_trades: number
    closed_trades: number
    wins: number
    losses: number
    win_rate_pct: number
    net_pnl: number
    profit_factor: number
  }
}

export async function fetchAutoBotJournal(): Promise<AutoBotJournalResponse> {
  const resp = await fetch(`${API_BASE}/bot/journal`)
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function clearAutoBotJournal(): Promise<{ success: boolean; message: string }> {
  const resp = await fetch(`${API_BASE}/bot/journal`, { method: 'DELETE' })
  return resp.json()
}

// ==========================================
// MULTI-BOT SCALPING ARENA API
// ==========================================

export interface ArenaBotConfig {
  enabled: boolean
  timeframe: '1m' | '3m' | '5m' | '15m' | '1h' | '4h'
  watchlist: string[]
  risk_per_trade_pct: number
  leverage: number
  max_concurrent_positions: number
  min_rr: number
  daily_loss_limit_pct: number
  cooldown_minutes: number
  order_type: 'MARKET' | 'LIMIT'
  auto_be_enabled: boolean
  auto_be_r_trigger: number
  partial_tp_enabled?: boolean
  partial_tp_r?: number
  multiplier: number
  max_steps: number
}

export interface ArenaPosition {
  id: string
  symbol: string
  side: 'LONG' | 'SHORT'
  timeframe: string
  order_type: string
  status: string
  entry_price: number
  mark_price: number
  stop_loss: number
  take_profit: number
  qty: number
  margin: number
  leverage: number
  risk_pct: number
  step_label: string
  be_moved: boolean
  partial_tp_done?: boolean
  partial_realized_pnl?: number
  trailing_enabled?: boolean
  trailing_active?: boolean
  reason: string
  unrealized_pnl: number
  roe_pct: number
  opened_at?: number
  opened_at_str: string
}

export interface ArenaJournalRecord {
  id: string
  symbol: string
  side: 'LONG' | 'SHORT'
  timeframe: string
  entry_price: number
  close_price: number
  stop_loss: number
  take_profit: number
  qty: number
  margin: number
  leverage: number
  gross_pnl: number
  fee: number
  realized_pnl: number
  roe_pct: number
  outcome: 'WIN' | 'LOSS' | 'BE'
  close_reason: string
  reason?: string
  be_moved: boolean
  step_label: string
  opened_at?: number
  closed_at?: number
  opened_at_str: string
  closed_at_str: string
}

export interface ArenaBotLog {
  id: string
  time: number
  time_str: string
  level: 'INFO' | 'SUCCESS' | 'WARN' | 'ERROR'
  symbol: string
  message: string
}

export interface ArenaBotKPI {
  total_trades: number
  open_trades: number
  wins: number
  losses: number
  win_rate_pct: number
  net_pnl: number
  roi_pct: number
  profit_factor: number
  avg_win: number
  avg_loss: number
  realized_rr: number
  total_fees: number
  max_drawdown_pct: number
}

export interface ArenaEquityPoint {
  idx: number
  time_str: string
  symbol: string
  side: string
  pnl: number
  equity: number
  drawdown_pct: number
}

export interface ArenaDirectionStat {
  trades: number
  wins: number
  losses: number
  win_rate_pct: number
  net_pnl: number
  avg_pnl: number
  fees: number
  profit_factor: number
}

export interface ArenaSymbolStat {
  symbol: string
  trades: number
  wins: number
  losses: number
  win_rate_pct: number
  net_pnl: number
  gross_pnl: number
  fees: number
  avg_roe_pct: number
  profit_factor: number
}

export interface ArenaExitReasonStat {
  reason: string
  count: number
  share_pct: number
  win_rate_pct: number
  net_pnl: number
}

export interface ArenaSessionStat {
  session: string
  utc_range: string
  trades: number
  wins: number
  win_rate_pct: number
  net_pnl: number
}

export interface ArenaDailyPnlStat {
  date: string
  trades: number
  wins: number
  win_rate_pct: number
  net_pnl: number
  fees: number
}

export interface ArenaTradeHighlight {
  symbol: string
  side: string
  pnl: number
  roe_pct: number
  closed_at_str: string
  close_reason: string
}

export interface ArenaBotAnalytics {
  health_score: number
  grade: string
  expectancy: number
  sharpe_ratio: number
  sortino_ratio: number
  calmar_ratio: number
  recovery_factor: number
  gross_profit: number
  gross_loss: number
  fee_impact_pct: number
  fee_to_capital_pct: number
  max_dd_usd: number
  max_win_streak: number
  max_loss_streak: number
  current_streak: number
  avg_hold_min: number
  avg_win_hold_min: number
  avg_loss_hold_min: number
  best_trade: ArenaTradeHighlight | null
  worst_trade: ArenaTradeHighlight | null
  equity_curve: ArenaEquityPoint[]
  direction_stats: {
    LONG: ArenaDirectionStat
    SHORT: ArenaDirectionStat
  }
  symbol_stats: ArenaSymbolStat[]
  exit_reason_stats: ArenaExitReasonStat[]
  session_stats: ArenaSessionStat[]
  daily_pnl: ArenaDailyPnlStat[]
  insights: string[]
}

export type ArenaAccent =
  | 'amber'
  | 'cyan'
  | 'rose'
  | 'emerald'
  | 'violet'
  | 'indigo'
  | 'teal'
  | 'sky'
  | 'orange'
  | 'lime'
  | 'fuchsia'
  | 'yellow'
  | 'purple'
  | 'blue'
  | 'pink'
  | 'sr_green'
  | 'sr_mint'
  | 'sr_gold'
  | 'rsi_blue'
  | 'rsi_violet'
  | 'rsi_cyan'
  | 'rsi_amber'
  | 'quantum_gold'
  | 'smc_emerald'
  | 'smc_violet'
  | 'smc_cyan'
  | 'meta_gold'
  | 'turtle_emerald'
  | 'neutral_slate'
  | 'vpvr_teal'
  | 'omega_neon'

export interface OmegaBrainAlpha {
  id: string
  label: string
  weight: number
  prior: number
  wins: number
  losses: number
  net_pnl: number
}

export interface OmegaBrainCoin {
  symbol: string
  trust_score: number
  wins: number
  losses: number
  net_pnl: number
  throttled: boolean
}

export interface OmegaBrainSnapshot {
  learning_updates: number
  kelly_risk_pct: number
  survival_mode: boolean
  portfolio_heat_pct: number
  max_heat_pct: number
  last_learn_note: string
  alphas: OmegaBrainAlpha[]
  coins: OmegaBrainCoin[]
  direction_stats: Record<string, { wins: number; losses: number; net_pnl: number }>
}

export interface ArenaBotDetail {
  id: string
  name: string
  badge: string
  accent: ArenaAccent
  description: string
  strategy_type: string
  config: ArenaBotConfig
  initial_balance: number
  wallet_usdt: number
  locked_margin: number
  unrealized_pnl: number
  equity: number
  daily_stats: {
    date: string
    start_equity: number
    realized_pnl: number
    trades_executed: number
    circuit_breaker_tripped: boolean
    circuit_breaker_reason: string
  }
  strategy_state: {
    current_step: number
    current_streak: number
    best_streak: number
    jackpots_hit: number
    hard_resets: number
  }
  effective_risk_pct: number
  step_label: string
  started_at?: number
  running_seconds?: number
  kpi: ArenaBotKPI
  analytics?: ArenaBotAnalytics
  omega_brain?: OmegaBrainSnapshot | null
  positions: ArenaPosition[]
  journal: ArenaJournalRecord[]
  logs: ArenaBotLog[]
}

export interface ArenaLeaderboardRow {
  rank: number
  id: string
  name: string
  badge: string
  accent: ArenaAccent
  is_main_bot: boolean
  enabled: boolean
  timeframe: string
  equity: number
  initial_balance: number
  roi_pct: number
  net_pnl: number
  win_rate_pct: number
  profit_factor: number
  total_trades: number
  open_trades: number
  max_drawdown_pct: number
  step_info: string
  expectancy?: number
  sharpe_ratio?: number
  health_score?: number
  grade?: string
  avg_hold_min?: number
  total_fees?: number
  started_at?: number
  running_seconds?: number
}

export interface ArenaOverviewResponse {
  is_worker_running: boolean
  leaderboard: ArenaLeaderboardRow[]
  bots: Record<string, ArenaBotDetail>
}

export async function fetchArenaOverview(): Promise<ArenaOverviewResponse> {
  const resp = await fetch(`${API_BASE}/arena/overview`)
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function updateArenaBotConfig(
  botId: string,
  updates: Partial<ArenaBotConfig>
): Promise<{ success: boolean; overview?: ArenaOverviewResponse; message?: string }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates)
  })
  return resp.json()
}

export async function scanArenaBotNow(
  botId: string
): Promise<{ success: boolean; signals_acted: number; overview?: ArenaOverviewResponse }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/scan`, { method: 'POST' })
  return resp.json()
}

export async function scanAllArenaBots(): Promise<{
  success: boolean
  signals_acted: Record<string, number>
  overview?: ArenaOverviewResponse
}> {
  const resp = await fetch(`${API_BASE}/arena/scan-all`, { method: 'POST' })
  return resp.json()
}

export async function resetArenaBot(
  botId: string,
  balanceUsdt: number
): Promise<{ success: boolean; message: string; overview?: ArenaOverviewResponse }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/reset`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ balance_usdt: balanceUsdt })
  })
  return resp.json()
}

export async function clearArenaBotJournal(
  botId: string
): Promise<{ success: boolean; message: string; overview?: ArenaOverviewResponse }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/journal`, { method: 'DELETE' })
  return resp.json()
}

export async function closeArenaPosition(
  botId: string,
  positionId: string
): Promise<{ success: boolean; message: string; overview?: ArenaOverviewResponse }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/close/${positionId}`, { method: 'POST' })
  return resp.json()
}

export async function closeAllArenaPositions(
  botId: string
): Promise<{ success: boolean; message: string; overview?: ArenaOverviewResponse }> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/close-all`, { method: 'POST' })
  return resp.json()
}

export interface ArenaBacktestTrade {
  id: string
  symbol: string
  side: 'LONG' | 'SHORT'
  timeframe: string
  entry_price: number
  exit_price: number
  stop_loss: number
  take_profit: number
  qty: number
  margin: number
  leverage: number
  realized_pnl: number
  gross_pnl: number
  fee: number
  roe_pct: number
  close_reason: string
  reason: string
  step_label?: string
  partial_tp_done?: boolean
  opened_at: number
  closed_at: number
  opened_at_str: string
  closed_at_str: string
}

export interface ArenaBacktestResponse {
  success: boolean
  message?: string
  bot_id?: string
  bot_name?: string
  timeframe?: string
  symbols_tested?: string[]
  requested_days?: number
  actual_days_tested?: number
  start_date?: string
  end_date?: string
  bars_evaluated?: number
  elapsed_sec?: number
  simulation_notes?: string[]
  summary?: {
    initial_balance: number
    final_equity: number
    roi_pct: number
    net_pnl: number
    total_trades: number
    wins: number
    losses: number
    win_rate_pct: number
    profit_factor: number
    avg_win: number
    avg_loss: number
    realized_rr: number
    expectancy: number
    max_drawdown_pct: number
    sharpe_ratio: number
    total_fees: number
    avg_hold_min: number
    max_win_streak: number
    max_loss_streak: number
  }
  direction_stats?: Record<
    string,
    { trades: number; wins: number; win_rate_pct: number; net_pnl: number; profit_factor: number }
  >
  monthly_breakdown?: Array<{ month: string; trades: number; win_rate_pct: number; net_pnl: number }>
  symbol_breakdown?: Array<{ symbol: string; trades: number; win_rate_pct: number; net_pnl: number }>
  exit_breakdown?: Array<{ reason: string; count: number; net_pnl: number }>
  equity_curve?: ArenaEquityPoint[]
  trades?: ArenaBacktestTrade[]
}

export async function runArenaBotBacktest(
  botId: string,
  days: number,
  initialBalance = 500,
  symbol = 'ALL'
): Promise<ArenaBacktestResponse> {
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/backtest`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ days, initial_balance: initialBalance, symbol })
  })
  const text = await resp.text()
  try {
    const parsed = JSON.parse(text)
    if (!resp.ok) {
      return { success: false, message: parsed?.detail || parsed?.message || `HTTP ${resp.status}` }
    }
    return parsed
  } catch {
    return {
      success: false,
      message:
        resp.status === 504
          ? 'Waktu komputasi backtest habis (504 Timeout). Coba pilih 1 koin atau periode lebih pendek.'
          : `Server mengembalikan respons non-JSON (HTTP ${resp.status}).`
    }
  }
}

export interface ArenaTradeCandle {
  time: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export async function fetchArenaBotTradeCandles(
  botId: string,
  symbol: string,
  timeframe: string,
  openedAt: number,
  closedAt?: number
): Promise<{ success: boolean; candles: ArenaTradeCandle[]; message?: string }> {
  const params = new URLSearchParams({
    symbol,
    timeframe,
    opened_at: String(openedAt)
  })
  if (closedAt && closedAt > 0) {
    params.set('closed_at', String(closedAt))
  }
  const resp = await fetch(`${API_BASE}/arena/bot/${botId}/trade-candles?${params.toString()}`)
  return resp.json()
}

export interface ArenaPortfolioSimResponse {
  success: boolean
  message?: string
  allocation_mode?: 'equal' | 'health_weighted'
  prevent_symbol_collision?: boolean
  skipped_collisions?: number
  summary?: {
    initial_capital: number
    final_equity: number
    combined_net_pnl: number
    combined_roi_pct: number
    combined_max_dd_pct: number
    avg_individual_dd_pct: number
    dd_reduction_pct: number
    combined_win_rate_pct: number
    combined_profit_factor: number
    combined_sharpe: number
    total_trades: number
    total_fees: number
    avg_correlation: number
  }
  allocations?: Array<{
    bot_id: string
    name: string
    badge: string
    allocated_usd: number
    weight_pct: number
    standalone_roi_pct: number
    standalone_dd_pct: number
    standalone_pf: number
    trades_used: number
    contribution_pnl: number
  }>
  overlap_warnings?: Array<{
    bot_a: string
    bot_a_name: string
    bot_b: string
    bot_b_name: string
    correlation: number
    overlap_pct: number
    message: string
  }>
  correlation_matrix?: Array<{
    bot_id: string
    name: string
    badge: string
    cells: Array<{ bot_id: string; correlation: number; overlap_pct: number }>
  }>
  equity_curve?: ArenaEquityPoint[]
}

export async function simulateArenaPortfolio(
  botIds: string[],
  totalCapital = 500,
  allocationMode: 'equal' | 'health_weighted' = 'equal',
  preventSymbolCollision = false
): Promise<ArenaPortfolioSimResponse> {
  const resp = await fetch(`${API_BASE}/arena/portfolio/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      bot_ids: botIds,
      total_capital: totalCapital,
      allocation_mode: allocationMode,
      prevent_symbol_collision: preventSymbolCollision
    })
  })
  return resp.json()
}

export async function fetchForecastBacktest1Y(
  symbol: string,
  timeframe: '15m' | '1h' | '4h' = '1h',
  horizon = 12,
  days = 365,
  market: 'spot' | 'futures' = 'futures'
): Promise<import('../types/analysis').ForecastBacktest1YResponse> {
  const params = new URLSearchParams({
    symbol: symbol.toUpperCase(),
    timeframe,
    horizon: String(horizon),
    days: String(days),
    market
  })
  const resp = await fetch(`${API_BASE}/forecast/backtest?${params.toString()}`)
  if (!resp.ok) {
    const errText = await resp.text()
    throw new Error(errText || `HTTP ${resp.status}`)
  }
  return resp.json()
}







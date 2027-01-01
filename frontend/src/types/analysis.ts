export interface Candle {
  time: number // Unix timestamp in seconds
  open: number
  high: number
  low: number
  close: number
  volume: number
  taker_buy_volume: number
  is_closed?: boolean
}

export interface SwingPoint {
  time: number
  price: number
  type: 'H' | 'L' | 'HH' | 'HL' | 'LH' | 'LL'
  index: number
}

export interface StructureEvent {
  id: string
  type: 'BOS' | 'CHoCH'
  direction: 'BULLISH' | 'BEARISH'
  break_time: number
  break_price: number
  level_price: number
  level_time: number
}

export interface OrderBlock {
  id: string
  direction: 'BULLISH' | 'BEARISH'
  start_time: number
  end_time?: number
  top: number
  bottom: number
  status?: 'ACTIVE' | 'MITIGATED' | 'INVALIDATED'
  mitigated: boolean
  mitigated_time?: number
  invalidation_time?: number
}

export interface FairValueGap {
  id: string
  direction: 'BULLISH' | 'BEARISH'
  time: number
  top: number
  bottom: number
  status?: 'UNFILLED' | 'PARTIALLY_FILLED' | 'FILLED' | 'INVALIDATED'
  fill_pct?: number
  mitigated: boolean
  mitigated_time?: number
}

export interface LiquidityPool {
  id: string
  type: 'EQH' | 'EQL'
  price: number
  times: number[]
  touches?: number
  swept?: boolean
  sweep_time?: number
}

export interface SmcAnalysisResult {
  swings: SwingPoint[]
  events: StructureEvent[]
  order_blocks: OrderBlock[]
  fvgs: FairValueGap[]
  liquidity_pools: LiquidityPool[]
  current_trend: string // 'BULLISH', 'BEARISH', 'RANGING'
}

export interface ChartPattern {
  id: string
  name: string
  type: 'BULLISH' | 'BEARISH' | 'NEUTRAL'
  status?: 'FORMING' | 'CONFIRMED' | 'INVALIDATED'
  start_time: number
  end_time: number
  key_points: { name: string; time: number; price: number }[]
  neckline?: number
  target_price?: number
  stop_loss?: number
  breakout_time?: number
  breakout_price?: number
}

export interface SupportResistance {
  price: number
  strength: number
  type: 'SUPPORT' | 'RESISTANCE'
}

export interface PatternAnalysisResult {
  patterns: ChartPattern[]
  support_resistance: SupportResistance[]
  trendlines: any[]
}

export interface MovementMetrics {
  volatility_atr: number
  volatility_atr_pct: number
  volatility_status: 'SQUEEZE' | 'EXPANDING' | 'NORMAL'
  trend_direction: string
  rsi: number
  rsi_condition: string
  volume_delta: number
  volume_delta_ratio: number
  confluence_score: number
  confluence_bias: string
  summary: string
}

export interface ForecastPoint {
  time: number
  expected_price: number
  upper_bound_50?: number | null
  lower_bound_50?: number | null
  upper_bound_80: number
  lower_bound_80: number
  upper_bound_95: number
  lower_bound_95: number
  event_expanded?: boolean
}

export interface ForecastScenario {
  id?: string
  name: string
  direction?: 'LONG' | 'SHORT'
  entry_price?: number
  entry_time?: number
  entry_zone_high?: number
  entry_zone_low?: number
  is_valid?: boolean
  status?: string
  confluence_weight: number
  probability?: number | null
  target_price: number
  invalidation_price: number
  risk_reward_ratio: number
  path: { time: number; price: number }[]
}

export interface UpcomingMacroEvent {
  timestamp: number
  title: string
  short_label: string
  country: string
  impact: string
  category?: string
  forecast?: string
  previous?: string
  hours_away?: number
  in_horizon?: boolean
  source?: string
}

export interface ForecastNewsImpact {
  bias: 'BULLISH' | 'BEARISH' | 'NEUTRAL'
  score: number
  live_prob_tilt: number
  recent_articles_6h: number
  high_impact_6h: number
  top_headline?: string | null
  fear_greed_value?: number
  fear_greed_label?: string
}

export interface ForecastQuantDiagnostics {
  btc_4h_regime: string
  btc_4h_adx: number
  coin_4h_bias: string
  coin_1h_bias: string
  orderflow_ema12_pct: number
  ewma_sigma_1bar_pct: number
  ewma_sigma_horizon_pct: number
  q80_mult: number
  q95_mult: number
  event_variance_expanded: boolean
  pre_event_haircut_active: boolean
  event_warning?: string | null
}

export interface ForecastResult {
  horizon_candles: number
  predicted_trend: string
  confluence_score: number
  confluence_bias?: string
  confidence_pct?: number
  forecast_probability?: number | null
  historical_win_rate?: number | null
  conviction_tier?: 'HIGH' | 'MODERATE' | 'NEUTRAL' | string | null
  p_up_pct?: number | null
  p_down_pct?: number | null
  target_reach_prob_pct?: number | null
  target_price_zone?: number | null
  invalidation_price_zone?: number | null
  model_calibration_status?: string
  model_assumptions?: string
  cone_points: ForecastPoint[]
  scenarios: ForecastScenario[]
  structural_target?: number
  upcoming_events?: UpcomingMacroEvent[]
  news_impact?: ForecastNewsImpact | null
  quant_diagnostics?: ForecastQuantDiagnostics | null
}

export interface ForecastBacktestMarker {
  time: number
  time_str: string
  price: number
  direction: 'BULLISH' | 'BEARISH'
  tier: 'HIGH' | 'MODERATE'
  probability_pct: number
  target_price: number
  invalidation_price: number
  actual_end_price: number
  outcome: 'RIGHT' | 'WRONG'
  target_zone_hit: boolean
  in_cone_80: boolean
  macro_event?: string | null
}

export interface ForecastBacktest1YResponse {
  success: boolean
  message?: string
  symbol: string
  timeframe: string
  market: string
  horizon_candles: number
  horizon_hours: number
  days_requested: number
  actual_days: number
  elapsed_sec: number
  model_name: string
  zero_lookahead_verified: boolean
  summary: {
    total_windows: number
    directional_calls: number
    neutral_skipped: number
    sym_right: number
    sym_wrong: number
    sym_unresolved: number
    sym_accuracy_pct: number
    target_right: number
    target_wrong: number
    target_unresolved: number
    target_accuracy_pct: number
    cone80_coverage_pct: number
    cone95_coverage_pct: number
    brier_score: number
    brier_skill_pct: number
  }
  tier_stats: Record<string, { calls: number; sym_right: number; sym_wrong: number; sym_accuracy_pct: number; tgt_right: number; tgt_wrong: number; tgt_accuracy_pct: number }>
  direction_stats: Record<string, { calls: number; sym_right: number; sym_wrong: number; sym_accuracy_pct: number; tgt_right: number; tgt_wrong: number; tgt_accuracy_pct: number }>
  event_comparison: Record<string, { windows: number; cone80_hit: number; cone80_pct: number; sym_right: number; sym_wrong: number; sym_accuracy_pct: number }>
  monthly_stats: Array<{ month: string; windows: number; cone80_hit: number; cone80_pct: number; sym_right: number; sym_wrong: number; sym_accuracy_pct: number; tgt_right: number; tgt_wrong: number; tgt_accuracy_pct: number }>
  recent_markers: ForecastBacktestMarker[]
}

export interface AnalysisMetadata {
  symbol: string
  market_type: string
  interval: string
  source: string
  server_time?: number
  received_at: number
  total_candles: number
  is_stale?: boolean
}

export interface OpenInterestPoint {
  timestamp: number
  open_interest: number
  open_interest_value: number
}

export interface OpenInterestData {
  symbol: string
  open_interest: number
  open_interest_value: number
  change_pct_1h: number
  change_pct_24h: number
  timestamp: number
  history?: OpenInterestPoint[]
}

export interface FundingRatePoint {
  timestamp: number
  funding_rate: number
  funding_rate_pct: number
  mark_price?: number
}

export interface FundingRateData {
  symbol: string
  current_rate: number
  current_rate_pct: number
  next_funding_time: number
  annualized_rate_pct: number
  timestamp: number
  history?: FundingRatePoint[]
}

export type SetupMode = 'standard' | 'smart_risk' | 'pro_shield' | 'craig_10x' | 'apex_quant'

export interface MtfTrendItem {
  timeframe: string
  direction: 'BULLISH' | 'BEARISH' | 'NEUTRAL'
  adx: number
  is_aligned: boolean
}

export interface RibbonLinePoint {
  time: number
  ema8: number
  ema21: number
  ema55: number
  ema200?: number | null
}

export interface TrendStrengthMetrics {
  score: number
  direction: 'BULLISH' | 'BEARISH' | 'NEUTRAL'
  status: 'CHOPPY_RANGING' | 'DEVELOPING_TREND' | 'STRONG_TREND' | 'EXHAUSTION_OVEREXTENDED'
  label: string
  action_advice: string
  adx: number
  plus_di: number
  minus_di: number
  adx_trend_power: 'WEAK_OR_NO_TREND' | 'EMERGING_TREND' | 'STRONG_TREND' | 'VERY_STRONG_PARABOLIC'
  ribbon_alignment: string
  ribbon_dispersion_pct: number
  dispersion_status: 'EXPANDING' | 'STABLE' | 'CONTRACTING'
  ema_slope_deg: number
  ema_slope_status: 'ACCELERATING_UP' | 'STEADY_UP' | 'FLAT' | 'STEADY_DOWN' | 'ACCELERATING_DOWN'
  rvol: number
  rvol_status: 'HIGH_INSTITUTIONAL_VOLUME' | 'NORMAL_VOLUME' | 'LOW_VOLUME_CHOP'
  taker_pressure: 'STRONG_BUY_PRESSURE' | 'BALANCED_PRESSURE' | 'STRONG_SELL_PRESSURE'
  buy_ratio_pct: number
  mtf_consensus: string
  mtf_alignment_score: number
  mtf_details: MtfTrendItem[]
  current_ribbon?: {
    ema8?: number
    ema21?: number
    ema55?: number
    ema200?: number | null
  }
  ribbon_series?: RibbonLinePoint[]
}

export interface FullAnalysisResponse {
  symbol: string
  market: string
  timeframe: string
  candles: Candle[]
  smc: SmcAnalysisResult
  patterns: PatternAnalysisResult
  movement: MovementMetrics
  forecast: ForecastResult
  htf_overlay?: any
  metadata?: AnalysisMetadata
  open_interest?: OpenInterestData
  funding_rate?: FundingRateData
  setup_mode?: SetupMode
  trend_strength?: TrendStrengthMetrics
  smart_risk?: any
}

export interface LayerVisibility {
  smcSwings: boolean
  smcEvents: boolean
  orderBlocks: boolean
  fvgs: boolean
  patterns: boolean
  srLevels: boolean
  marketSessions: boolean
  forecastCone: boolean
  forecastScenarios: boolean
  entryBoxes: boolean
  htfOverlay: boolean
  volume: boolean
  openInterest: boolean
  fundingRate: boolean
  fibonacci?: boolean
  volumeProfile?: boolean
  liquidationHeatmap?: boolean
  cvdOrderflow?: boolean
  trendRibbon?: boolean
  trendStrengthMeter?: boolean
  anchoredVwap?: boolean
  deltaAbsorption?: boolean
  judasSwing?: boolean
  marketXray?: boolean
  smartDivergence?: boolean
  sniperEntry?: boolean
  whaleSentimentMatrix?: boolean
  countdownBar?: boolean
  candleDeltaStrip?: boolean
}

export * from './fibonacci'
export * from './volumeProfile'
export * from './orderflow'
export * from './marketSessions'
export * from './institutional'
export * from './marketXray'
export * from './divergence'
export * from './sniper'


export type DrawingToolType = 
  | 'cursor' 
  // Lines
  | 'trendline' 
  | 'ray'
  | 'info_line'
  | 'extended_line'
  | 'trend_angle'
  | 'horizontal_line' 
  | 'horizontal_ray'
  | 'vertical_line'
  | 'crossline'
  // Channels
  | 'parallel_channel'
  | 'regression_trend'
  | 'flat_top_bottom'
  | 'disjoint_channel'
  // Pitchforks
  | 'pitchfork'
  | 'schiff_pitchfork'
  | 'modified_schiff'
  | 'inside_pitchfork'
  // Shapes & Tools
  | 'rectangle' 
  | 'fibonacci' 
  | 'measure' 
  | 'eraser'

export interface DrawingItem {
  id: string
  type: DrawingToolType
  points: { time: number; price: number }[]
  color?: string
  text?: string
  lineWidth?: number
  lineStyle?: 'solid' | 'dashed' | 'dotted'
}

export interface AppSettings {
  swingLength: number
  fvgMinPct: number
  forecastHorizon: number
  htf: string
  setupMode?: SetupMode
}

export interface ValidSetupItem {
  symbol: string
  baseAsset: string
  market: 'spot' | 'futures'
  timeframe: string
  direction: 'LONG' | 'SHORT'
  name: string
  entry_price: number
  entry_time: number
  entry_zone_high: number
  entry_zone_low: number
  invalidation_price: number
  target_price: number
  risk_reward_ratio: number
  confluence_weight: number
  confluence_score: number
  current_price: number
  price_change_pct: number
  quote_volume: number
  setup_mode?: SetupMode
}

export interface ValidSetupsResponse {
  market: 'spot' | 'futures'
  timeframe: string
  scanned_count: number
  valid_count: number
  updated_at: number
  setups: ValidSetupItem[]
  setup_mode?: SetupMode
}

export type TradeAccountMode = 'demo' | 'live'

export interface TradeCredentials {
  demoApiKey: string
  demoApiSecret: string
  liveApiKey: string
  liveApiSecret: string
  useSimulatedDemo: boolean
}

export interface TradeBalanceResponse {
  success: boolean
  mode: TradeAccountMode
  market: 'spot' | 'futures'
  is_simulated?: boolean
  asset: string
  availableBalance: number
  walletBalance: number
  unrealizedPnl?: number
  message?: string
}

export interface TradeOrderRequest {
  symbol: string
  market: 'spot' | 'futures'
  mode: TradeAccountMode
  api_key?: string
  api_secret?: string
  side: 'BUY' | 'SELL'
  order_type: 'MARKET' | 'LIMIT'
  quantity: number
  price?: number
  leverage: number
  stop_loss?: number
  take_profit?: number
  reduce_only?: boolean
}

export interface TradeOrderResponse {
  success: boolean
  mode?: TradeAccountMode
  market?: 'spot' | 'futures'
  is_simulated?: boolean
  order_id?: number | string
  symbol?: string
  side?: 'BUY' | 'SELL'
  type?: 'MARKET' | 'LIMIT'
  executed_qty?: number
  avg_price?: number
  status?: string
  leverage?: number
  stop_loss?: number
  take_profit?: number
  bracket_orders?: any
  code?: number
  message: string
}

export interface TradePositionItem {
  id?: string
  symbol: string
  side: 'LONG' | 'SHORT'
  positionAmt: number
  entryPrice: number
  markPrice: number
  unrealizedProfit: number
  roePct: number
  liquidationPrice?: number
  leverage: number
  margin: number
  notional?: number
  stopLoss?: number
  takeProfit?: number
  time?: number
  is_simulated?: boolean
}

export interface TradeOrderItem {
  orderId: number | string
  symbol: string
  status: string
  clientOrderId?: string
  type: string
  side: 'BUY' | 'SELL'
  price: number
  stopPrice?: number
  origQty: number
  executedQty?: number
  time: number
  is_simulated?: boolean
}

export interface LockedTradeSetup {
  symbol: string
  market: 'spot' | 'futures'
  mode?: TradeAccountMode
  direction: 'LONG' | 'SHORT'
  name: string
  entry_price: number
  invalidation_price: number
  target_price: number
  risk_reward_ratio: number
  confluence_score?: number
  order_id?: number | string
  leverage?: number
  entry_time: number
  status: 'ACTIVE' | 'PENDING_LIMIT'
  created_at: number
}




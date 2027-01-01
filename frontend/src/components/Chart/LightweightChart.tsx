import React, { useEffect, useRef, useState, useCallback, useMemo } from 'react'
import {
  createChart,
  IChartApi,
  ISeriesApi,
  Time,
  SeriesMarker,
  ColorType,
  MouseEventParams,
  CrosshairMode
} from 'lightweight-charts'
import {
  Candle,
  SmcAnalysisResult,
  PatternAnalysisResult,
  ForecastResult,
  ForecastBacktestMarker,
  LayerVisibility,
  DrawingToolType,
  DrawingItem,
  OpenInterestData,
  FundingRateData,
  TrendStrengthMetrics,
  TradePositionItem
} from '../../types/analysis'
import { AutoFibSettings, DEFAULT_AUTO_FIB_SETTINGS } from '../../types/fibonacci'
import { VolumeProfileSettings, DEFAULT_VOLUME_PROFILE_SETTINGS } from '../../types/volumeProfile'
import { OrderflowSettings, DEFAULT_ORDERFLOW_SETTINGS } from '../../types/orderflow'
import { formatPrice, getPricePrecision, formatOpenInterestValue, formatOpenInterest, calculateBarCountdown, formatCompactDeltaUsd } from '../../utils/formatters'
import { Crosshair, Clock, Trash2, Move, RotateCcw, Palette, Check, X, Sliders, Gauge, ChevronDown, Radar, Activity, Shield } from 'lucide-react'
import { fetchMarketXray } from '../../services/api'
import { MarketXrayData } from '../../types/marketXray'
import { OpenInterestPane } from './OpenInterestPane'
import { FundingRatePane } from './FundingRatePane'
import {
  extractSessionLines,
  extractSessionZones,
  getCurrentActiveSessions,
  hexToRgba,
  MarketSessionSettings,
  DEFAULT_MARKET_SESSION_SETTINGS,
  ActiveSessionResult,
  SessionZoneBlock
} from '../../utils/marketSessions'
import {
  calculateAnchoredVwap,
  calculateDeltaAbsorption,
  calculateJudasSwing
} from '../../utils/institutionalIndicators'
import { detectSmartDivergences } from '../../utils/divergenceEngine'
import { calculateSniperEntryTargets } from '../../utils/sniperEngine'

interface LightweightChartProps {
  symbol: string
  timeframe: string
  chartId?: string
  syncCrosshair?: boolean
  candles: Candle[]
  smc?: SmcAnalysisResult
  patterns?: PatternAnalysisResult
  forecast?: ForecastResult
  forecastMarkers?: ForecastBacktestMarker[]
  htfOverlay?: any
  visibility: LayerVisibility
  autoFibSettings?: AutoFibSettings
  vpvrSettings?: VolumeProfileSettings
  orderflowSettings?: OrderflowSettings
  marketSessionSettings?: MarketSessionSettings
  onOpenMarketSessionSettings?: () => void
  trendStrength?: TrendStrengthMetrics
  activeTool: DrawingToolType
  onSelectTool?: (tool: DrawingToolType) => void
  drawings: DrawingItem[]
  onAddDrawing: (item: DrawingItem) => void
  onUpdateDrawing?: (item: DrawingItem) => void
  onUndoDrawing?: () => void
  onRemoveDrawing: (id: string) => void
  openInterest?: OpenInterestData | null
  fundingRate?: FundingRateData | null
  market?: 'spot' | 'futures'
  onToggleLayer?: (key: keyof LayerVisibility) => void
  onOpenLiquidityMatrix?: () => void
  activePosition?: (TradePositionItem & { accountMode?: 'demo' | 'live' }) | null
}

export const LightweightChart: React.FC<LightweightChartProps> = ({
  symbol,
  timeframe,
  chartId = 'chart-main',
  syncCrosshair = true,
  candles,
  smc,
  patterns,
  forecast,
  forecastMarkers,
  htfOverlay,
  visibility,
  autoFibSettings,
  vpvrSettings,
  orderflowSettings,
  marketSessionSettings,
  onOpenMarketSessionSettings,
  onOpenLiquidityMatrix,
  trendStrength,
  activeTool,
  onSelectTool,
  drawings,
  onAddDrawing,
  onUpdateDrawing,
  onUndoDrawing,
  onRemoveDrawing,
  openInterest,
  fundingRate,
  market = 'futures',
  onToggleLayer,
  activePosition = null
}) => {
  const containerRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const prevVolumeVisibleRef = useRef<boolean>(Boolean(visibility.volume))
  const candlesRef = useRef<Candle[]>(candles)

  useEffect(() => {
    candlesRef.current = candles
  }, [candles])

  const syncCrosshairRef = useRef<boolean>(Boolean(syncCrosshair))
  const isExternalCrosshairRef = useRef<boolean>(false)
  const chartIdRef = useRef<string>(chartId)

  useEffect(() => {
    chartIdRef.current = chartId
  }, [chartId])

  useEffect(() => {
    syncCrosshairRef.current = Boolean(syncCrosshair)
    if (!syncCrosshair && chartRef.current) {
      try {
        chartRef.current.clearCrosshairPosition()
      } catch {}
    }
  }, [syncCrosshair])

  // Ref to always hold the latest redrawCanvas function (avoids stale closures during pan/scroll)
  const redrawCanvasRef = useRef<() => void>(() => {})
  const lastViewKeyRef = useRef<string>('')

  // Snap directly to the front with balanced TradingView zoom (~140-160 candles on desktop, not overly zoomed)
  const focusRecentBars = useCallback((totalCandles: number) => {
    if (!chartRef.current || totalCandles <= 0) return
    const containerWidth = containerRef.current?.clientWidth || 1200
    // Balanced ~8px per bar (standard TradingView default density, avoiding overly zoomed fat bars)
    const targetBars = Math.max(100, Math.min(200, Math.round(containerWidth / 8)))
    const barsToShow = Math.min(totalCandles, targetBars)
    const rightMarginBars = 16

    chartRef.current.timeScale().applyOptions({
      rightOffset: rightMarginBars
    })
    chartRef.current.timeScale().setVisibleLogicalRange({
      from: Math.max(0, totalCandles - barsToShow),
      to: totalCandles + rightMarginBars - 1
    })
    chartRef.current.priceScale('right').applyOptions({ autoScale: true })
  }, [])

  // Drawing & Selection state
  const [isDrawing, setIsDrawing] = useState(false)
  const [drawingStart, setDrawingStart] = useState<{ time: number; price: number; x: number; y: number } | null>(null)
  const [pendingPoints, setPendingPoints] = useState<{ time: number; price: number; x: number; y: number }[]>([])
  const [currentMouse, setCurrentMouse] = useState<{ x: number; y: number; time: number; price: number } | null>(null)

  // Interactive Selection, Editing & Dragging
  const [selectedDrawingId, setSelectedDrawingId] = useState<string | null>(null)
  const [hoveredDrawingId, setHoveredDrawingId] = useState<string | null>(null)
  const [hoveredHandleIndex, setHoveredHandleIndex] = useState<number | null>(null)
  const [isHoveringDrawing, setIsHoveringDrawing] = useState(false)
  const [dragMode, setDragMode] = useState<'handle' | 'move' | null>(null)
  const dragStartRef = useRef<{
    x: number
    y: number
    time: number
    price: number
    points: { time: number; price: number }[]
  } | null>(null)

  useEffect(() => {
    setIsDrawing(false)
    setDrawingStart(null)
    setPendingPoints([])
  }, [activeTool])

  // Market Sessions extraction & live UTC status
  const sessionSettings = useMemo(() => {
    const base = marketSessionSettings || DEFAULT_MARKET_SESSION_SETTINGS
    return {
      ...DEFAULT_MARKET_SESSION_SETTINGS,
      ...base,
      sessions: Array.isArray(base?.sessions) && base.sessions.length > 0
        ? base.sessions
        : DEFAULT_MARKET_SESSION_SETTINGS.sessions
    }
  }, [marketSessionSettings])
  const sessionLines = useMemo(() => extractSessionLines(candles, sessionSettings), [candles, sessionSettings])
  const sessionZones = useMemo(() => extractSessionZones(candles, sessionSettings), [candles, sessionSettings])

  // Institutional Indicators: Anchored VWAP, Delta Absorption, ICT Judas Swing
  const avwapResult = useMemo(() => {
    if (!visibility.anchoredVwap || !candles || candles.length < 10) return null
    return calculateAnchoredVwap(candles)
  }, [visibility.anchoredVwap, candles])

  const deltaAbsorptionMarkers = useMemo(() => {
    if (!visibility.deltaAbsorption || !candles || candles.length < 15) return []
    return calculateDeltaAbsorption(candles)
  }, [visibility.deltaAbsorption, candles])

  const judasSwingEvents = useMemo(() => {
    if (!visibility.judasSwing || !candles || candles.length < 24) return []
    return calculateJudasSwing(candles, timeframe)
  }, [visibility.judasSwing, candles, timeframe])

  const smartDivergenceSignals = useMemo(() => {
    if (!visibility.smartDivergence || !candles || candles.length < 40) return []
    return detectSmartDivergences(candles, smc)
  }, [visibility.smartDivergence, candles, smc])

  const [activeSessionInfo, setActiveSessionInfo] = useState<ActiveSessionResult>(() => getCurrentActiveSessions(sessionSettings))

  useEffect(() => {
    setActiveSessionInfo(getCurrentActiveSessions(sessionSettings))
    const timer = setInterval(() => {
      setActiveSessionInfo(getCurrentActiveSessions(sessionSettings))
    }, 15000)
    return () => clearInterval(timer)
  }, [sessionSettings])

  // Mini Table Trend Strength Index (TSI) collapsed state
  const [isTsiTableCollapsed, setIsTsiTableCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem('cp_tsi_table_collapsed') === 'true'
    } catch {
      return false
    }
  })

  const toggleTsiTable = useCallback(() => {
    setIsTsiTableCollapsed((prev) => {
      const next = !prev
      try {
        localStorage.setItem('cp_tsi_table_collapsed', String(next))
      } catch {}
      return next
    })
  }, [])

  // Market X-Ray Big Data State & Auto-Poll
  const [xrayData, setXrayData] = useState<MarketXrayData | null>(null)
  const [isXrayCardCollapsed, setIsXrayCardCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem('cp_xray_collapsed') === 'true'
    } catch {
      return false
    }
  })

  // Draggable Market X-Ray Radar Card
  const [xrayCardPos, setXrayCardPos] = useState<{ x: number; y: number } | null>(() => {
    try {
      const saved = localStorage.getItem('cp_xray_card_pos')
      return saved ? JSON.parse(saved) : null
    } catch {
      return null
    }
  })

  const isDraggingXrayCardRef = useRef<{ startX: number; startY: number; initLeft: number; initTop: number } | null>(null)

  const handleXrayCardDragStart = useCallback((e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest('button') || (e.target as HTMLElement).closest('.no-drag')) return
    e.preventDefault()
    e.stopPropagation()

    const cardEl = (e.currentTarget as HTMLElement).closest('.xray-radar-card') as HTMLElement
    if (!cardEl) return
    const rect = cardEl.getBoundingClientRect()
    const container = cardEl.parentElement?.getBoundingClientRect()
    if (!container) return

    const currentLeft = rect.left - container.left
    const currentTop = rect.top - container.top

    isDraggingXrayCardRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      initLeft: currentLeft,
      initTop: currentTop
    }

    const onMouseMove = (moveEv: MouseEvent) => {
      if (!isDraggingXrayCardRef.current) return
      const dx = moveEv.clientX - isDraggingXrayCardRef.current.startX
      const dy = moveEv.clientY - isDraggingXrayCardRef.current.startY
      const newX = Math.max(8, Math.min((container.width || 800) - rect.width - 8, isDraggingXrayCardRef.current.initLeft + dx))
      const newY = Math.max(8, Math.min((container.height || 600) - rect.height - 8, isDraggingXrayCardRef.current.initTop + dy))
      setXrayCardPos({ x: newX, y: newY })
    }

    const onMouseUp = () => {
      isDraggingXrayCardRef.current = null
      window.removeEventListener('mousemove', onMouseMove)
      window.removeEventListener('mouseup', onMouseUp)
      setXrayCardPos((current) => {
        if (current) {
          try {
            localStorage.setItem('cp_xray_card_pos', JSON.stringify(current))
          } catch {}
        }
        return current
      })
    }

    window.addEventListener('mousemove', onMouseMove)
    window.addEventListener('mouseup', onMouseUp)
  }, [])

  const resetXrayCardPos = useCallback((e: React.MouseEvent) => {
    e.stopPropagation()
    setXrayCardPos(null)
    try {
      localStorage.removeItem('cp_xray_card_pos')
    } catch {}
  }, [])

  const toggleXrayCard = useCallback(() => {
    setIsXrayCardCollapsed((prev) => {
      const next = !prev
      try {
        localStorage.setItem('cp_xray_collapsed', String(next))
      } catch {}
      return next
    })
  }, [])

  useEffect(() => {
    if (!visibility.marketXray && !visibility.sniperEntry) {
      setXrayData(null)
      return
    }
    let isMounted = true

    const loadXray = async () => {
      try {
        const data = await fetchMarketXray(symbol, market || 'futures')
        if (isMounted) {
          setXrayData(data)
        }
      } catch (err) {
        console.warn('Market X-Ray fetch failed:', err)
      }
    }

    loadXray()
    const timer = setInterval(loadXray, 6000)
    return () => {
      isMounted = false
      clearInterval(timer)
    }
  }, [visibility.marketXray, visibility.sniperEntry, symbol, market])

  // Sniper Entry Crosshair Targets (3-in-1 Confluence + Spot/Futures CVD + OI Flush)
  const sniperTargets = useMemo(() => {
    if (!visibility.sniperEntry || !candles || candles.length < 20) return []
    return calculateSniperEntryTargets(candles, smc, xrayData)
  }, [visibility.sniperEntry, candles, smc, xrayData])


  // 1. Initialize Chart
  useEffect(() => {
    if (!containerRef.current) return

    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: '#0b0e14' },
        textColor: '#8b949e',
        fontSize: 11,
        fontFamily: 'Inter, system-ui, sans-serif'
      },
      grid: {
        vertLines: { color: '#161b22', style: 1 },
        horzLines: { color: '#161b22', style: 1 }
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: '#444d56', width: 1, style: 3, labelBackgroundColor: '#1f242c' },
        horzLine: { color: '#444d56', width: 1, style: 3, labelBackgroundColor: '#1f242c' }
      },
      rightPriceScale: {
        borderColor: '#21262d',
        autoScale: true,
        scaleMargins: { top: 0.1, bottom: 0.2 }
      },
      timeScale: {
        borderColor: '#21262d',
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 12
      }
    })

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#00c087',
      downColor: '#f6465d',
      borderVisible: false,
      wickUpColor: '#00c087',
      wickDownColor: '#f6465d'
    })

    const volumeSeries = chart.addHistogramSeries({
      color: '#26a69a',
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
      visible: Boolean(visibility.volume)
    })

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 }
    })

    chartRef.current = chart
    candleSeriesRef.current = candleSeries
    volumeSeriesRef.current = volumeSeries

    const handleResize = () => {
      if (containerRef.current && chartRef.current && canvasRef.current) {
        const w = containerRef.current.clientWidth
        const h = containerRef.current.clientHeight
        chartRef.current.applyOptions({ width: w, height: h })
        canvasRef.current.width = w
        canvasRef.current.height = h
        redrawCanvasRef.current()
      }
    }

    window.addEventListener('resize', handleResize)
    const resizeObserver = typeof ResizeObserver !== 'undefined' && containerRef.current
      ? new ResizeObserver(() => handleResize())
      : null
    if (resizeObserver && containerRef.current) {
      resizeObserver.observe(containerRef.current)
    }

    // Trigger canvas redraw on pan, zoom, scroll
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
      requestAnimationFrame(() => redrawCanvasRef.current())
    })
    chart.timeScale().subscribeVisibleTimeRangeChange(() => {
      requestAnimationFrame(() => redrawCanvasRef.current())
    })

    // Crosshair Sync Subscriptions (Bidirectional sync across split charts)
    const handleLocalCrosshairMove = (param: MouseEventParams) => {
      if (!syncCrosshairRef.current || isExternalCrosshairRef.current) return

      if (
        !param.point ||
        param.point.x < 0 ||
        param.point.y < 0
      ) {
        window.dispatchEvent(
          new CustomEvent('cp_sync_crosshair_clear', {
            detail: { sourceId: chartIdRef.current }
          })
        )
        return
      }

      const price = candleSeries.coordinateToPrice(param.point.y)
      let time = param.time
      if (time === undefined && chart.timeScale()) {
        const direct = chart.timeScale().coordinateToTime(param.point.x)
        if (direct !== null && direct !== undefined) {
          time = direct as Time
        } else {
          const logical = chart.timeScale().coordinateToLogical(param.point.x)
          if (logical !== null && candlesRef.current && candlesRef.current.length > 0) {
            const lastCandle = candlesRef.current[candlesRef.current.length - 1]
            const timeStep = candlesRef.current.length > 1 ? (candlesRef.current[1].time - candlesRef.current[0].time) : 900
            const futureBars = logical - (candlesRef.current.length - 1)
            time = Math.round(lastCandle.time + futureBars * timeStep) as any as Time
          }
        }
      }

      if (price !== null && price !== undefined && time !== undefined) {
        window.dispatchEvent(
          new CustomEvent('cp_sync_crosshair_move', {
            detail: {
              sourceId: chartIdRef.current,
              time: time,
              price: price
            }
          })
        )
      }
    }

    chart.subscribeCrosshairMove(handleLocalCrosshairMove)

    const handleRemoteCrosshairMove = (e: Event) => {
      const customEvent = e as CustomEvent<{ sourceId: string; time: Time; price: number }>
      if (!syncCrosshairRef.current || !chartRef.current || !candleSeriesRef.current) return
      if (customEvent.detail.sourceId === chartIdRef.current) return

      const { time, price } = customEvent.detail
      if (time === undefined || price === undefined) return

      try {
        isExternalCrosshairRef.current = true
        chartRef.current.setCrosshairPosition(price, time, candleSeriesRef.current)
      } catch {
        // Gracefully ignore if the timestamp is out of range for this chart
      } finally {
        queueMicrotask(() => {
          isExternalCrosshairRef.current = false
        })
      }
    }

    const handleRemoteCrosshairClear = (e: Event) => {
      const customEvent = e as CustomEvent<{ sourceId: string }>
      if (!chartRef.current) return
      if (customEvent.detail.sourceId === chartIdRef.current) return

      try {
        chartRef.current.clearCrosshairPosition()
      } catch {}
    }

    window.addEventListener('cp_sync_crosshair_move', handleRemoteCrosshairMove)
    window.addEventListener('cp_sync_crosshair_clear', handleRemoteCrosshairClear)

    handleResize()

    return () => {
      window.removeEventListener('resize', handleResize)
      window.removeEventListener('cp_sync_crosshair_move', handleRemoteCrosshairMove)
      window.removeEventListener('cp_sync_crosshair_clear', handleRemoteCrosshairClear)
      chart.unsubscribeCrosshairMove(handleLocalCrosshairMove)
      resizeObserver?.disconnect()
      chart.remove()
      chartRef.current = null
    }
  }, [])

  // 2. On Symbol / Timeframe change or initial load: auto-focus on point to latest price
  useEffect(() => {
    if (candles.length > 0 && chartRef.current) {
      const currentKey = `${symbol}_${timeframe}`
      if (lastViewKeyRef.current !== currentKey) {
        lastViewKeyRef.current = currentKey
        requestAnimationFrame(() => {
          focusRecentBars(candles.length)
        })
      }
    }
  }, [symbol, timeframe, candles, focusRecentBars])

  // 3. Dedicated sync for Volume Layer Visibility
  useEffect(() => {
    if (!volumeSeriesRef.current) return
    const isVisible = Boolean(visibility.volume)
    volumeSeriesRef.current.applyOptions({ visible: isVisible })
    if (!isVisible) {
      volumeSeriesRef.current.setData([])
    } else if (candles.length > 0) {
      const formattedVolumes = candles.map((c) => ({
        time: c.time as Time,
        value: c.volume,
        color: c.close >= c.open ? 'rgba(0, 192, 135, 0.25)' : 'rgba(246, 70, 93, 0.25)'
      }))
      volumeSeriesRef.current.setData(formattedVolumes)
    }
    prevVolumeVisibleRef.current = isVisible
  }, [visibility.volume, candles])

  // 4. Update Candle & Volume Data with Dynamic Price Precision & Smooth Live Ticks
  const prevCandlesCountRef = useRef<number>(0)
  const prevLastTimeRef = useRef<number>(0)
  const loadedSymbolRef = useRef<string>(symbol)
  const loadedTimeframeRef = useRef<string>(timeframe)

  useEffect(() => {
    if (!candleSeriesRef.current || !volumeSeriesRef.current) return

    // If candles are reset to empty (switching coins), immediately wipe old series & canvas
    if (candles.length === 0) {
      candleSeriesRef.current.setData([])
      volumeSeriesRef.current.setData([])
      candleSeriesRef.current.setMarkers([])
      prevCandlesCountRef.current = 0
      prevLastTimeRef.current = 0
      if (canvasRef.current) {
        const ctx = canvasRef.current.getContext('2d')
        if (ctx) {
          ctx.clearRect(0, 0, canvasRef.current.width, canvasRef.current.height)
        }
      }
      return
    }

    const isNewSeries =
      symbol !== loadedSymbolRef.current ||
      timeframe !== loadedTimeframeRef.current ||
      prevCandlesCountRef.current === 0

    if (isNewSeries) {
      loadedSymbolRef.current = symbol
      loadedTimeframeRef.current = timeframe
    }

    // Dynamically adjust price precision for micro-coins (PEPE, SHIB, DOGE) vs macro-coins (BTC, ETH)
    const precisionOpts = getPricePrecision(candles)
    candleSeriesRef.current.applyOptions({
      priceFormat: {
        type: 'price',
        precision: precisionOpts.precision,
        minMove: precisionOpts.minMove
      }
    })

    const formattedCandles = candles.map((c) => ({
      time: c.time as Time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close
    }))

    const formattedVolumes = candles.map((c) => ({
      time: c.time as Time,
      value: c.volume,
      color: c.close >= c.open ? 'rgba(0, 192, 135, 0.25)' : 'rgba(246, 70, 93, 0.25)'
    }))

    const lastCandle = formattedCandles[formattedCandles.length - 1]
    const lastVolume = formattedVolumes[formattedVolumes.length - 1]
    const lastTimeNum = Number(lastCandle.time)

    const volumeVisibilityChanged = prevVolumeVisibleRef.current !== Boolean(visibility.volume)
    prevVolumeVisibleRef.current = Boolean(visibility.volume)

    // Smooth real-time update: ONLY if it's NOT a new series, volume visibility didn't change, and count & time match
    const isIncrementalUpdate =
      !isNewSeries &&
      !volumeVisibilityChanged &&
      prevCandlesCountRef.current === formattedCandles.length &&
      prevLastTimeRef.current === lastTimeNum

    volumeSeriesRef.current.applyOptions({ visible: Boolean(visibility.volume) })

    if (isIncrementalUpdate) {
      candleSeriesRef.current.update(lastCandle)
      if (visibility.volume) {
        volumeSeriesRef.current.update(lastVolume)
      }
    } else {
      candleSeriesRef.current.setData(formattedCandles)
      if (visibility.volume) {
        volumeSeriesRef.current.setData(formattedVolumes)
      } else {
        volumeSeriesRef.current.setData([])
      }
      prevCandlesCountRef.current = formattedCandles.length
      prevLastTimeRef.current = lastTimeNum

      if (isNewSeries) {
        focusRecentBars(formattedCandles.length)
      }
    }

    // Markers: Swings and BOS/CHoCH are now rendered on high-fidelity Canvas overlay
    candleSeriesRef.current.setMarkers([])

    redrawCanvasRef.current()
  }, [candles, smc, visibility.volume, symbol, timeframe, focusRecentBars])

  // 4B. Live 1-Second Ticker for Countdown to Bar Close (TradingView Style)
  useEffect(() => {
    if (visibility.countdownBar === false) return
    const timer = setInterval(() => {
      redrawCanvasRef.current()
    }, 1000)
    return () => clearInterval(timer)
  }, [visibility.countdownBar, timeframe])

  // 4. Robust Continuous Coordinate Resolvers (Supports past, future blank space, and mathematical projection)
  const resolveCoord = useCallback((time: number, price: number): { x: number; y: number } | null => {
    if (!chartRef.current || !candleSeriesRef.current || candles.length === 0) return null
    const timeScale = chartRef.current.timeScale()
    const series = candleSeriesRef.current
    const canvas = canvasRef.current
    const width = canvas ? canvas.width : (containerRef.current?.clientWidth || 800)
    const height = canvas ? canvas.height : (containerRef.current?.clientHeight || 500)

    const firstTime = candles[0].time
    const lastTime = candles[candles.length - 1].time
    const timeStep = candles.length > 1 ? (candles[1].time - candles[0].time) : 900

    // Compute fractional continuous logical index
    let logicalIndex: number
    if (time >= lastTime) {
      const futureBars = (time - lastTime) / Math.max(1, timeStep)
      logicalIndex = (candles.length - 1) + futureBars
    } else if (time <= firstTime) {
      const pastBars = (firstTime - time) / Math.max(1, timeStep)
      logicalIndex = 0 - pastBars
    } else {
      let idx = 0
      for (let i = 0; i < candles.length - 1; i++) {
        if (time >= candles[i].time && time <= candles[i + 1].time) {
          idx = i
          break
        }
      }
      const span = candles[idx + 1].time - candles[idx].time
      const frac = span > 0 ? (time - candles[idx].time) / span : 0
      logicalIndex = idx + frac
    }

    // Convert logical index to screen coordinate X
    let x: number | null = timeScale.logicalToCoordinate(logicalIndex as any) as any
    if (x === null || isNaN(x)) {
      const visibleRange = timeScale.getVisibleLogicalRange()
      if (visibleRange && visibleRange.to !== visibleRange.from && width > 0) {
        x = ((logicalIndex - visibleRange.from) / (visibleRange.to - visibleRange.from)) * width
      } else {
        const lastX: number | null = timeScale.timeToCoordinate(lastTime as Time) as any
        const prevX: number | null = candles.length > 1 ? (timeScale.timeToCoordinate(candles[candles.length - 2].time as Time) as any) : null
        const barSpacing = (lastX !== null && prevX !== null) ? Math.abs(lastX - prevX) : 10
        if (lastX !== null) {
          x = lastX + (logicalIndex - (candles.length - 1)) * barSpacing
        } else {
          x = width / 2
        }
      }
    }

    // Convert price to screen coordinate Y with robust fallback
    let y: number | null = series.priceToCoordinate(price) as any
    if (y === null || isNaN(y)) {
      const pTop = series.coordinateToPrice(0 as any)
      const pBottom = series.coordinateToPrice(height as any)
      if (pTop !== null && pBottom !== null && pTop !== pBottom) {
        y = ((pTop - price) / (pTop - pBottom)) * height
      } else {
        y = height / 2
      }
    }

    if (x === null || y === null || isNaN(x) || isNaN(y)) return null
    return { x: Number(x), y: Number(y) }
  }, [candles])

  // Bidirectional resolver: convert x screen coordinate to continuous timestamp (including future/past margins)
  const getTimeFromCoordinate = useCallback((x: number): number | null => {
    if (!chartRef.current || candles.length === 0) return null
    const timeScale = chartRef.current.timeScale()
    const canvas = canvasRef.current
    const width = canvas ? canvas.width : (containerRef.current?.clientWidth || 800)

    const firstTime = candles[0].time
    const lastTime = candles[candles.length - 1].time
    const timeStep = candles.length > 1 ? (candles[1].time - candles[0].time) : 900

    let logical: number | null = timeScale.coordinateToLogical(x as any) as any
    if (logical === null || logical === undefined || isNaN(logical)) {
      const visibleRange = timeScale.getVisibleLogicalRange()
      if (visibleRange && visibleRange.to !== visibleRange.from && width > 0) {
        logical = visibleRange.from + (x / width) * (visibleRange.to - visibleRange.from)
      }
    }

    if (logical !== null && logical !== undefined && !isNaN(logical)) {
      if (logical >= candles.length - 1) {
        const futureBars = logical - (candles.length - 1)
        return Math.round(lastTime + futureBars * timeStep)
      } else if (logical <= 0) {
        return Math.round(firstTime + logical * timeStep)
      } else {
        const idx = Math.min(Math.max(0, Math.floor(logical)), candles.length - 2)
        const frac = logical - idx
        const baseTime = candles[idx].time
        const nextTime = candles[idx + 1].time
        return Math.round(baseTime + frac * (nextTime - baseTime))
      }
    }

    return Math.round(lastTime)
  }, [candles])

  // Bidirectional resolver: convert y screen coordinate to price
  const getPriceFromCoordinate = useCallback((y: number): number | null => {
    if (!candleSeriesRef.current) return null
    const series = candleSeriesRef.current
    const price = series.coordinateToPrice(y as any)
    if (price !== null && price !== undefined && !isNaN(price)) {
      return price
    }
    const canvas = canvasRef.current
    const height = canvas ? canvas.height : (containerRef.current?.clientHeight || 500)
    const pTop = series.coordinateToPrice(0 as any)
    const pBottom = series.coordinateToPrice(height as any)
    if (pTop !== null && pBottom !== null && pTop !== pBottom) {
      return pTop - (y / height) * (pTop - pBottom)
    }
    if (candles.length > 0) {
      return candles[candles.length - 1].close
    }
    return null
  }, [candles])

  // Geometric Hit Testing Utilities for Line Tools & Anchor Handles
  const findDrawingAt = useCallback((px: number, py: number): { drawing: DrawingItem; handleIndex: number | null } | null => {
    const distToSegment = (x: number, y: number, x1: number, y1: number, x2: number, y2: number) => {
      const l2 = (x2 - x1) * (x2 - x1) + (y2 - y1) * (y2 - y1)
      if (l2 === 0) return Math.hypot(x - x1, y - y1)
      let t = ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / l2
      t = Math.max(0, Math.min(1, t))
      return Math.hypot(x - (x1 + t * (x2 - x1)), y - (y1 + t * (y2 - y1)))
    }

    const distToRay = (x: number, y: number, x1: number, y1: number, x2: number, y2: number) => {
      const dx = x2 - x1
      const dy = y2 - y1
      const l2 = dx * dx + dy * dy
      if (l2 === 0) return Math.hypot(x - x1, y - y1)
      let t = ((x - x1) * dx + (y - y1) * dy) / l2
      t = Math.max(0, t)
      return Math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
    }

    const distToLine = (x: number, y: number, x1: number, y1: number, x2: number, y2: number) => {
      const dx = x2 - x1
      const dy = y2 - y1
      const l2 = dx * dx + dy * dy
      if (l2 === 0) return Math.hypot(x - x1, y - y1)
      const t = ((x - x1) * dx + (y - y1) * dy) / l2
      return Math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
    }

    // 1. If a drawing is currently selected, check its handles first
    if (selectedDrawingId) {
      const selected = drawings.find((d) => d.id === selectedDrawingId)
      if (selected) {
        for (let i = 0; i < selected.points.length; i++) {
          const pt = selected.points[i]
          const cp = resolveCoord(pt.time, pt.price)
          if (cp && Math.hypot(px - cp.x, py - cp.y) <= 10) {
            return { drawing: selected, handleIndex: i }
          }
        }
      }
    }

    // 2. Check all drawings in reverse order (top drawings first)
    for (let i = drawings.length - 1; i >= 0; i--) {
      const d = drawings[i]
      const coords = d.points.map((p) => resolveCoord(p.time, p.price))
      if (coords.some((c) => !c)) continue

      // Check anchor handles
      for (let hIdx = 0; hIdx < coords.length; hIdx++) {
        const cp = coords[hIdx]!
        if (Math.hypot(px - cp.x, py - cp.y) <= 9) {
          return { drawing: d, handleIndex: hIdx }
        }
      }

      // Check geometries
      if (d.type === 'horizontal_line') {
        const y = coords[0]!.y
        if (Math.abs(py - y) <= 8) return { drawing: d, handleIndex: null }
      } else if (d.type === 'horizontal_ray') {
        const p1 = coords[0]!
        if (Math.abs(py - p1.y) <= 8 && px >= p1.x - 5) return { drawing: d, handleIndex: null }
      } else if (d.type === 'vertical_line') {
        const x = coords[0]!.x
        if (Math.abs(px - x) <= 8) return { drawing: d, handleIndex: null }
      } else if (d.type === 'crossline') {
        const p1 = coords[0]!
        if (Math.abs(py - p1.y) <= 8 || Math.abs(px - p1.x) <= 8) return { drawing: d, handleIndex: null }
      } else if (d.type === 'ray') {
        if (coords.length >= 2) {
          if (distToRay(px, py, coords[0]!.x, coords[0]!.y, coords[1]!.x, coords[1]!.y) <= 8) {
            return { drawing: d, handleIndex: null }
          }
        }
      } else if (d.type === 'extended_line') {
        if (coords.length >= 2) {
          if (distToLine(px, py, coords[0]!.x, coords[0]!.y, coords[1]!.x, coords[1]!.y) <= 8) {
            return { drawing: d, handleIndex: null }
          }
        }
      } else if (
        d.type === 'trendline' ||
        d.type === 'info_line' ||
        d.type === 'trend_angle' ||
        d.type === 'regression_trend'
      ) {
        if (coords.length >= 2) {
          if (distToSegment(px, py, coords[0]!.x, coords[0]!.y, coords[1]!.x, coords[1]!.y) <= 8) {
            return { drawing: d, handleIndex: null }
          }
        }
      } else if (d.type === 'parallel_channel' && coords.length >= 3) {
        const p1 = coords[0]!
        const p2 = coords[1]!
        const p3 = coords[2]!
        const dx = p2.x - p1.x
        const dy = p2.y - p1.y
        const baseLineYAtP3 = p1.y + (dx !== 0 ? (dy / dx) * (p3.x - p1.x) : 0)
        const offset = p3.y - baseLineYAtP3
        if (distToSegment(px, py, p1.x, p1.y, p2.x, p2.y) <= 8) return { drawing: d, handleIndex: null }
        if (distToSegment(px, py, p1.x, p1.y + offset, p2.x, p2.y + offset) <= 8) return { drawing: d, handleIndex: null }
        if (distToSegment(px, py, p1.x, p1.y + offset / 2, p2.x, p2.y + offset / 2) <= 8) return { drawing: d, handleIndex: null }
      } else if (
        d.type === 'pitchfork' ||
        d.type === 'schiff_pitchfork' ||
        d.type === 'modified_schiff' ||
        d.type === 'inside_pitchfork'
      ) {
        if (coords.length >= 3) {
          const p1 = coords[0]!
          const p2 = coords[1]!
          const p3 = coords[2]!
          const midX = (p2.x + p3.x) / 2
          const midY = (p2.y + p3.y) / 2
          if (distToSegment(px, py, p2.x, p2.y, p3.x, p3.y) <= 8) return { drawing: d, handleIndex: null }
          if (distToRay(px, py, p1.x, p1.y, midX, midY) <= 8) return { drawing: d, handleIndex: null }
          const vx = midX - p1.x
          const vy = midY - p1.y
          if (distToRay(px, py, p2.x, p2.y, p2.x + vx, p2.y + vy) <= 8) return { drawing: d, handleIndex: null }
          if (distToRay(px, py, p3.x, p3.y, p3.x + vx, p3.y + vy) <= 8) return { drawing: d, handleIndex: null }
        }
      } else if (d.type === 'rectangle' && coords.length >= 2) {
        const p1 = coords[0]!
        const p2 = coords[1]!
        const minX = Math.min(p1.x, p2.x)
        const maxX = Math.max(p1.x, p2.x)
        const minY = Math.min(p1.y, p2.y)
        const maxY = Math.max(p1.y, p2.y)
        if (px >= minX - 6 && px <= maxX + 6 && py >= minY - 6 && py <= maxY + 6) {
          return { drawing: d, handleIndex: null }
        }
      }
    }
    return null
  }, [drawings, selectedDrawingId, resolveCoord])

  // 5. Canvas Overlay Rendering Function
  const redrawCanvas = useCallback(() => {
    const canvas = canvasRef.current
    const chart = chartRef.current
    const series = candleSeriesRef.current
    if (!canvas || !chart || !series) return

    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const width = canvas.width
    const height = canvas.height
    ctx.clearRect(0, 0, width, height)

    // 0. Market Sessions - Box/Gradient Zones & Thin Vertical Dashed Lines with Minimalist Top Badges
    if (visibility.marketSessions && (sessionSettings.enabled ?? true)) {
      const isIntraday = !['4h', '1d', '3d', '1w'].includes(timeframe.toLowerCase())
      if (isIntraday) {
        // 0A. Subtle Session Zone Background (Box or Linear Gradient)
        if ((sessionSettings.showZoneBackground ?? true) && sessionZones.length > 0) {
          const zoneStyle = sessionSettings.zoneStyle || 'gradient'
          const zoneOpacity = sessionSettings.zoneOpacity || 0.08

          sessionZones.forEach((zb) => {
            const pStart = resolveCoord(zb.startTime, candles[0]?.close || 1)
            const pEnd = resolveCoord(zb.endTime, candles[0]?.close || 1)
            if (!pStart || !pEnd) return

            const x1 = Math.min(pStart.x, pEnd.x)
            const x2 = Math.max(pStart.x, pEnd.x)
            const zoneW = Math.max(8, x2 - x1)

            if (x1 + zoneW < -50 || x1 > width + 50) return

            ctx.save()
            if (zoneStyle === 'gradient') {
              const grad = ctx.createLinearGradient(0, 0, 0, height)
              grad.addColorStop(0, hexToRgba(zb.session.color, zoneOpacity * 1.5))
              grad.addColorStop(0.35, hexToRgba(zb.session.color, zoneOpacity))
              grad.addColorStop(1, hexToRgba(zb.session.color, zoneOpacity * 0.2))
              ctx.fillStyle = grad
              ctx.fillRect(x1, 0, zoneW, height)
            } else {
              // Soft translucent box
              ctx.fillStyle = hexToRgba(zb.session.color, zoneOpacity)
              ctx.fillRect(x1, 0, zoneW, height)
              ctx.strokeStyle = hexToRgba(zb.session.color, zoneOpacity * 2.2)
              ctx.lineWidth = 1
              ctx.beginPath()
              ctx.moveTo(x1, 0)
              ctx.lineTo(x1 + zoneW, 0)
              ctx.moveTo(x1, height)
              ctx.lineTo(x1 + zoneW, height)
              ctx.stroke()
            }
            ctx.restore()
          })
        }

        // 0B. Thin Vertical Dashed Lines with Minimalist Top Badges
        if ((sessionSettings.showVerticalLines ?? true) && sessionLines.length > 0) {
          const lineStyle = sessionSettings.lineStyle || 'dashed'
          const lineDash = lineStyle === 'dashed' ? [4, 4] : lineStyle === 'dotted' ? [2, 2] : []
          const lineOpacity = sessionSettings.opacity ?? 0.75
          const showBadges = sessionSettings.showSessionBadges ?? true

          sessionLines.forEach((sl) => {
            const p = resolveCoord(sl.candleTime, candles[0]?.close || 1)
            if (!p) return
            const x = p.x
            if (x < -60 || x > width + 60) return

            ctx.save()
            ctx.beginPath()
            ctx.setLineDash(lineDash)
            ctx.lineWidth = sessionSettings.lineWidth || 1
            ctx.strokeStyle = sl.session.color
            ctx.globalAlpha = lineOpacity
            ctx.moveTo(x, 0)
            ctx.lineTo(x, height)
            ctx.stroke()
            ctx.setLineDash([])

            // Minimalist TradingView-Style Badge at top of vertical line
            if (showBadges) {
              ctx.globalAlpha = 1.0
              ctx.font = 'bold 9px monospace'
              const text = sl.label
              const textWidth = ctx.measureText(text).width
              const badgeW = textWidth + 14
              const badgeH = 15
              const badgeX = Math.max(4, Math.min(width - badgeW - 4, x - badgeW / 2))
              const badgeY = 6

              // Badge Background
              ctx.fillStyle = 'rgba(13, 17, 23, 0.90)'
              ctx.fillRect(badgeX, badgeY, badgeW, badgeH)
              ctx.strokeStyle = sl.session.color
              ctx.lineWidth = 1
              ctx.strokeRect(badgeX, badgeY, badgeW, badgeH)

              // Small colored dot inside badge
              ctx.fillStyle = sl.session.color
              ctx.beginPath()
              ctx.arc(badgeX + 6, badgeY + badgeH / 2, 2.5, 0, Math.PI * 2)
              ctx.fill()

              // Badge Text
              ctx.fillStyle = '#f1f5f9'
              ctx.fillText(text, badgeX + 12, badgeY + 11)
            }

            ctx.restore()
          })

          // Draw Next Upcoming Session Vertical Dashed Line into future space
          if (sessionSettings.showUpcomingMarker && activeSessionInfo.nextSession && candles.length > 0) {
            const nextSess = activeSessionInfo.nextSession
            const pFuture = resolveCoord(nextSess.startTimeSec, candles[candles.length - 1].close)
            if (pFuture && pFuture.x > 0 && pFuture.x < width - 10) {
              const x = pFuture.x
              ctx.save()
              ctx.beginPath()
              ctx.setLineDash([3, 3])
              ctx.lineWidth = 1
              ctx.strokeStyle = nextSess.session.color
              ctx.globalAlpha = 0.8
              ctx.moveTo(x, 0)
              ctx.lineTo(x, height)
              ctx.stroke()
              ctx.setLineDash([])

              // Top badge for upcoming session
              ctx.globalAlpha = 1.0
              ctx.font = 'bold 9px monospace'
              const upcomingText = `⏳ ${nextSess.session.label} (${nextSess.countdownStr})`
              const textW = ctx.measureText(upcomingText).width
              const bW = textW + 10
              const bH = 15
              const bX = Math.max(4, Math.min(width - bW - 4, x - bW / 2))
              const bY = 6

              ctx.fillStyle = 'rgba(13, 17, 23, 0.92)'
              ctx.fillRect(bX, bY, bW, bH)
              ctx.strokeStyle = nextSess.session.color
              ctx.lineWidth = 1
              ctx.strokeRect(bX, bY, bW, bH)

              ctx.fillStyle = nextSess.session.color
              ctx.fillText(upcomingText, bX + 5, bY + 11)
              ctx.restore()
            }
          }
        }
      }
    }

    // 0.5. Volume Profile (VPVR - Visible Range Volume Profile + POC, VAH, VAL)
    if (visibility.volumeProfile && candles.length >= 10) {
      const vpConfig: VolumeProfileSettings = vpvrSettings || DEFAULT_VOLUME_PROFILE_SETTINGS
      const maxChartX = Math.max(40, width - 68)

      // 1. Ambil rentang candle (Visible Range di layar saat ini atau Fixed Lookback)
      let vpCandles: Candle[] = []
      if (vpConfig.rangeMode === 'visible') {
        try {
          const logicalRange = chart.timeScale().getVisibleLogicalRange()
          if (logicalRange) {
            const fromIdx = Math.max(0, Math.floor(logicalRange.from))
            const toIdx = Math.min(candles.length - 1, Math.ceil(logicalRange.to))
            if (toIdx >= fromIdx) {
              vpCandles = candles.slice(fromIdx, toIdx + 1)
            }
          }
        } catch {}
        if (vpCandles.length < 5) {
          vpCandles = candles.slice(-150)
        }
      } else {
        const lookback = Math.max(20, vpConfig.fixedLookbackBars || 150)
        vpCandles = candles.slice(-lookback)
      }

      if (vpCandles.length >= 5) {
        let minP = Infinity
        let maxP = -Infinity
        for (let i = 0; i < vpCandles.length; i++) {
          const c = vpCandles[i]
          if (c.low < minP) minP = c.low
          if (c.high > maxP) maxP = c.high
        }

        const priceSpan = maxP - minP
        if (Number.isFinite(priceSpan) && priceSpan > 0) {
          const numRows = Math.max(12, Math.min(120, vpConfig.rowSize || 48))
          const binStep = priceSpan / numRows

          interface VpBin {
            lowPrice: number
            highPrice: number
            midPrice: number
            upVol: number
            downVol: number
            totalVol: number
            inVa: boolean
            isHvn: boolean
          }

          const bins: VpBin[] = Array.from({ length: numRows }, (_, idx) => {
            const lowPrice = minP + idx * binStep
            const highPrice = lowPrice + binStep
            return {
              lowPrice,
              highPrice,
              midPrice: (lowPrice + highPrice) / 2,
              upVol: 0,
              downVol: 0,
              totalVol: 0,
              inVa: false,
              isHvn: false
            }
          })

          // 2. Distribusikan volume tiap candle ke dalam baris-baris harga yang dilewatinya
          for (let i = 0; i < vpCandles.length; i++) {
            const c = vpCandles[i]
            const vol = Number(c.volume) || 0
            if (vol <= 0) continue

            let buyVol = 0
            let sellVol = 0
            if (c.taker_buy_volume && c.taker_buy_volume > 0 && c.taker_buy_volume <= vol) {
              buyVol = c.taker_buy_volume
              sellVol = Math.max(0, vol - c.taker_buy_volume)
            } else {
              const cRange = c.high - c.low
              const buyRatio =
                cRange > 0
                  ? c.close >= c.open
                    ? 0.5 + 0.5 * ((c.close - c.open) / cRange)
                    : 0.5 * ((c.close - c.low) / cRange)
                  : c.close >= c.open
                    ? 1
                    : 0
              buyVol = vol * buyRatio
              sellVol = vol * (1 - buyRatio)
            }

            const startBin = Math.max(0, Math.min(numRows - 1, Math.floor((c.low - minP) / binStep)))
            const endBin = Math.max(0, Math.min(numRows - 1, Math.floor((c.high - minP) / binStep)))
            const spanCount = Math.max(1, endBin - startBin + 1)
            const upPerBin = buyVol / spanCount
            const downPerBin = sellVol / spanCount
            const totPerBin = vol / spanCount

            for (let b = startBin; b <= endBin; b++) {
              bins[b].upVol += upPerBin
              bins[b].downVol += downPerBin
              bins[b].totalVol += totPerBin
            }
          }

          // 3. Cari POC (Point of Control) & Total Volume
          let pocIdx = 0
          let maxBinVol = 0
          let totalProfileVol = 0
          for (let i = 0; i < numRows; i++) {
            totalProfileVol += bins[i].totalVol
            if (bins[i].totalVol > maxBinVol) {
              maxBinVol = bins[i].totalVol
              pocIdx = i
            }
          }

          if (maxBinVol > 0 && totalProfileVol > 0) {
            // 4. Hitung Value Area (Standar 70% dari Total Volume mulai ekspansi dari POC)
            const vaTargetVol = totalProfileVol * ((vpConfig.valueAreaVolumePct || 70) / 100)
            let vaLowIdx = pocIdx
            let vaHighIdx = pocIdx
            let accumVaVol = bins[pocIdx].totalVol

            while (accumVaVol < vaTargetVol && (vaLowIdx > 0 || vaHighIdx < numRows - 1)) {
              const upCandidate = vaHighIdx < numRows - 1 ? bins[vaHighIdx + 1].totalVol : -1
              const downCandidate = vaLowIdx > 0 ? bins[vaLowIdx - 1].totalVol : -1

              if (upCandidate >= downCandidate && vaHighIdx < numRows - 1) {
                vaHighIdx++
                accumVaVol += bins[vaHighIdx].totalVol
              } else if (vaLowIdx > 0) {
                vaLowIdx--
                accumVaVol += bins[vaLowIdx].totalVol
              } else {
                break
              }
            }

            for (let i = vaLowIdx; i <= vaHighIdx; i++) {
              bins[i].inVa = true
            }

            // Deteksi High Volume Nodes (HVN lokal selain POC)
            for (let i = 1; i < numRows - 1; i++) {
              if (
                i !== pocIdx &&
                bins[i].totalVol > bins[i - 1].totalVol &&
                bins[i].totalVol > bins[i + 1].totalVol &&
                bins[i].totalVol >= maxBinVol * 0.58
              ) {
                bins[i].isHvn = true
              }
            }

            const isRight = vpConfig.placement !== 'left'
            const maxBarW = Math.max(36, Math.min(maxChartX * 0.45, (maxChartX * (vpConfig.widthPct || 24)) / 100))

            ctx.save()

            // A. Background Shading Area Nilai (Value Area Box entre VAL & VAH)
            const vahPrice = bins[vaHighIdx].highPrice
            const valPrice = bins[vaLowIdx].lowPrice
            const pocPrice = bins[pocIdx].midPrice
            const yVah = series.priceToCoordinate(vahPrice)
            const yVal = series.priceToCoordinate(valPrice)
            const yPoc = series.priceToCoordinate(pocPrice)

            if (vpConfig.vaBackgroundShading && yVah !== null && yVal !== null) {
              const vaTop = Math.min(yVah, yVal)
              const vaHeight = Math.abs(yVal - yVah)
              const boxX = isRight ? maxChartX - maxBarW - 8 : 0
              const boxW = maxBarW + 8
              ctx.fillStyle = vpConfig.vahColor || '#38bdf8'
              ctx.globalAlpha = vpConfig.vaBackgroundOpacity || 0.06
              ctx.fillRect(boxX, vaTop, boxW, vaHeight)
              ctx.globalAlpha = 1.0
            }

            // B. Render Horizontal Histogram Bars untuk setiap Row
            for (let i = 0; i < numRows; i++) {
              const bin = bins[i]
              if (bin.totalVol <= 0) continue

              const yTop = series.priceToCoordinate(bin.highPrice)
              const yBot = series.priceToCoordinate(bin.lowPrice)
              if (yTop === null || yBot === null) continue

              const barTop = Math.min(yTop, yBot) + 0.5
              const barH = Math.max(1.5, Math.abs(yBot - yTop) - 1)
              if (barTop + barH < 0 || barTop > height) continue

              const totalW = (bin.totalVol / maxBinVol) * maxBarW
              const upW = (bin.upVol / maxBinVol) * maxBarW
              const downW = (bin.downVol / maxBinVol) * maxBarW
              const isPocRow = i === pocIdx

              const alpha = isPocRow
                ? Math.min(0.92, (vpConfig.barOpacity || 0.52) + 0.25)
                : bin.inVa
                  ? vpConfig.barOpacity || 0.52
                  : vpConfig.outsideVaOpacity || 0.22

              ctx.globalAlpha = alpha

              if (vpConfig.volumeType === 'up_down') {
                if (isRight) {
                  // Up/Buy Volume menempel dari kanan (maxChartX) ke kiri
                  ctx.fillStyle = vpConfig.upVolumeColor || '#00c087'
                  ctx.fillRect(maxChartX - upW, barTop, upW, barH)
                  // Down/Sell Volume menyambung di sebelah kirinya
                  ctx.fillStyle = vpConfig.downVolumeColor || '#f6465d'
                  ctx.fillRect(maxChartX - upW - downW, barTop, downW, barH)
                } else {
                  ctx.fillStyle = vpConfig.upVolumeColor || '#00c087'
                  ctx.fillRect(0, barTop, upW, barH)
                  ctx.fillStyle = vpConfig.downVolumeColor || '#f6465d'
                  ctx.fillRect(upW, barTop, downW, barH)
                }
              } else if (vpConfig.volumeType === 'delta') {
                const isBuyDom = bin.upVol >= bin.downVol
                ctx.fillStyle = isBuyDom ? (vpConfig.upVolumeColor || '#00c087') : (vpConfig.downVolumeColor || '#f6465d')
                const xStart = isRight ? maxChartX - totalW : 0
                ctx.fillRect(xStart, barTop, totalW, barH)
              } else {
                ctx.fillStyle = bin.inVa ? (vpConfig.upVolumeColor || '#00c087') : '#64748b'
                const xStart = isRight ? maxChartX - totalW : 0
                ctx.fillRect(xStart, barTop, totalW, barH)
              }

              // Highlight khusus pada baris POC atau HVN
              if (isPocRow) {
                ctx.globalAlpha = 0.95
                ctx.strokeStyle = vpConfig.pocColor || '#f0b90b'
                ctx.lineWidth = 1.2
                const xStart = isRight ? maxChartX - totalW : 0
                ctx.strokeRect(xStart, barTop, totalW, barH)
              } else if (vpConfig.showHvnLvn && bin.isHvn) {
                ctx.globalAlpha = 0.85
                ctx.fillStyle = '#f0b90b'
                const tipX = isRight ? maxChartX - totalW - 2 : totalW
                ctx.fillRect(tipX, barTop, 2, barH)
              }
            }

            ctx.globalAlpha = 1.0

            // Helper untuk menggambar garis level VPVR (POC, VAH, VAL) beserta Pill Badge
            const drawVpLevel = (
              yCoord: number | null,
              priceVal: number,
              tag: string,
              color: string,
              lineW: number,
              isDashed: boolean,
              extendFull: boolean
            ) => {
              if (yCoord === null || yCoord < 0 || yCoord > height) return

              const lineStartX = extendFull
                ? 0
                : isRight
                  ? Math.max(0, maxChartX - maxBarW - 24)
                  : 0
              const lineEndX = extendFull
                ? maxChartX
                : isRight
                  ? maxChartX
                  : Math.min(maxChartX, maxBarW + 24)

              ctx.save()
              ctx.beginPath()
              ctx.strokeStyle = color
              ctx.lineWidth = lineW
              ctx.setLineDash(isDashed ? [4, 3] : [])
              ctx.moveTo(lineStartX, yCoord)
              ctx.lineTo(lineEndX, yCoord)
              ctx.stroke()
              ctx.setLineDash([])

              if (vpConfig.showLabels) {
                const labelStr = `${tag} $${formatPrice(priceVal)}`
                ctx.font = 'bold 9px Inter, monospace'
                const textW = ctx.measureText(labelStr).width
                const padX = 5
                const pillW = textW + padX * 2
                const pillH = 14
                const pillX = isRight
                  ? Math.max(6, maxChartX - pillW - 4)
                  : 6
                const pillY = yCoord - pillH / 2

                ctx.fillStyle = 'rgba(11, 15, 25, 0.90)'
                ctx.strokeStyle = color
                ctx.lineWidth = 1
                ctx.beginPath()
                if (typeof (ctx as any).roundRect === 'function') {
                  ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 3)
                } else {
                  ctx.rect(pillX, pillY, pillW, pillH)
                }
                ctx.fill()
                ctx.stroke()

                ctx.textAlign = 'left'
                ctx.fillStyle = color
                ctx.fillText(labelStr, pillX + padX, pillY + 10)
              }
              ctx.restore()
            }

            // C. Gambar garis VAH, VAL, dan POC
            if (vpConfig.showVah) {
              drawVpLevel(yVah, vahPrice, 'VAH', vpConfig.vahColor || '#38bdf8', vpConfig.vahLineWidth || 1.2, true, false)
            }
            if (vpConfig.showVal) {
              drawVpLevel(yVal, valPrice, 'VAL', vpConfig.valColor || '#38bdf8', vpConfig.valLineWidth || 1.2, true, false)
            }
            if (vpConfig.showPoc) {
              drawVpLevel(
                yPoc,
                pocPrice,
                'POC',
                vpConfig.pocColor || '#f0b90b',
                vpConfig.pocLineWidth || 1.8,
                false,
                Boolean(vpConfig.pocExtendFull)
              )
            }

            ctx.restore()
          }
        }
      }
    }

    // 0.6. Coinglass Authentic Liquidation Heatmap (100x / 50x / 25x / 10x Continuous Thermal Matrix)
    if (visibility.liquidationHeatmap && candles.length >= 20) {
      const ofConfig: OrderflowSettings = orderflowSettings || DEFAULT_ORDERFLOW_SETTINGS
      const maxChartX = Math.max(40, width - 68)
      const lookbackCount = Math.max(40, Math.min(candles.length, ofConfig.liqLookbackBars || 180))
      const sliceStart = candles.length - lookbackCount
      const lbCandles = candles.slice(sliceStart)
      const currentPrice = candles[candles.length - 1].close

      const activeTiers: { label: string; dist: number; weight: number }[] = []
      if (ofConfig.enable100x) activeTiers.push({ label: '100x', dist: 0.0095, weight: 1.40 })
      if (ofConfig.enable50x) activeTiers.push({ label: '50x', dist: 0.0190, weight: 1.25 })
      if (ofConfig.enable25x) activeTiers.push({ label: '25x', dist: 0.0385, weight: 1.05 })
      if (ofConfig.enable10x) activeTiers.push({ label: '10x', dist: 0.0950, weight: 0.85 })

      if (activeTiers.length > 0 && lbCandles.length >= 10) {
        const n = lbCandles.length

        // Hitung rata-rata dollar volume untuk normalisasi bobot klaster likuidasi
        let totalDollarVol = 0
        let validVolCount = 0
        for (let i = 0; i < n; i++) {
          const v = (lbCandles[i].volume || 0) * (lbCandles[i].close || currentPrice)
          if (v > 0) {
            totalDollarVol += v
            validVolCount++
          }
        }
        const avgDollarVol = validVolCount > 0 ? Math.max(1000, totalDollarVol / validVolCount) : 100000

        // Deteksi swing pivot (lokal high/low radius 2 bar) tempat akumulasi likuiditas tertinggi
        const isPivotHigh = new Array<boolean>(n).fill(false)
        const isPivotLow = new Array<boolean>(n).fill(false)
        for (let i = 2; i < n - 2; i++) {
          const h = lbCandles[i].high
          const l = lbCandles[i].low
          if (h >= lbCandles[i - 1].high && h >= lbCandles[i - 2].high && h >= lbCandles[i + 1].high && h >= lbCandles[i + 2].high) {
            isPivotHigh[i] = true
          }
          if (l <= lbCandles[i - 1].low && l <= lbCandles[i - 2].low && l <= lbCandles[i + 1].low && l <= lbCandles[i + 2].low) {
            isPivotLow[i] = true
          }
        }

        // Tentukan rentang harga vertikal heatmap dengan margin leverage
        let minLow = Infinity
        let maxHigh = -Infinity
        for (let i = 0; i < n; i++) {
          if (lbCandles[i].low < minLow) minLow = lbCandles[i].low
          if (lbCandles[i].high > maxHigh) maxHigh = lbCandles[i].high
        }
        const maxTierDist = activeTiers.reduce((max, t) => Math.max(max, t.dist), 0.02)
        minLow = minLow * (1 - maxTierDist * 1.05)
        maxHigh = maxHigh * (1 + maxTierDist * 1.05)
        const span = maxHigh - minLow

        // Granularitas vertikal tinggi khas Coinglass (96 baris harga)
        const numBuckets = 96
        const bucketStep = span / numBuckets

        if (Number.isFinite(span) && span > 0 && bucketStep > 0) {
          interface LiqBucket {
            lowP: number
            highP: number
            midP: number
            unsweptWeight: number
            sweptWeight: number
            totalDensity: number
            earliestOriginTime: number
            side: 'SHORT_LIQ' | 'LONG_LIQ'
            tierCounts: Record<string, number>
          }

          const buckets: LiqBucket[] = Array.from({ length: numBuckets }, (_, idx) => {
            const lowP = minLow + idx * bucketStep
            const highP = lowP + bucketStep
            const midP = (lowP + highP) / 2
            return {
              lowP,
              highP,
              midP,
              unsweptWeight: 0,
              sweptWeight: 0,
              totalDensity: 0,
              earliestOriginTime: lbCandles[n - 1].time,
              side: midP >= currentPrice ? 'SHORT_LIQ' : 'LONG_LIQ',
              tierCounts: {}
            }
          })

          // Evaluasi level likuidasi untuk setiap bar beserta status tersapu (swept)
          for (let i = 0; i < n - 1; i++) {
            const c = lbCandles[i]
            const cDollarVol = (c.volume || 0) * (c.close || currentPrice)
            const relVol = Math.max(0.3, Math.min(4.5, cDollarVol / avgDollarVol))
            const pivotBoostHigh = isPivotHigh[i] ? 2.5 : 1.0
            const pivotBoostLow = isPivotLow[i] ? 2.5 : 1.0
            const recencyRatio = (i + 1) / n
            const timeDecay = 0.70 + 0.30 * recencyRatio
            const hlc3 = (c.high + c.low + c.close) / 3

            for (let t = 0; t < activeTiers.length; t++) {
              const tier = activeTiers[t]

              // 1. Short Liquidation Pool di atas High & Typical Price (Short Squeeze Target)
              // Kombinasi titik ekstrim wick + volume body hlc3 agar sebaran awan likuidasi mulus & kontinu
              const shortPoints: { price: number; subWeight: number }[] = [
                { price: c.high * (1 + tier.dist), subWeight: 0.55 * pivotBoostHigh },
                { price: hlc3 * (1 + tier.dist), subWeight: 0.45 }
              ]

              for (const pt of shortPoints) {
                const shortLiqPrice = pt.price
                if (shortLiqPrice >= minLow && shortLiqPrice <= maxHigh) {
                  let sweptIdx = -1
                  for (let k = i + 1; k < n; k++) {
                    if (lbCandles[k].high >= shortLiqPrice) {
                      sweptIdx = k
                      break
                    }
                  }

                  const isSwept = sweptIdx !== -1
                  const bIdx = Math.floor((shortLiqPrice - minLow) / bucketStep)

                  if (bIdx >= 0 && bIdx < numBuckets) {
                    const w = relVol * tier.weight * pt.subWeight * timeDecay
                    const b = buckets[bIdx]
                    if (isSwept) {
                      b.sweptWeight += w * 0.22
                    } else {
                      b.unsweptWeight += w
                      if (c.time < b.earliestOriginTime) b.earliestOriginTime = c.time
                    }
                    b.tierCounts[tier.label] = (b.tierCounts[tier.label] || 0) + w
                  }
                }
              }

              // 2. Long Liquidation Pool di bawah Low & Typical Price (Long Squeeze Target)
              // Kombinasi titik ekstrim wick + volume body hlc3
              const longPoints: { price: number; subWeight: number }[] = [
                { price: c.low * (1 - tier.dist), subWeight: 0.55 * pivotBoostLow },
                { price: hlc3 * (1 - tier.dist), subWeight: 0.45 }
              ]

              for (const pt of longPoints) {
                const longLiqPrice = pt.price
                if (longLiqPrice >= minLow && longLiqPrice <= maxHigh) {
                  let sweptIdx = -1
                  for (let k = i + 1; k < n; k++) {
                    if (lbCandles[k].low <= longLiqPrice) {
                      sweptIdx = k
                      break
                    }
                  }

                  const isSwept = sweptIdx !== -1
                  const bIdx = Math.floor((longLiqPrice - minLow) / bucketStep)

                  if (bIdx >= 0 && bIdx < numBuckets) {
                    const w = relVol * tier.weight * pt.subWeight * timeDecay
                    const b = buckets[bIdx]
                    if (isSwept) {
                      b.sweptWeight += w * 0.22
                    } else {
                      b.unsweptWeight += w
                      if (c.time < b.earliestOriginTime) b.earliestOriginTime = c.time
                    }
                    b.tierCounts[tier.label] = (b.tierCounts[tier.label] || 0) + w
                  }
                }
              }
            }
          }

          // Hitung densitas total dan temukan nilai maksimum
          let maxUnsweptWeight = 0
          let maxTotalDensity = 0
          for (let i = 0; i < numBuckets; i++) {
            const b = buckets[i]
            b.totalDensity = b.unsweptWeight + b.sweptWeight
            if (b.unsweptWeight > maxUnsweptWeight) maxUnsweptWeight = b.unsweptWeight
            if (b.totalDensity > maxTotalDensity) maxTotalDensity = b.totalDensity
          }

          if (maxTotalDensity > 0) {
            // Palet Warna Thermal Coinglass Otentik (Interpolasi Mulus 7-Stop)
            const getCoinglassColor = (norm: number, alpha: number): string => {
              const t = Math.max(0, Math.min(1, norm))
              const theme = ofConfig.liqTheme || 'coinglass'

              if (theme === 'fire') {
                let r = 0, g = 0, b = 0
                if (t < 0.25) {
                  const u = t / 0.25
                  r = Math.round(120 * u + 40)
                  g = Math.round(10 * u)
                  b = Math.round(20 * (1 - u))
                } else if (t < 0.55) {
                  const u = (t - 0.25) / 0.30
                  r = Math.round(160 + 80 * u)
                  g = Math.round(10 + 90 * u)
                  b = 0
                } else if (t < 0.85) {
                  const u = (t - 0.55) / 0.30
                  r = Math.round(240 + 15 * u)
                  g = Math.round(100 + 120 * u)
                  b = Math.round(20 * u)
                } else {
                  const u = (t - 0.85) / 0.15
                  r = 255
                  g = Math.round(220 + 35 * u)
                  b = Math.round(20 + 200 * u)
                }
                return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`
              }

              if (theme === 'cyber') {
                let r = 0, g = 0, b = 0
                if (t < 0.30) {
                  const u = t / 0.30
                  r = Math.round(10 + 20 * u)
                  g = Math.round(25 + 90 * u)
                  b = Math.round(80 + 160 * u)
                } else if (t < 0.60) {
                  const u = (t - 0.30) / 0.30
                  r = Math.round(30 + 10 * u)
                  g = Math.round(115 + 100 * u)
                  b = Math.round(240 - 50 * u)
                } else if (t < 0.85) {
                  const u = (t - 0.60) / 0.25
                  r = Math.round(40 + 180 * u)
                  g = Math.round(215 + 30 * u)
                  b = Math.round(190 - 150 * u)
                } else {
                  const u = (t - 0.85) / 0.15
                  r = Math.round(220 + 35 * u)
                  g = Math.round(245 + 10 * u)
                  b = Math.round(40 + 180 * u)
                }
                return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`
              }

              // Coinglass Classic 7-Stop Thermal Ramp:
              // 0.00: Dark Void (#0b092b) -> 0.16: Deep Violet (#3b1063) -> 0.34: Royal Blue (#1e40af)
              // -> 0.52: Cyan Aqua (#06b6d4) -> 0.70: Emerald Green (#10b981) -> 0.86: Gold Yellow (#facc15) -> 1.00: White Hot (#ffffea)
              let r = 11, g = 9, b = 43
              if (t <= 0.16) {
                const u = t / 0.16
                r = Math.round(11 + (59 - 11) * u)
                g = Math.round(9 + (16 - 9) * u)
                b = Math.round(43 + (99 - 43) * u)
              } else if (t <= 0.34) {
                const u = (t - 0.16) / 0.18
                r = Math.round(59 + (30 - 59) * u)
                g = Math.round(16 + (64 - 16) * u)
                b = Math.round(99 + (175 - 99) * u)
              } else if (t <= 0.52) {
                const u = (t - 0.34) / 0.18
                r = Math.round(30 + (6 - 30) * u)
                g = Math.round(64 + (182 - 64) * u)
                b = Math.round(175 + (212 - 175) * u)
              } else if (t <= 0.70) {
                const u = (t - 0.52) / 0.18
                r = Math.round(6 + (16 - 6) * u)
                g = Math.round(182 + (185 - 182) * u)
                b = Math.round(212 + (129 - 212) * u)
              } else if (t <= 0.86) {
                const u = (t - 0.70) / 0.16
                r = Math.round(16 + (250 - 16) * u)
                g = Math.round(185 + (204 - 185) * u)
                b = Math.round(129 + (21 - 129) * u)
              } else {
                const u = (t - 0.86) / 0.14
                r = Math.round(250 + (255 - 250) * u)
                g = Math.round(204 + (255 - 204) * u)
                b = Math.round(21 + (230 - 21) * u)
              }
              return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`
            }

            const minThresh = ofConfig.minIntensityThreshold || 0.25
            const baseOpacity = ofConfig.liqOpacity || 0.55
            ctx.save()

            // 1. Render Pita-Pita Thermal Heatmap Horizontal
            for (let i = 0; i < numBuckets; i++) {
              const b = buckets[i]
              const norm = b.totalDensity / maxTotalDensity
              if (norm < minThresh * 0.6) continue

              const yTop = series.priceToCoordinate(b.highP)
              const yBot = series.priceToCoordinate(b.lowP)
              if (yTop === null || yBot === null) continue

              const bandY = Math.min(yTop, yBot)
              const bandH = Math.max(2, Math.abs(yBot - yTop))
              if (bandY + bandH < 0 || bandY > height) continue

              const hasUnswept = b.unsweptWeight > 0
              const pOrigin = resolveCoord(b.earliestOriginTime, b.midP)
              const startX = pOrigin ? Math.max(0, Math.min(maxChartX - 40, pOrigin.x)) : 0
              const bandW = Math.max(24, maxChartX - startX)

              const activeAlpha = Math.min(0.85, baseOpacity * (hasUnswept ? (0.35 + 0.65 * norm) : (0.12 + 0.25 * norm)))

              // Gradient horizontal mulus dari titik asal menuju harga terkini/kanan
              const hGrad = ctx.createLinearGradient(startX, 0, maxChartX, 0)
              hGrad.addColorStop(0, getCoinglassColor(norm, activeAlpha * 0.35))
              hGrad.addColorStop(Math.min(0.25, 40 / bandW), getCoinglassColor(norm, activeAlpha))
              hGrad.addColorStop(1, getCoinglassColor(norm, activeAlpha * 0.95))

              ctx.fillStyle = hGrad
              ctx.fillRect(startX, bandY, bandW, bandH)
            }

            // Skala estimasi nominal USD yang dikalibrasi dengan Open Interest riil Binance (jika ada)
            const oiTotalUsd = openInterest?.open_interest_value && openInterest.open_interest_value > 0
              ? openInterest.open_interest_value
              : 0
            const dollarScale = oiTotalUsd > 0
              ? Math.max(avgDollarVol * 0.40, (oiTotalUsd * 0.045) / Math.max(1, maxUnsweptWeight))
              : avgDollarVol * 0.45

            // 2. Coinglass Right-Side Liquidation Depth Profile / Bar (Histogram di sisi kanan dekat sumbu harga)
            if (ofConfig.showLiqProfileBar !== false && maxUnsweptWeight > 0) {
              const profileW = 74
              let peakShortIdx = -1
              let peakLongIdx = -1
              let peakShortW = 0
              let peakLongW = 0

              for (let i = 0; i < numBuckets; i++) {
                const b = buckets[i]
                if (b.unsweptWeight <= 0) continue
                const norm = b.unsweptWeight / maxUnsweptWeight
                if (norm < 0.08) continue

                const yTop = series.priceToCoordinate(b.highP)
                const yBot = series.priceToCoordinate(b.lowP)
                if (yTop === null || yBot === null) continue

                const bandY = Math.min(yTop, yBot)
                const bandH = Math.max(2, Math.abs(yBot - yTop))
                if (bandY + bandH < 0 || bandY > height) continue

                const barW = Math.max(3, norm * profileW)
                const barX = maxChartX - barW

                // Bar profile dengan warna thermal sesuai intensitas
                ctx.fillStyle = getCoinglassColor(norm, 0.70)
                ctx.fillRect(barX, bandY, barW, bandH)

                // Garis aksen highlight tepi kanan
                ctx.fillStyle = getCoinglassColor(norm, 0.95)
                ctx.fillRect(maxChartX - 1.5, bandY, 1.5, bandH)

                if (b.side === 'SHORT_LIQ' && b.unsweptWeight > peakShortW) {
                  peakShortW = b.unsweptWeight
                  peakShortIdx = i
                } else if (b.side === 'LONG_LIQ' && b.unsweptWeight > peakLongW) {
                  peakLongW = b.unsweptWeight
                  peakLongIdx = i
                }
              }

              // Label nominal estimasi $ volume pada puncak short & long likuidasi terbesar
              const renderPeakDepthBadge = (bIdx: number, isShort: boolean) => {
                if (bIdx < 0) return
                const b = buckets[bIdx]
                const norm = b.unsweptWeight / maxUnsweptWeight
                if (norm < 0.65) return

                const yMid = series.priceToCoordinate(b.midP)
                if (yMid === null || yMid < 15 || yMid > height - 15) return

                // Estimasi realistis $ USD dari bobot klaster likuidasi dikalibrasi OI
                const estDollarLiq = b.unsweptWeight * dollarScale
                const depthText = formatOpenInterestValue(estDollarLiq)

                ctx.font = 'bold 8.5px Inter, monospace'
                const tw = ctx.measureText(depthText).width
                const bx = maxChartX - (norm * profileW) - tw - 12
                const by = yMid - 7

                ctx.fillStyle = 'rgba(10, 14, 23, 0.88)'
                ctx.strokeStyle = isShort ? 'rgba(239, 68, 68, 0.6)' : 'rgba(16, 185, 129, 0.6)'
                ctx.lineWidth = 1
                ctx.beginPath()
                if (typeof (ctx as any).roundRect === 'function') {
                  ;(ctx as any).roundRect(bx, by, tw + 8, 14, 3)
                } else {
                  ctx.rect(bx, by, tw + 8, 14)
                }
                ctx.fill()
                ctx.stroke()

                ctx.fillStyle = norm >= 0.85 ? '#fde047' : '#e2e8f0'
                ctx.textAlign = 'left'
                ctx.fillText(depthText, bx + 4, by + 10)
              }

              renderPeakDepthBadge(peakShortIdx, true)
              renderPeakDepthBadge(peakLongIdx, false)
            }

            // 3. Top Magnet Short Liq (di atas harga) & Top Magnet Long Liq (di bawah harga)
            if (ofConfig.showLiqMagnets && maxUnsweptWeight > 0) {
              const shortPools = buckets
                .filter((b) => b.side === 'SHORT_LIQ' && b.unsweptWeight / maxUnsweptWeight >= minThresh)
                .sort((a, b) => b.unsweptWeight - a.unsweptWeight)
                .slice(0, 2)

              const longPools = buckets
                .filter((b) => b.side === 'LONG_LIQ' && b.unsweptWeight / maxUnsweptWeight >= minThresh)
                .sort((a, b) => b.unsweptWeight - a.unsweptWeight)
                .slice(0, 2)

              const drawMagnetPool = (pool: LiqBucket, rank: number) => {
                const y = series.priceToCoordinate(pool.midP)
                if (y === null || y < 10 || y > height - 24) return

                const norm = pool.unsweptWeight / maxUnsweptWeight
                const pOrigin = resolveCoord(pool.earliestOriginTime, pool.midP)
                const startX = pOrigin ? Math.max(0, Math.min(maxChartX - 80, pOrigin.x)) : 0

                // Cari dominant tier label
                let domTier = '50x'
                let bestW = -1
                Object.entries(pool.tierCounts).forEach(([tName, wVal]) => {
                  if (wVal > bestW) {
                    bestW = wVal
                    domTier = tName
                  }
                })

                const color = rank === 0 ? '#facc15' : '#22d3ee'
                ctx.save()
                ctx.beginPath()
                ctx.strokeStyle = color
                ctx.lineWidth = rank === 0 ? 1.6 : 1.1
                ctx.setLineDash(rank === 0 ? [6, 3] : [3, 3])
                ctx.moveTo(startX, y)
                ctx.lineTo(maxChartX, y)
                ctx.stroke()
                ctx.setLineDash([])

                if (ofConfig.showLiqLabels) {
                  const sideTag = pool.side === 'SHORT_LIQ' ? 'SHORT LIQ' : 'LONG LIQ'
                  const pctDist = Math.abs(((pool.midP - currentPrice) / currentPrice) * 100).toFixed(2)
                  const estUsd = formatOpenInterestValue(pool.unsweptWeight * dollarScale)
                  const labelText = `🔥 ${sideTag} [${domTier}] $${formatPrice(pool.midP)} • ${estUsd} (${pool.side === 'SHORT_LIQ' ? '+' : '-'}${pctDist}%)`
                  ctx.font = 'bold 9px Inter, monospace'
                  const textW = ctx.measureText(labelText).width
                  const padX = 6
                  const pillW = textW + padX * 2
                  const pillH = 15
                  const pillX = Math.max(8, Math.min(startX + 8, maxChartX - pillW - 85))
                  const pillY = y - pillH / 2

                  ctx.fillStyle = 'rgba(11, 15, 25, 0.94)'
                  ctx.strokeStyle = color
                  ctx.lineWidth = 1
                  ctx.beginPath()
                  if (typeof (ctx as any).roundRect === 'function') {
                    ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 3.5)
                  } else {
                    ctx.rect(pillX, pillY, pillW, pillH)
                  }
                  ctx.fill()
                  ctx.stroke()

                  ctx.textAlign = 'left'
                  ctx.fillStyle = norm >= 0.75 ? '#fde047' : color
                  ctx.fillText(labelText, pillX + padX, pillY + 11)
                }
                ctx.restore()
              }

              shortPools.forEach((p, idx) => drawMagnetPool(p, idx))
              longPools.forEach((p, idx) => drawMagnetPool(p, idx))
            }

            // 4. Coinglass Thermal Intensity Color Scale (Legend Bar di sudut chart)
            if (ofConfig.showLiqLegend !== false) {
              const legendW = 205
              const legendH = 38
              const legendX = Math.max(12, maxChartX - legendW - 14)
              const legendY = 16

              ctx.save()
              ctx.fillStyle = 'rgba(12, 16, 26, 0.88)'
              ctx.strokeStyle = 'rgba(45, 55, 75, 0.65)'
              ctx.lineWidth = 1
              ctx.beginPath()
              if (typeof (ctx as any).roundRect === 'function') {
                ;(ctx as any).roundRect(legendX, legendY, legendW, legendH, 5)
              } else {
                ctx.rect(legendX, legendY, legendW, legendH)
              }
              ctx.fill()
              ctx.stroke()

              // Header teks legend
              ctx.font = 'bold 8.5px Inter, monospace'
              ctx.textAlign = 'left'
              ctx.fillStyle = '#f8fafc'
              ctx.fillText('🔥 COINGLASS HEATMAP', legendX + 7, legendY + 11)

              // Tiers aktif
              const tierStr = activeTiers.map((t) => t.label).join(' • ')
              ctx.font = '7.5px Inter, monospace'
              ctx.textAlign = 'right'
              ctx.fillStyle = '#fbbf24'
              ctx.fillText(tierStr, legendX + legendW - 7, legendY + 11)

              // Pita gradient thermal 7-stop
              const gradBarX = legendX + 7
              const gradBarY = legendY + 16
              const gradBarW = legendW - 14
              const gradBarH = 5

              const cGrad = ctx.createLinearGradient(gradBarX, 0, gradBarX + gradBarW, 0)
              cGrad.addColorStop(0.0, '#0b092b')
              cGrad.addColorStop(0.16, '#3b1063')
              cGrad.addColorStop(0.34, '#1e40af')
              cGrad.addColorStop(0.52, '#06b6d4')
              cGrad.addColorStop(0.70, '#10b981')
              cGrad.addColorStop(0.86, '#facc15')
              cGrad.addColorStop(1.0, '#ffffea')

              ctx.fillStyle = cGrad
              ctx.fillRect(gradBarX, gradBarY, gradBarW, gradBarH)

              // Teks Min / Mid / High
              ctx.font = '7.5px Inter, monospace'
              ctx.textAlign = 'left'
              ctx.fillStyle = '#64748b'
              ctx.fillText('Min Liq', gradBarX, gradBarY + gradBarH + 9)

              ctx.textAlign = 'center'
              ctx.fillStyle = '#94a3b8'
              ctx.fillText('Mid', gradBarX + gradBarW / 2, gradBarY + gradBarH + 9)

              ctx.textAlign = 'right'
              ctx.fillStyle = '#facc15'
              ctx.fillText('High Density', gradBarX + gradBarW, gradBarY + gradBarH + 9)

              ctx.restore()
            }

            ctx.restore()
          }
        }
      }
    }

    // 0.7. CVD (Cumulative Volume Delta) & Orderflow Divergence Indicator
    if (visibility.cvdOrderflow && candles.length >= 15) {
      const ofConfig: OrderflowSettings = orderflowSettings || DEFAULT_ORDERFLOW_SETTINGS
      const maxChartX = Math.max(40, width - 68)

      // 1. Hitung Per-Bar Volume Delta & Cumulative Volume Delta (CVD)
      const deltas: number[] = new Array(candles.length).fill(0)
      const cvdArr: number[] = new Array(candles.length).fill(0)
      let runningCvd = 0
      let sumAbsDelta = 0

      for (let i = 0; i < candles.length; i++) {
        const c = candles[i]
        const vol = Number(c.volume) || 0
        let buyVol = 0
        let sellVol = 0

        if (c.taker_buy_volume && c.taker_buy_volume > 0 && c.taker_buy_volume <= vol) {
          buyVol = c.taker_buy_volume
          sellVol = Math.max(0, vol - c.taker_buy_volume)
        } else {
          const cRange = c.high - c.low
          const buyRatio =
            cRange > 0
              ? c.close >= c.open
                ? 0.5 + 0.5 * ((c.close - c.open) / cRange)
                : 0.5 * ((c.close - c.low) / cRange)
              : c.close >= c.open
                ? 1
                : 0
          buyVol = vol * buyRatio
          sellVol = vol * (1 - buyRatio)
        }

        const delta = buyVol - sellVol
        deltas[i] = delta
        runningCvd += delta
        cvdArr[i] = runningCvd
        sumAbsDelta += Math.abs(delta)
      }

      const avgAbsDelta = Math.max(1e-9, sumAbsDelta / candles.length)

      // 2. Whale Aggressor Delta Imbalance Markers pada Candle
      if (ofConfig.showDeltaImbalance) {
        const mult = ofConfig.deltaImbalanceMultiplier || 2.2
        const startScan = Math.max(0, candles.length - 120)
        ctx.save()
        for (let i = startScan; i < candles.length; i++) {
          const c = candles[i]
          const d = deltas[i]
          const absD = Math.abs(d)
          const vol = Math.max(1e-9, c.volume || 0)
          const domRatio = absD / vol

          if (absD >= avgAbsDelta * mult && domRatio >= 0.32) {
            const isBuyImb = d > 0
            const coord = resolveCoord(c.time, isBuyImb ? c.low : c.high)
            if (!coord || coord.x < 10 || coord.x > maxChartX - 10) continue

            ctx.fillStyle = isBuyImb ? (ofConfig.cvdBullColor || '#00c087') : (ofConfig.cvdBearColor || '#f6465d')
            ctx.beginPath()
            ctx.arc(coord.x, isBuyImb ? coord.y + 8 : coord.y - 8, 2.8, 0, Math.PI * 2)
            ctx.fill()
          }
        }
        ctx.restore()
      }

      // 3. Deteksi Otomatis CVD Divergence (Bullish Absorption & Bearish Exhaustion)
      if (ofConfig.showCvdDivergence && candles.length >= 30) {
        const lookbackStart = Math.max(3, candles.length - 110)
        const swingLows: { idx: number; time: number; price: number; cvd: number }[] = []
        const swingHighs: { idx: number; time: number; price: number; cvd: number }[] = []

        for (let i = lookbackStart; i < candles.length - 2; i++) {
          const c = candles[i]
          const isLowPivot =
            c.low <= candles[i - 1].low &&
            c.low <= candles[i - 2].low &&
            c.low <= candles[i - 3].low &&
            c.low <= candles[i + 1].low &&
            c.low <= candles[i + 2].low
          if (isLowPivot) {
            swingLows.push({ idx: i, time: c.time, price: c.low, cvd: cvdArr[i] })
          }

          const isHighPivot =
            c.high >= candles[i - 1].high &&
            c.high >= candles[i - 2].high &&
            c.high >= candles[i - 3].high &&
            c.high >= candles[i + 1].high &&
            c.high >= candles[i + 2].high
          if (isHighPivot) {
            swingHighs.push({ idx: i, time: c.time, price: c.high, cvd: cvdArr[i] })
          }
        }

        const drawDivergenceSignal = (
          p1Time: number,
          p1Price: number,
          p2Time: number,
          p2Price: number,
          isBull: boolean,
          label: string
        ) => {
          const c1 = resolveCoord(p1Time, p1Price)
          const c2 = resolveCoord(p2Time, p2Price)
          if (!c1 || !c2 || c2.x < 10 || c1.x > maxChartX) return

          const color = isBull ? (ofConfig.cvdBullColor || '#00c087') : (ofConfig.cvdBearColor || '#f6465d')
          ctx.save()
          ctx.beginPath()
          ctx.strokeStyle = color
          ctx.lineWidth = 2
          ctx.setLineDash([4, 2])
          ctx.moveTo(c1.x, isBull ? c1.y + 4 : c1.y - 4)
          ctx.lineTo(c2.x, isBull ? c2.y + 4 : c2.y - 4)
          ctx.stroke()
          ctx.setLineDash([])

          // Anchor dots
          ;[c1, c2].forEach((pt) => {
            ctx.fillStyle = color
            ctx.beginPath()
            ctx.arc(pt.x, isBull ? pt.y + 4 : pt.y - 4, 3, 0, Math.PI * 2)
            ctx.fill()
          })

          // Pill badge
          ctx.font = 'bold 9px Inter, monospace'
          const textW = ctx.measureText(label).width
          const padX = 5
          const pillW = textW + padX * 2
          const pillH = 14
          const midX = (c1.x + c2.x) / 2
          const pillX = Math.max(6, Math.min(maxChartX - pillW - 4, midX - pillW / 2))
          const pillY = isBull ? Math.max(c1.y, c2.y) + 8 : Math.min(c1.y, c2.y) - pillH - 8

          ctx.fillStyle = 'rgba(11, 15, 25, 0.92)'
          ctx.strokeStyle = color
          ctx.lineWidth = 1
          ctx.beginPath()
          if (typeof (ctx as any).roundRect === 'function') {
            ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 3)
          } else {
            ctx.rect(pillX, pillY, pillW, pillH)
          }
          ctx.fill()
          ctx.stroke()

          ctx.textAlign = 'left'
          ctx.fillStyle = color
          ctx.fillText(label, pillX + padX, pillY + 10)
          ctx.restore()
        }

        // Cek Bullish CVD Divergence terbaru (Harga Lower Low, CVD Higher Low)
        for (let k = swingLows.length - 1; k >= 1; k--) {
          const l2 = swingLows[k]
          const l1 = swingLows[k - 1]
          if (l2.idx - l1.idx >= 5 && l2.idx - l1.idx <= 55) {
            if (l2.price < l1.price * 0.9995 && l2.cvd > l1.cvd + avgAbsDelta * 0.8) {
              drawDivergenceSignal(l1.time, l1.price, l2.time, l2.price, true, 'CVD Bull Div (Absorption)')
              break
            }
          }
        }

        // Cek Bearish CVD Divergence terbaru (Harga Higher High, CVD Lower High)
        for (let k = swingHighs.length - 1; k >= 1; k--) {
          const h2 = swingHighs[k]
          const h1 = swingHighs[k - 1]
          if (h2.idx - h1.idx >= 5 && h2.idx - h1.idx <= 55) {
            if (h2.price > h1.price * 1.0005 && h2.cvd < h1.cvd - avgAbsDelta * 0.8) {
              drawDivergenceSignal(h1.time, h1.price, h2.time, h2.price, false, 'CVD Bear Div (Exhaustion)')
              break
            }
          }
        }
      }

      // 4. Bottom CVD Cumulative Curve & Per-Bar Delta Histogram Ribbon
      if (ofConfig.showCvdRibbon && height >= 220) {
        let fromIdx = Math.max(0, candles.length - 120)
        let toIdx = candles.length - 1
        try {
          const logicalRange = chart.timeScale().getVisibleLogicalRange()
          if (logicalRange) {
            fromIdx = Math.max(0, Math.floor(logicalRange.from))
            toIdx = Math.min(candles.length - 1, Math.ceil(logicalRange.to))
          }
        } catch {}

        if (toIdx - fromIdx >= 5) {
          const ribbonH = Math.max(42, Math.min(110, Math.round((height * (ofConfig.cvdRibbonHeightPct || 16)) / 100)))
          const ribbonBottom = height - 26
          const ribbonTop = ribbonBottom - ribbonH
          const ribbonMidY = ribbonTop + ribbonH / 2

          let minCvd = Infinity
          let maxCvd = -Infinity
          let maxBarAbsDelta = 1e-9
          for (let i = fromIdx; i <= toIdx; i++) {
            if (cvdArr[i] < minCvd) minCvd = cvdArr[i]
            if (cvdArr[i] > maxCvd) maxCvd = cvdArr[i]
            const ad = Math.abs(deltas[i])
            if (ad > maxBarAbsDelta) maxBarAbsDelta = ad
          }
          const cvdRange = Math.max(1e-9, maxCvd - minCvd)

          ctx.save()
          // Translucent Panel Backdrop
          ctx.fillStyle = 'rgba(11, 14, 20, 0.72)'
          ctx.fillRect(0, ribbonTop, maxChartX, ribbonH)
          ctx.strokeStyle = 'rgba(43, 53, 72, 0.65)'
          ctx.lineWidth = 1
          ctx.beginPath()
          ctx.moveTo(0, ribbonTop)
          ctx.lineTo(maxChartX, ribbonTop)
          ctx.stroke()

          // Zero baseline for per-bar Delta Histogram
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.18)'
          ctx.setLineDash([3, 3])
          ctx.beginPath()
          ctx.moveTo(0, ribbonMidY)
          ctx.lineTo(maxChartX, ribbonMidY)
          ctx.stroke()
          ctx.setLineDash([])

          // Per-Candle Delta Histogram Bars
          const approxBarW = Math.max(1.5, Math.min(7, (maxChartX / Math.max(10, toIdx - fromIdx + 1)) * 0.55))
          for (let i = fromIdx; i <= toIdx; i++) {
            const c = candles[i]
            const pt = resolveCoord(c.time, c.close)
            if (!pt || pt.x < 2 || pt.x > maxChartX - 2) continue

            const d = deltas[i]
            const barLen = (Math.abs(d) / maxBarAbsDelta) * (ribbonH * 0.42)
            ctx.fillStyle = d >= 0 ? (ofConfig.cvdBullColor || '#00c087') : (ofConfig.cvdBearColor || '#f6465d')
            ctx.globalAlpha = 0.52
            if (d >= 0) {
              ctx.fillRect(pt.x - approxBarW / 2, ribbonMidY - barLen, approxBarW, Math.max(1, barLen))
            } else {
              ctx.fillRect(pt.x - approxBarW / 2, ribbonMidY, approxBarW, Math.max(1, barLen))
            }
          }
          ctx.globalAlpha = 1.0

          // Smooth Cumulative Volume Delta (CVD) Curve Line
          ctx.beginPath()
          ctx.strokeStyle = ofConfig.cvdLineColor || '#38bdf8'
          ctx.lineWidth = 1.6
          let started = false
          for (let i = fromIdx; i <= toIdx; i++) {
            const c = candles[i]
            const pt = resolveCoord(c.time, c.close)
            if (!pt || pt.x < 0 || pt.x > maxChartX) continue

            const normCvd = (cvdArr[i] - minCvd) / cvdRange
            const yCvd = ribbonBottom - 5 - normCvd * (ribbonH - 12)
            if (!started) {
              ctx.moveTo(pt.x, yCvd)
              started = true
            } else {
              ctx.lineTo(pt.x, yCvd)
            }
          }
          if (started) ctx.stroke()

          // Header Badge inside CVD Ribbon
          const lastDelta = deltas[candles.length - 1] || 0
          const cvdSlopeBull = cvdArr[toIdx] >= cvdArr[Math.max(fromIdx, toIdx - 10)]
          const fmtDelta = (val: number) => {
            const a = Math.abs(val)
            const sign = val >= 0 ? '+' : '-'
            if (a >= 1_000_000) return `${sign}${(a / 1_000_000).toFixed(2)}M`
            if (a >= 1_000) return `${sign}${(a / 1_000).toFixed(1)}K`
            return `${sign}${a.toFixed(1)}`
          }

          const statusText = `CVD ORDERFLOW • Δ Bar: ${fmtDelta(lastDelta)} • Trend: ${cvdSlopeBull ? 'BUY ACCUMULATION' : 'SELL DISTRIBUTION'}`
          ctx.font = 'bold 9px Inter, monospace'
          ctx.fillStyle = cvdSlopeBull ? (ofConfig.cvdBullColor || '#00c087') : (ofConfig.cvdBearColor || '#f6465d')
          ctx.textAlign = 'left'
          ctx.fillText(statusText, 8, ribbonTop + 11)
          ctx.restore()
        }
      }
    }

    // 0.8. Anchored VWAP (AVWAP) with Institutional Standard Deviation Bands (±1σ, ±2σ)
    if (visibility.anchoredVwap && avwapResult && avwapResult.points.length > 1) {
      const pts = avwapResult.points
      const coordsAvwap: { x: number; y: number }[] = []
      const coordsU1: { x: number; y: number }[] = []
      const coordsU2: { x: number; y: number }[] = []
      const coordsL1: { x: number; y: number }[] = []
      const coordsL2: { x: number; y: number }[] = []

      for (let i = 0; i < pts.length; i++) {
        const pt = pts[i]
        const pM = resolveCoord(pt.time, pt.avwap)
        const pU1 = resolveCoord(pt.time, pt.upper1)
        const pU2 = resolveCoord(pt.time, pt.upper2)
        const pL1 = resolveCoord(pt.time, pt.lower1)
        const pL2 = resolveCoord(pt.time, pt.lower2)

        if (pM) coordsAvwap.push(pM)
        if (pU1) coordsU1.push(pU1)
        if (pU2) coordsU2.push(pU2)
        if (pL1) coordsL1.push(pL1)
        if (pL2) coordsL2.push(pL2)
      }

      if (coordsAvwap.length > 1) {
        ctx.save()

        // 1. Shaded Institutional Value Area Corridor (between +1σ and -1σ)
        if (coordsU1.length > 1 && coordsL1.length > 1) {
          ctx.beginPath()
          ctx.moveTo(coordsU1[0].x, coordsU1[0].y)
          for (let i = 1; i < coordsU1.length; i++) ctx.lineTo(coordsU1[i].x, coordsU1[i].y)
          for (let i = coordsL1.length - 1; i >= 0; i--) ctx.lineTo(coordsL1[i].x, coordsL1[i].y)
          ctx.closePath()
          ctx.fillStyle = 'rgba(56, 189, 248, 0.045)'
          ctx.fill()
        }

        // Helper to draw band lines
        const drawBandLine = (coords: { x: number; y: number }[], strokeColor: string, lineDash: number[], lineW: number, alpha: number) => {
          if (coords.length < 2) return
          ctx.beginPath()
          ctx.setLineDash(lineDash)
          ctx.lineWidth = lineW
          ctx.strokeStyle = strokeColor
          ctx.globalAlpha = alpha
          ctx.moveTo(coords[0].x, coords[0].y)
          for (let i = 1; i < coords.length; i++) ctx.lineTo(coords[i].x, coords[i].y)
          ctx.stroke()
        }

        // 2. Draw +2σ and -2σ Bands (Institutional Extreme / Reversal Targets)
        drawBandLine(coordsU2, '#f43f5e', [2, 2], 1.1, 0.65) // Upper Extreme (+2σ)
        drawBandLine(coordsL2, '#10b981', [2, 2], 1.1, 0.65) // Lower Extreme (-2σ)

        // 3. Draw +1σ and -1σ Bands (Value Area Boundaries)
        drawBandLine(coordsU1, '#38bdf8', [4, 4], 1.0, 0.55) // Upper 1σ
        drawBandLine(coordsL1, '#38bdf8', [4, 4], 1.0, 0.55) // Lower 1σ

        // 4. Main AVWAP Line (Thick Institutional Gold Line)
        drawBandLine(coordsAvwap, '#f59e0b', [], 2.0, 0.95)

        ctx.setLineDash([])

        // 5. Anchor Origin Badge at First Point
        const firstPt = coordsAvwap[0]
        if (firstPt.x >= 0 && firstPt.x <= width) {
          ctx.globalAlpha = 1.0
          ctx.fillStyle = '#f59e0b'
          ctx.beginPath()
          ctx.arc(firstPt.x, firstPt.y, 3.5, 0, Math.PI * 2)
          ctx.fill()

          ctx.font = 'bold 9px monospace'
          const anchorTxt = `⚓ ${avwapResult.anchorLabel}`
          const tW = ctx.measureText(anchorTxt).width
          ctx.fillStyle = 'rgba(15, 23, 42, 0.88)'
          ctx.fillRect(firstPt.x + 6, firstPt.y - 12, tW + 8, 15)
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1
          ctx.strokeRect(firstPt.x + 6, firstPt.y - 12, tW + 8, 15)
          ctx.fillStyle = '#fef08a'
          ctx.fillText(anchorTxt, firstPt.x + 10, firstPt.y - 1)
        }

        // 6. Rightmost AVWAP Level Badge on Price Scale Margin
        const lastPt = coordsAvwap[coordsAvwap.length - 1]
        if (lastPt && avwapResult.latestAvwap) {
          ctx.globalAlpha = 1.0
          const badgeX = Math.min(width - 80, Math.max(10, lastPt.x - 30))
          const badgeY = Math.max(16, Math.min(height - 16, lastPt.y))
          const txt = `AVWAP $${formatPrice(avwapResult.latestAvwap)}`
          ctx.font = 'bold 9px monospace'
          const txtW = ctx.measureText(txt).width
          ctx.fillStyle = 'rgba(15, 23, 42, 0.92)'
          ctx.fillRect(badgeX, badgeY - 8, txtW + 10, 16)
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1
          ctx.strokeRect(badgeX, badgeY - 8, txtW + 10, 16)
          ctx.fillStyle = '#f59e0b'
          ctx.fillText(txt, badgeX + 5, badgeY + 4)
        }

        ctx.restore()
      }
    }

    // 0.9. Institutional Delta Absorption & Exhaustion Markers
    if (visibility.deltaAbsorption && deltaAbsorptionMarkers.length > 0) {
      ctx.save()
      deltaAbsorptionMarkers.forEach((m) => {
        const pt = resolveCoord(m.time, m.price)
        if (!pt || pt.x < -30 || pt.x > width + 30) return

        ctx.globalAlpha = 0.95
        ctx.font = 'bold 8.5px monospace'

        if (m.type === 'ABSORB_BUY') {
          // Bullish Absorption (Placed just below low wick)
          const y = Math.min(height - 14, pt.y + 12)
          const badgeW = 78
          const badgeH = 14
          const badgeX = pt.x - badgeW / 2

          // Glowing diamond at candle tip
          ctx.fillStyle = '#10b981'
          ctx.beginPath()
          ctx.moveTo(pt.x, pt.y + 2)
          ctx.lineTo(pt.x + 4, pt.y + 6)
          ctx.lineTo(pt.x, pt.y + 10)
          ctx.lineTo(pt.x - 4, pt.y + 6)
          ctx.closePath()
          ctx.fill()

          // Pill Badge
          ctx.fillStyle = 'rgba(6, 78, 59, 0.92)'
          ctx.fillRect(badgeX, y, badgeW, badgeH)
          ctx.strokeStyle = '#10b981'
          ctx.lineWidth = 1
          ctx.strokeRect(badgeX, y, badgeW, badgeH)
          ctx.fillStyle = '#6ee7b7'
          ctx.fillText(`🛡️ ABSORB BUY`, badgeX + 4, y + 10)
        } else if (m.type === 'ABSORB_SELL') {
          // Bearish Absorption (Placed just above high wick)
          const y = Math.max(12, pt.y - 24)
          const badgeW = 82
          const badgeH = 14
          const badgeX = pt.x - badgeW / 2

          // Glowing diamond at candle tip
          ctx.fillStyle = '#f43f5e'
          ctx.beginPath()
          ctx.moveTo(pt.x, pt.y - 2)
          ctx.lineTo(pt.x + 4, pt.y - 6)
          ctx.lineTo(pt.x, pt.y - 10)
          ctx.lineTo(pt.x - 4, pt.y - 6)
          ctx.closePath()
          ctx.fill()

          // Pill Badge
          ctx.fillStyle = 'rgba(136, 19, 55, 0.92)'
          ctx.fillRect(badgeX, y, badgeW, badgeH)
          ctx.strokeStyle = '#f43f5e'
          ctx.lineWidth = 1
          ctx.strokeRect(badgeX, y, badgeW, badgeH)
          ctx.fillStyle = '#fda4af'
          ctx.fillText(`🛡️ ABSORB SELL`, badgeX + 4, y + 10)
        } else if (m.type === 'EXHAUSTION_HIGH') {
          const y = Math.max(12, pt.y - 18)
          ctx.fillStyle = 'rgba(15, 23, 42, 0.88)'
          ctx.fillRect(pt.x - 38, y, 76, 13)
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1
          ctx.strokeRect(pt.x - 38, y, 76, 13)
          ctx.fillStyle = '#fcd34d'
          ctx.fillText(`⚠️ EXHAUSTION`, pt.x - 34, y + 9.5)
        } else if (m.type === 'EXHAUSTION_LOW') {
          const y = Math.min(height - 12, pt.y + 10)
          ctx.fillStyle = 'rgba(15, 23, 42, 0.88)'
          ctx.fillRect(pt.x - 38, y, 76, 13)
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1
          ctx.strokeRect(pt.x - 38, y, 76, 13)
          ctx.fillStyle = '#fcd34d'
          ctx.fillText(`⚠️ EXHAUSTION`, pt.x - 34, y + 9.5)
        }
      })
      ctx.restore()
    }

    // 0.10. ICT Judas Swing / Institutional Fakeout Detector (Compact & Anti-Overlap)
    if (visibility.judasSwing && judasSwingEvents.length > 0) {
      ctx.save()
      const maxChartX = Math.max(40, width - 68)
      const drawnJudasRects: { x: number; y: number; w: number; h: number }[] = []

      judasSwingEvents.forEach((ev) => {
        const pTrap = resolveCoord(ev.trapTime, ev.sweepPrice)
        const pConfirm = resolveCoord(ev.confirmTime, ev.reclaimPrice)
        if (!pTrap || pTrap.x < 6 || pTrap.x > maxChartX - 6) return

        const isBearTrap = ev.trapType === 'BEAR_TRAP'
        const color = isBearTrap ? '#10b981' : '#f43f5e'
        const bgColor = isBearTrap ? 'rgba(6, 78, 59, 0.92)' : 'rgba(136, 19, 55, 0.92)'

        // 1. Short, clean dashed horizontal sweep tick
        ctx.beginPath()
        ctx.setLineDash([2, 2])
        ctx.strokeStyle = color
        ctx.lineWidth = 1.1
        ctx.globalAlpha = 0.75
        const lineX2 = pConfirm ? Math.min(pConfirm.x + 10, pTrap.x + 26) : pTrap.x + 22
        ctx.moveTo(Math.max(4, pTrap.x - 10), pTrap.y)
        ctx.lineTo(Math.min(maxChartX, lineX2), pTrap.y)
        ctx.stroke()
        ctx.setLineDash([])

        // 2. Small anchor dot at sweep tip
        ctx.globalAlpha = 0.95
        ctx.fillStyle = color
        ctx.beginPath()
        ctx.arc(pTrap.x, pTrap.y, 2.5, 0, Math.PI * 2)
        ctx.fill()

        // 3. Compact Non-Overlapping Trap Pill Badge
        ctx.globalAlpha = 1.0
        ctx.font = 'bold 8.5px Inter, monospace'
        const badgeTxt = isBearTrap ? '⚡ JUDAS ↑' : '⚡ JUDAS ↓'
        const badgeW = Math.ceil(ctx.measureText(badgeTxt).width + 10)
        const badgeH = 14
        const badgeX = Math.max(6, Math.min(maxChartX - badgeW - 4, Math.round(pTrap.x - badgeW / 2)))
        let badgeY = isBearTrap ? Math.min(height - 22, pTrap.y + 8) : Math.max(12, pTrap.y - badgeH - 8)

        // Anti-collision check against previously drawn Judas badges
        const overlaps = (rx: number, ry: number) =>
          drawnJudasRects.some(
            (r) =>
              rx < r.x + r.w + 6 &&
              rx + badgeW + 6 > r.x &&
              ry < r.y + r.h + 4 &&
              ry + badgeH + 4 > r.y
          )

        if (overlaps(badgeX, badgeY)) {
          const shiftedY = isBearTrap ? badgeY + badgeH + 4 : badgeY - badgeH - 4
          if (shiftedY >= 10 && shiftedY <= height - 22 && !overlaps(badgeX, shiftedY)) {
            badgeY = shiftedY
          } else {
            // Skip overlapping duplicate badge in tight cluster to keep chart clean
            return
          }
        }

        drawnJudasRects.push({ x: badgeX, y: badgeY, w: badgeW, h: badgeH })

        ctx.fillStyle = bgColor
        ctx.strokeStyle = color
        ctx.lineWidth = 1
        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(badgeX, badgeY, badgeW, badgeH, 3)
        } else {
          ctx.rect(badgeX, badgeY, badgeW, badgeH)
        }
        ctx.fill()
        ctx.stroke()

        ctx.textAlign = 'left'
        ctx.fillStyle = isBearTrap ? '#a7f3d0' : '#fecdd3'
        ctx.fillText(badgeTxt, badgeX + 5, badgeY + 10)
      })
      ctx.restore()
    }

    // 0.10a. Candle Net-Delta & Imbalance Strip (Footprint X-Ray — Jeroan per Candle)
    if ((visibility.candleDeltaStrip ?? true) && candles.length >= 2) {
      const logicalRange = chart.timeScale().getVisibleLogicalRange()
      const startIdx = logicalRange ? Math.max(0, Math.floor(logicalRange.from) - 1) : Math.max(0, candles.length - 80)
      const endIdx = logicalRange ? Math.min(candles.length - 1, Math.ceil(logicalRange.to) + 1) : candles.length - 1

      const scaleW = chart.priceScale('right')?.width() || 65
      const maxChartX = Math.max(40, width - scaleW)

      let barSpacing = 12
      if (endIdx > startIdx) {
        const pA = resolveCoord(candles[endIdx].time, candles[endIdx].close)
        const pB = resolveCoord(candles[endIdx - 1].time, candles[endIdx - 1].close)
        if (pA && pB) {
          barSpacing = Math.max(2, Math.abs(pA.x - pB.x))
        }
      }

      interface VisibleDeltaBar {
        idx: number
        x: number
        yLow: number | null
        netDeltaUsd: number
        buyPct: number
        isBullCandle: boolean
        isHiddenAbsorption: boolean
        isLive: boolean
      }

      const visibleBars: VisibleDeltaBar[] = []
      let maxAbsDelta = 1

      for (let i = startIdx; i <= endIdx; i++) {
        const c = candles[i]
        const pLow = resolveCoord(c.time, c.low)
        if (!pLow || pLow.x < -20 || pLow.x > maxChartX + 10) continue

        const vol = c.volume || 0
        const hasTaker = typeof c.taker_buy_volume === 'number' && c.taker_buy_volume >= 0 && c.taker_buy_volume <= vol
        const buyVol = hasTaker ? c.taker_buy_volume : (c.close >= c.open ? vol * 0.55 : vol * 0.45)
        const sellVol = Math.max(0, vol - buyVol)
        const netDeltaUsd = (buyVol - sellVol) * (c.close || 1)
        const buyPct = vol > 0 ? (buyVol / vol) * 100 : 50
        const isBullCandle = c.close >= c.open
        const isHiddenAbsorption =
          (isBullCandle && netDeltaUsd < 0 && (100 - buyPct) >= 54) ||
          (!isBullCandle && netDeltaUsd > 0 && buyPct >= 54)

        if (Math.abs(netDeltaUsd) > maxAbsDelta) {
          maxAbsDelta = Math.abs(netDeltaUsd)
        }

        visibleBars.push({
          idx: i,
          x: pLow.x,
          yLow: pLow.y,
          netDeltaUsd,
          buyPct,
          isBullCandle,
          isHiddenAbsorption,
          isLive: i === candles.length - 1
        })
      }

      if (visibleBars.length > 0 && maxAbsDelta > 0) {
        // Gunakan 88th-percentile + square-root scaling agar 1 candle spike tidak membuat candle lain gepeng
        const sortedAbs = visibleBars.map((b) => Math.abs(b.netDeltaUsd)).sort((a, b) => a - b)
        const p88Idx = Math.min(sortedAbs.length - 1, Math.floor(sortedAbs.length * 0.88))
        const scaleRef = Math.max(1, sortedAbs[p88Idx] || maxAbsDelta)

        const stripMaxH = 30
        const stripCenterY = height - 60
        const barW = Math.max(3, Math.min(20, barSpacing * 0.78))

        ctx.save()

        // Latar halus strip agar batang volume Net Delta lebih kontras dan mudah dibaca
        ctx.fillStyle = 'rgba(11, 14, 20, 0.45)'
        ctx.fillRect(0, stripCenterY - stripMaxH - 2, maxChartX, stripMaxH * 2 + 4)

        // Garis tengah 0 Net Delta Strip
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)'
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.moveTo(0, stripCenterY)
        ctx.lineTo(maxChartX, stripCenterY)
        ctx.stroke()

        // Gambar histogram Net Delta yang jelas & tebal
        for (let j = 0; j < visibleBars.length; j++) {
          const vb = visibleBars[j]
          const ratio = Math.min(1, Math.abs(vb.netDeltaUsd) / scaleRef)
          const normH = Math.max(4, Math.sqrt(ratio) * stripMaxH)
          const isPos = vb.netDeltaUsd >= 0

          const rectY = isPos ? stripCenterY - normH : stripCenterY
          ctx.fillStyle = isPos
            ? (vb.isHiddenAbsorption ? 'rgba(52, 211, 153, 0.96)' : 'rgba(16, 185, 129, 0.84)')
            : (vb.isHiddenAbsorption ? 'rgba(251, 113, 133, 0.96)' : 'rgba(244, 63, 94, 0.84)')
          ctx.fillRect(vb.x - barW / 2, rectY, barW, normH)

          // Garis aksen terang di ujung batang agar terlihat tajam
          ctx.fillStyle = isPos ? '#6ee7b7' : '#fda4af'
          ctx.fillRect(vb.x - barW / 2, isPos ? rectY : rectY + normH - 1.5, barW, 1.5)

          if (vb.isHiddenAbsorption) {
            ctx.strokeStyle = '#facc15'
            ctx.lineWidth = 1.2
            ctx.strokeRect(vb.x - barW / 2, rectY, barW, normH)
          }

          // Tampilkan angka Net Delta ($) menempel di bawah candle saat zoomed-in
          const showTextLabel = barSpacing >= 28 || (vb.idx >= candles.length - 12 && barSpacing >= 18)
          if (showTextLabel && vb.yLow !== null) {
            const deltaLabel = `${vb.isHiddenAbsorption ? '⚡' : ''}${formatCompactDeltaUsd(vb.netDeltaUsd)}`
            ctx.font = vb.isHiddenAbsorption ? 'bold 8.5px "JetBrains Mono", monospace' : 'bold 8px "JetBrains Mono", monospace'
            const tw = ctx.measureText(deltaLabel).width
            const pillW = tw + 6
            const pillH = 12
            const pillX = Math.max(2, Math.min(maxChartX - pillW - 2, vb.x - pillW / 2))
            const pillY = Math.min(stripCenterY - stripMaxH - pillH - 4, vb.yLow + 6)

            if (pillY >= 14) {
              ctx.fillStyle = 'rgba(11, 14, 20, 0.88)'
              ctx.strokeStyle = vb.isHiddenAbsorption
                ? '#facc15'
                : (isPos ? 'rgba(16, 185, 129, 0.55)' : 'rgba(244, 63, 94, 0.55)')
              ctx.lineWidth = 0.9
              ctx.beginPath()
              if (typeof (ctx as any).roundRect === 'function') {
                ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 2.5)
              } else {
                ctx.rect(pillX, pillY, pillW, pillH)
              }
              ctx.fill()
              ctx.stroke()

              ctx.fillStyle = isPos ? '#34d399' : '#fb7185'
              ctx.textAlign = 'center'
              ctx.textBaseline = 'middle'
              ctx.fillText(deltaLabel, pillX + pillW / 2, pillY + pillH / 2 + 0.5)
            }
          }
        }

        // Badge Ringkasan Live Candle Terakhir (selalu terlihat rapi di kiri bawah di atas strip)
        const liveBar = visibleBars[visibleBars.length - 1]
        if (liveBar && liveBar.isLive) {
          const isPos = liveBar.netDeltaUsd >= 0
          const domPct = isPos ? liveBar.buyPct : (100 - liveBar.buyPct)
          const domSide = isPos ? 'Buy' : 'Sell'
          const absTag = liveBar.isHiddenAbsorption ? ' • ⚡ABSORPTION' : ''
          const liveTxt = `🔬 Candle Live: Δ ${formatCompactDeltaUsd(liveBar.netDeltaUsd)} (${domPct.toFixed(0)}% ${domSide})${absTag}`

          ctx.font = 'bold 9.5px "JetBrains Mono", monospace'
          const tw = ctx.measureText(liveTxt).width
          const bx = 12
          const by = stripCenterY - stripMaxH - 22
          const bw = tw + 14
          const bh = 17

          if (by > 20) {
            ctx.fillStyle = 'rgba(11, 15, 25, 0.92)'
            ctx.strokeStyle = liveBar.isHiddenAbsorption
              ? '#facc15'
              : (isPos ? 'rgba(16, 185, 129, 0.65)' : 'rgba(244, 63, 94, 0.65)')
            ctx.lineWidth = 1
            ctx.beginPath()
            if (typeof (ctx as any).roundRect === 'function') {
              ;(ctx as any).roundRect(bx, by, bw, bh, 4)
            } else {
              ctx.rect(bx, by, bw, bh)
            }
            ctx.fill()
            ctx.stroke()

            ctx.fillStyle = liveBar.isHiddenAbsorption ? '#fde047' : (isPos ? '#34d399' : '#fb7185')
            ctx.textAlign = 'left'
            ctx.textBaseline = 'middle'
            ctx.fillText(liveTxt, bx + 7, by + bh / 2)
          }
        }

        ctx.restore()
      }
    }

    // 0.10b. Apex Smart Multi-Divergence Radar (RSI + MACD + CVD Validated)
    if (visibility.smartDivergence && smartDivergenceSignals.length > 0) {
      ctx.save()
      const maxChartX = Math.max(40, width - 68)
      const drawnPillRects: { x: number; y: number; w: number; h: number }[] = []

      smartDivergenceSignals.forEach((sig) => {
        const pStart = resolveCoord(sig.startTime, sig.startPrice)
        const pEnd = resolveCoord(sig.endTime, sig.endPrice)
        if (!pStart || !pEnd) return
        if (Math.max(pStart.x, pEnd.x) < -20 || Math.min(pStart.x, pEnd.x) > width + 20) return

        const isBull = sig.direction === 'BULLISH'
        const lineColor = isBull ? '#10b981' : '#f43f5e'
        const glowColor = isBull ? 'rgba(16, 185, 129, 0.32)' : 'rgba(244, 63, 94, 0.32)'
        const pillBg = isBull ? 'rgba(6, 54, 42, 0.94)' : 'rgba(76, 10, 26, 0.94)'
        const titleColor = isBull ? '#34d399' : '#fb7185'
        const subColor = isBull ? '#d1fae5' : '#ffe4e6'
        const offsetY = isBull ? 5 : -5

        const x1 = pStart.x
        const y1 = pStart.y + offsetY
        const x2 = pEnd.x
        const y2 = pEnd.y + offsetY

        // 1. Subtle outer glow for divergence line
        ctx.beginPath()
        ctx.strokeStyle = glowColor
        ctx.lineWidth = 4.5
        ctx.moveTo(x1, y1)
        ctx.lineTo(x2, y2)
        ctx.stroke()

        // 2. Crisp dashed divergence trendline
        ctx.beginPath()
        ctx.setLineDash([5, 3])
        ctx.strokeStyle = lineColor
        ctx.lineWidth = 1.8
        ctx.globalAlpha = 0.95
        ctx.moveTo(x1, y1)
        ctx.lineTo(x2, y2)
        ctx.stroke()
        ctx.setLineDash([])

        // 3. Glowing anchor dots at both swing pivots
        ;[
          { x: x1, y: y1 },
          { x: x2, y: y2 }
        ].forEach((pt) => {
          if (pt.x < -10 || pt.x > maxChartX + 10) return
          ctx.beginPath()
          ctx.arc(pt.x, pt.y, 4.5, 0, Math.PI * 2)
          ctx.fillStyle = glowColor
          ctx.fill()

          ctx.beginPath()
          ctx.arc(pt.x, pt.y, 2.8, 0, Math.PI * 2)
          ctx.fillStyle = lineColor
          ctx.fill()
        })

        // 4. Micro Invalidation SL Tick right at p2
        const ySl = series.priceToCoordinate(sig.stopLossPrice)
        if (ySl !== null && x2 >= 0 && x2 <= maxChartX) {
          ctx.beginPath()
          ctx.setLineDash([2, 2])
          ctx.strokeStyle = isBull ? 'rgba(16, 185, 129, 0.55)' : 'rgba(244, 63, 94, 0.55)'
          ctx.lineWidth = 1
          ctx.moveTo(Math.max(4, x2 - 18), ySl)
          ctx.lineTo(Math.min(maxChartX, x2 + 28), ySl)
          ctx.stroke()
          ctx.setLineDash([])
        }

        // 5. Minimalist Validated Badge Pill (Anti-Clutter & Anti-Overlap)
        if (x2 >= -10 && x2 <= maxChartX + 10) {
          const stars = sig.grade === 'A' ? '⭐⭐⭐' : '⭐⭐'
          const metricsTxt = sig.confirmingMetrics.join('+')
          const titleTxt = `${isBull ? '🟢 BULL DIV' : '🔴 BEAR DIV'} [${metricsTxt}] • Grade ${sig.grade} ${stars}`
          const reasonTxt = `Valid: ${sig.reasons.join(' + ')} | SL: $${formatPrice(sig.stopLossPrice)}`

          ctx.font = 'bold 9.5px monospace'
          const w1 = ctx.measureText(titleTxt).width
          ctx.font = '8.5px monospace'
          const w2 = ctx.measureText(reasonTxt).width

          const pillW = Math.max(w1, w2) + 14
          const pillH = 29
          const pillX = Math.max(8, Math.min(maxChartX - pillW - 6, x2 - pillW / 2))
          let pillY = isBull
            ? Math.min(height - pillH - 20, y2 + 12)
            : Math.max(8, y2 - pillH - 12)

          // Prevent collision between Bull & Bear pills if both exist nearby
          for (const prevRect of drawnPillRects) {
            const horizOverlap = pillX < prevRect.x + prevRect.w + 6 && pillX + pillW + 6 > prevRect.x
            const vertOverlap = pillY < prevRect.y + prevRect.h + 6 && pillY + pillH + 6 > prevRect.y
            if (horizOverlap && vertOverlap) {
              pillY = isBull
                ? Math.min(height - pillH - 10, prevRect.y + prevRect.h + 6)
                : Math.max(6, prevRect.y - pillH - 6)
            }
          }
          drawnPillRects.push({ x: pillX, y: pillY, w: pillW, h: pillH })

          // Guide stem from pivot dot to pill edge
          const pillCenterX = Math.max(pillX + 6, Math.min(pillX + pillW - 6, x2))
          const pillEdgeY = isBull ? pillY : pillY + pillH
          ctx.beginPath()
          ctx.setLineDash([2, 2])
          ctx.strokeStyle = lineColor
          ctx.lineWidth = 1
          ctx.globalAlpha = 0.7
          ctx.moveTo(x2, y2)
          ctx.lineTo(pillCenterX, pillEdgeY)
          ctx.stroke()
          ctx.setLineDash([])
          ctx.globalAlpha = 1.0

          // Rounded Pill Box
          ctx.fillStyle = pillBg
          ctx.strokeStyle = lineColor
          ctx.lineWidth = 1.2
          ctx.beginPath()
          if (typeof (ctx as any).roundRect === 'function') {
            ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 4)
          } else {
            ctx.rect(pillX, pillY, pillW, pillH)
          }
          ctx.fill()
          ctx.stroke()

          // Text Line 1 (Title + Metrics + Grade)
          ctx.font = 'bold 9.5px monospace'
          ctx.fillStyle = titleColor
          ctx.fillText(titleTxt, pillX + 7, pillY + 12)

          // Text Line 2 (Validation reasons + SL)
          ctx.font = '8.5px monospace'
          ctx.fillStyle = subColor
          ctx.fillText(reasonTxt, pillX + 7, pillY + 23.5)
        }
      })

      ctx.restore()
    }

    const occupiedRightBadges: { x: number; y: number; w: number; h: number }[] = []

    // 0.11. Market X-Ray: Big Data Stop Loss Pools & Whale Fortress Walls (With Collision Resolver)
    if (visibility.marketXray && xrayData) {
      ctx.save()
      const maxChartX = Math.max(40, width - 68)

      // Structure to register labels for collision relaxation
      interface XrayLabelItem {
        id: string
        actualY: number
        placedY: number
        height: number
        width: number
        tagX: number
        font: string
        text: string
        bg: string
        border: string
        textCol: string
        lineWidth: number
        connectorColor: string
      }
      const labelItems: XrayLabelItem[] = []

      // 1. Short Stop Loss Squeeze Corridor (Magnet di Atas Harga Saat Ini)
      const shortSl = xrayData.stop_loss_pools?.short_sl_magnet
      if (shortSl && shortSl.price > 0) {
        const yShort = series.priceToCoordinate(shortSl.price)
        if (yShort !== null && yShort >= -20 && yShort <= height + 20) {
          // Corridor glowing background
          ctx.fillStyle = 'rgba(244, 63, 94, 0.08)'
          ctx.fillRect(0, yShort - 8, maxChartX, 16)

          // Magnetic dashed line
          ctx.beginPath()
          ctx.setLineDash([6, 3])
          ctx.strokeStyle = '#f43f5e'
          ctx.lineWidth = 1.4
          ctx.globalAlpha = 0.85
          ctx.moveTo(0, yShort)
          ctx.lineTo(maxChartX, yShort)
          ctx.stroke()
          ctx.setLineDash([])

          // Register Badge
          ctx.font = 'bold 9.5px monospace'
          const isHunting = xrayData.telemetry?.intent === 'HUNTING_SHORT_SL'
          const tagTxt = `🧲 SHORT SL MAGNET: $${shortSl.price.toLocaleString()} | ~$${(shortSl.est_usd / 1e6).toFixed(1)}M (${shortSl.distance_pct > 0 ? '+' : ''}${shortSl.distance_pct}%)${isHunting ? ' 🔥 [SQUEEZE TARGET]' : ''}`
          const tagW = ctx.measureText(tagTxt).width + 14
          const tagH = 17
          labelItems.push({
            id: 'short_sl',
            actualY: yShort,
            placedY: yShort - 8.5,
            height: tagH,
            width: tagW,
            tagX: Math.max(10, maxChartX - tagW - 8),
            font: 'bold 9.5px monospace',
            text: tagTxt,
            bg: isHunting ? 'rgba(159, 18, 57, 0.95)' : 'rgba(30, 9, 15, 0.92)',
            border: isHunting ? '#fb7185' : '#f43f5e',
            textCol: '#ffe4e6',
            lineWidth: 1.2,
            connectorColor: '#f43f5e',
          })
        }
      }

      // 2. Long Stop Loss Cascade Corridor (Magnet di Bawah Harga Saat Ini)
      const longSl = xrayData.stop_loss_pools?.long_sl_cascade
      if (longSl && longSl.price > 0) {
        const yLong = series.priceToCoordinate(longSl.price)
        if (yLong !== null && yLong >= -20 && yLong <= height + 20) {
          // Corridor glowing background
          ctx.fillStyle = 'rgba(16, 185, 129, 0.08)'
          ctx.fillRect(0, yLong - 8, maxChartX, 16)

          // Magnetic dashed line
          ctx.beginPath()
          ctx.setLineDash([6, 3])
          ctx.strokeStyle = '#10b981'
          ctx.lineWidth = 1.4
          ctx.globalAlpha = 0.85
          ctx.moveTo(0, yLong)
          ctx.lineTo(maxChartX, yLong)
          ctx.stroke()
          ctx.setLineDash([])

          // Register Badge
          ctx.font = 'bold 9.5px monospace'
          const isHunting = xrayData.telemetry?.intent === 'HUNTING_LONG_SL'
          const tagTxt = `🧲 LONG SL CASCADE: $${longSl.price.toLocaleString()} | ~$${(longSl.est_usd / 1e6).toFixed(1)}M (${longSl.distance_pct > 0 ? '+' : ''}${longSl.distance_pct}%)${isHunting ? ' 🩸 [FLUSH TARGET]' : ''}`
          const tagW = ctx.measureText(tagTxt).width + 14
          const tagH = 17
          labelItems.push({
            id: 'long_sl',
            actualY: yLong,
            placedY: yLong - 8.5,
            height: tagH,
            width: tagW,
            tagX: Math.max(10, maxChartX - tagW - 8),
            font: 'bold 9.5px monospace',
            text: tagTxt,
            bg: isHunting ? 'rgba(6, 78, 59, 0.95)' : 'rgba(6, 44, 30, 0.92)',
            border: isHunting ? '#34d399' : '#10b981',
            textCol: '#d1fae5',
            lineWidth: 1.2,
            connectorColor: '#10b981',
          })
        }
      }

      // 3. Whale Fortress Walls (Dinding Beli & Jual Paus Terbesar >= $50k)
      const bidWall = xrayData.whale_fortress?.top_bid_wall
      if (bidWall && bidWall.price > 0 && bidWall.usd_value > 0) {
        const yBid = series.priceToCoordinate(bidWall.price)
        if (yBid !== null && yBid >= -20 && yBid <= height + 20) {
          ctx.beginPath()
          ctx.setLineDash([2, 4])
          ctx.strokeStyle = '#06b6d4'
          ctx.lineWidth = 1.2
          ctx.globalAlpha = 0.8
          ctx.moveTo(0, yBid)
          ctx.lineTo(maxChartX, yBid)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.font = 'bold 9px monospace'
          const bidBadge = bidWall.wall_badge ? ` [${bidWall.wall_badge}]` : ''
          const wallTxt = `🐋 WHALE BID WALL: $${bidWall.price.toLocaleString()} ($${(bidWall.usd_value / 1e6).toFixed(1)}M)${bidBadge}`
          const wallW = ctx.measureText(wallTxt).width + 10
          const wallH = 15
          const isBidSpoof = bidWall.wall_status === 'SPOOF'
          labelItems.push({
            id: 'bid_wall',
            actualY: yBid,
            placedY: yBid - 7.5,
            height: wallH,
            width: wallW,
            tagX: Math.max(10, maxChartX - wallW - 8),
            font: 'bold 9px monospace',
            text: wallTxt,
            bg: isBidSpoof ? 'rgba(59, 7, 100, 0.88)' : 'rgba(8, 47, 73, 0.92)',
            border: isBidSpoof ? '#c084fc' : '#06b6d4',
            textCol: isBidSpoof ? '#e9d5ff' : '#bae6fd',
            lineWidth: 1.0,
            connectorColor: isBidSpoof ? '#c084fc' : '#06b6d4',
          })
        }
      }

      const askWall = xrayData.whale_fortress?.top_ask_wall
      if (askWall && askWall.price > 0 && askWall.usd_value > 0) {
        const yAsk = series.priceToCoordinate(askWall.price)
        if (yAsk !== null && yAsk >= -20 && yAsk <= height + 20) {
          ctx.beginPath()
          ctx.setLineDash([2, 4])
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1.2
          ctx.globalAlpha = 0.8
          ctx.moveTo(0, yAsk)
          ctx.lineTo(maxChartX, yAsk)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.font = 'bold 9px monospace'
          const askBadge = askWall.wall_badge ? ` [${askWall.wall_badge}]` : ''
          const wallTxt = `🐋 WHALE ASK WALL: $${askWall.price.toLocaleString()} ($${(askWall.usd_value / 1e6).toFixed(1)}M)${askBadge}`
          const wallW = ctx.measureText(wallTxt).width + 10
          const wallH = 15
          const isAskSpoof = askWall.wall_status === 'SPOOF'
          labelItems.push({
            id: 'ask_wall',
            actualY: yAsk,
            placedY: yAsk - 7.5,
            height: wallH,
            width: wallW,
            tagX: Math.max(10, maxChartX - wallW - 8),
            font: 'bold 9px monospace',
            text: wallTxt,
            bg: isAskSpoof ? 'rgba(59, 7, 100, 0.88)' : 'rgba(69, 26, 3, 0.92)',
            border: isAskSpoof ? '#c084fc' : '#f59e0b',
            textCol: isAskSpoof ? '#e9d5ff' : '#fde68a',
            lineWidth: 1.0,
            connectorColor: isAskSpoof ? '#c084fc' : '#f59e0b',
          })
        }
      }

      // 4. Rata-Rata Limit Order Paus & Ritel (Whale & Retail Average Limit Orders)
      const avgLimits = xrayData.average_limit_orders
      if (avgLimits) {
        // 4a. Whale Avg Long (Bid) Line
        const wLong = avgLimits.whale_avg_long
        if (wLong && wLong.price > 0) {
          const yWLong = series.priceToCoordinate(wLong.price)
          if (yWLong !== null && yWLong >= -20 && yWLong <= height + 20) {
            ctx.beginPath()
            ctx.setLineDash([8, 4])
            ctx.strokeStyle = '#06b6d4'
            ctx.lineWidth = 1.4
            ctx.globalAlpha = 0.85
            ctx.moveTo(0, yWLong)
            ctx.lineTo(maxChartX, yWLong)
            ctx.stroke()
            ctx.setLineDash([])

            ctx.font = 'bold 9px monospace'
            const tagTxt = `🐋 WHALE AVG LONG: $${wLong.price.toLocaleString()} | ~$${(wLong.usd_value / 1e6).toFixed(1)}M (${wLong.distance_pct}%)`
            const tagW = ctx.measureText(tagTxt).width + 10
            const tagH = 15
            labelItems.push({
              id: 'whale_avg_long',
              actualY: yWLong,
              placedY: yWLong - 7.5,
              height: tagH,
              width: tagW,
              tagX: Math.max(10, maxChartX - tagW - 8),
              font: 'bold 9px monospace',
              text: tagTxt,
              bg: 'rgba(8, 47, 73, 0.92)',
              border: '#06b6d4',
              textCol: '#bae6fd',
              lineWidth: 1.0,
              connectorColor: '#06b6d4',
            })
          }
        }

        // 4b. Whale Avg Short (Ask) Line
        const wShort = avgLimits.whale_avg_short
        if (wShort && wShort.price > 0) {
          const yWShort = series.priceToCoordinate(wShort.price)
          if (yWShort !== null && yWShort >= -20 && yWShort <= height + 20) {
            ctx.beginPath()
            ctx.setLineDash([8, 4])
            ctx.strokeStyle = '#f59e0b'
            ctx.lineWidth = 1.4
            ctx.globalAlpha = 0.85
            ctx.moveTo(0, yWShort)
            ctx.lineTo(maxChartX, yWShort)
            ctx.stroke()
            ctx.setLineDash([])

            ctx.font = 'bold 9px monospace'
            const tagTxt = `🐋 WHALE AVG SHORT: $${wShort.price.toLocaleString()} | ~$${(wShort.usd_value / 1e6).toFixed(1)}M (+${wShort.distance_pct}%)`
            const tagW = ctx.measureText(tagTxt).width + 10
            const tagH = 15
            labelItems.push({
              id: 'whale_avg_short',
              actualY: yWShort,
              placedY: yWShort - 7.5,
              height: tagH,
              width: tagW,
              tagX: Math.max(10, maxChartX - tagW - 8),
              font: 'bold 9px monospace',
              text: tagTxt,
              bg: 'rgba(69, 26, 3, 0.92)',
              border: '#f59e0b',
              textCol: '#fde68a',
              lineWidth: 1.0,
              connectorColor: '#f59e0b',
            })
          }
        }

        // 4c. Retail Avg Long (Bid) Line
        const rLong = avgLimits.retail_avg_long
        if (rLong && rLong.price > 0) {
          const yRLong = series.priceToCoordinate(rLong.price)
          if (yRLong !== null && yRLong >= -20 && yRLong <= height + 20) {
            ctx.beginPath()
            ctx.setLineDash([3, 3])
            ctx.strokeStyle = '#34d399'
            ctx.lineWidth = 1.2
            ctx.globalAlpha = 0.8
            ctx.moveTo(0, yRLong)
            ctx.lineTo(maxChartX, yRLong)
            ctx.stroke()
            ctx.setLineDash([])

            ctx.font = 'bold 8.5px monospace'
            const tagTxt = `🦐 RETAIL AVG LONG: $${rLong.price.toLocaleString()} | ~$${(rLong.usd_value / 1e6).toFixed(1)}M (${rLong.distance_pct}%)`
            const tagW = ctx.measureText(tagTxt).width + 8
            const tagH = 14
            labelItems.push({
              id: 'retail_avg_long',
              actualY: yRLong,
              placedY: yRLong - 7,
              height: tagH,
              width: tagW,
              tagX: Math.max(10, maxChartX - tagW - 8),
              font: 'bold 8.5px monospace',
              text: tagTxt,
              bg: 'rgba(6, 44, 30, 0.92)',
              border: '#34d399',
              textCol: '#a7f3d0',
              lineWidth: 0.9,
              connectorColor: '#34d399',
            })
          }
        }

        // 4d. Retail Avg Short (Ask) Line
        const rShort = avgLimits.retail_avg_short
        if (rShort && rShort.price > 0) {
          const yRShort = series.priceToCoordinate(rShort.price)
          if (yRShort !== null && yRShort >= -20 && yRShort <= height + 20) {
            ctx.beginPath()
            ctx.setLineDash([3, 3])
            ctx.strokeStyle = '#fb7185'
            ctx.lineWidth = 1.2
            ctx.globalAlpha = 0.8
            ctx.moveTo(0, yRShort)
            ctx.lineTo(maxChartX, yRShort)
            ctx.stroke()
            ctx.setLineDash([])

            ctx.font = 'bold 8.5px monospace'
            const tagTxt = `🦐 RETAIL AVG SHORT: $${rShort.price.toLocaleString()} | ~$${(rShort.usd_value / 1e6).toFixed(1)}M (+${rShort.distance_pct}%)`
            const tagW = ctx.measureText(tagTxt).width + 8
            const tagH = 14
            labelItems.push({
              id: 'retail_avg_short',
              actualY: yRShort,
              placedY: yRShort - 7,
              height: tagH,
              width: tagW,
              tagX: Math.max(10, maxChartX - tagW - 8),
              font: 'bold 8.5px monospace',
              text: tagTxt,
              bg: 'rgba(67, 10, 20, 0.92)',
              border: '#fb7185',
              textCol: '#fecdd3',
              lineWidth: 0.9,
              connectorColor: '#fb7185',
            })
          }
        }
      }

      // 5. Anti-Overlap Collision Relaxation Algorithm & Rendering
      if (labelItems.length > 0) {
        // Sort items by actualY ascending (top to bottom)
        labelItems.sort((a, b) => a.actualY - b.actualY)

        const minGap = 4
        const minTop = 6
        const maxBottom = height - 18

        // Forward push: push down if overlapping previous item
        for (let i = 0; i < labelItems.length - 1; i++) {
          const current = labelItems[i]
          const next = labelItems[i + 1]
          if (next.placedY < current.placedY + current.height + minGap) {
            next.placedY = current.placedY + current.height + minGap
          }
        }

        // Backward push: if lowest item exceeds maxBottom, shift backwards up
        const lastIdx = labelItems.length - 1
        if (labelItems[lastIdx].placedY + labelItems[lastIdx].height > maxBottom) {
          labelItems[lastIdx].placedY = maxBottom - labelItems[lastIdx].height
          for (let i = lastIdx - 1; i >= 0; i--) {
            const current = labelItems[i]
            const next = labelItems[i + 1]
            if (current.placedY + current.height + minGap > next.placedY) {
              current.placedY = next.placedY - current.height - minGap
            }
          }
        }

        // Clamp top if pushed above minTop and re-relax downwards
        if (labelItems[0].placedY < minTop) {
          labelItems[0].placedY = minTop
          for (let i = 0; i < labelItems.length - 1; i++) {
            const current = labelItems[i]
            const next = labelItems[i + 1]
            if (next.placedY < current.placedY + current.height + minGap) {
              next.placedY = current.placedY + current.height + minGap
            }
          }
        }

        // Draw each badge and connector line
        ctx.globalAlpha = 1.0
        for (const item of labelItems) {
          const badgeCenterY = item.placedY + item.height / 2
          const yDiff = Math.abs(badgeCenterY - item.actualY)

          // If label was shifted by >= 3px to avoid overlap, draw connector hairline & anchor dot
          if (yDiff >= 3) {
            ctx.beginPath()
            ctx.setLineDash([2, 2])
            ctx.strokeStyle = item.connectorColor
            ctx.lineWidth = 0.9
            ctx.globalAlpha = 0.65

            // Anchor dot at line end
            ctx.arc(maxChartX - 3, item.actualY, 2, 0, Math.PI * 2)
            ctx.fillStyle = item.connectorColor
            ctx.fill()

            // Line from price anchor to badge right edge
            ctx.moveTo(maxChartX - 3, item.actualY)
            ctx.lineTo(item.tagX + item.width + 1, badgeCenterY)
            ctx.stroke()
            ctx.setLineDash([])
            ctx.globalAlpha = 1.0
          }

          // Badge Background
          ctx.fillStyle = item.bg
          ctx.fillRect(item.tagX, item.placedY, item.width, item.height)

          // Badge Border
          ctx.strokeStyle = item.border
          ctx.lineWidth = item.lineWidth
          ctx.strokeRect(item.tagX, item.placedY, item.width, item.height)

          // Badge Text
          ctx.fillStyle = item.textCol
          ctx.font = item.font
          const textOffsetY = item.height >= 16 ? 12 : (item.height >= 15 ? 11 : 10)
          const textOffsetX = item.height >= 16 ? 7 : (item.height >= 15 ? 5 : 4)
          ctx.fillText(item.text, item.tagX + textOffsetX, item.placedY + textOffsetY)

          occupiedRightBadges.push({ x: item.tagX, y: item.placedY, w: item.width, h: item.height })
        }
      }

      ctx.restore()
    }

    // 0.12. Apex Sniper Entry Crosshair (3-in-1 Confluence + Spot/Futures CVD + OI Flush Trigger)
    if (visibility.sniperEntry && sniperTargets.length > 0 && candles.length > 0) {
      ctx.save()
      const maxChartX = Math.max(40, width - 68)
      const lastC = candles[candles.length - 1]
      const lastPt = resolveCoord(lastC.time, lastC.close)
      const liveX = lastPt ? lastPt.x : maxChartX - 180
      const sightX = Math.max(55, Math.min(maxChartX - 24, liveX + 22))
      const lineStartX = Math.max(12, Math.min(sightX - 45, liveX - 30))

      sniperTargets.forEach((target) => {
        const yEntry = series.priceToCoordinate(target.entryPrice)
        if (yEntry === null || yEntry < -20 || yEntry > height + 20) return

        const isLong = target.side === 'LONG'
        const isTriggered = target.triggerStatus === 'TRIGGERED'
        const isDanger = target.triggerStatus === 'DANGER_BREAK'

        const mainColor = isTriggered
          ? '#facc15'
          : isDanger
          ? '#f97316'
          : isLong
          ? '#38bdf8'
          : '#fb7185'

        const glowColor = isTriggered
          ? 'rgba(250, 204, 21, 0.35)'
          : isDanger
          ? 'rgba(249, 115, 22, 0.25)'
          : isLong
          ? 'rgba(56, 189, 248, 0.25)'
          : 'rgba(251, 113, 133, 0.25)'

        const pillBg = isTriggered
          ? 'rgba(66, 32, 6, 0.96)'
          : isDanger
          ? 'rgba(67, 20, 7, 0.94)'
          : isLong
          ? 'rgba(8, 47, 73, 0.94)'
          : 'rgba(76, 10, 26, 0.94)'

        // 1. Subtle Sniper Projection Line (only near current candle to keep history ultra clean)
        ctx.globalAlpha = target.isPrimary || isTriggered ? 0.95 : 0.72
        ctx.beginPath()
        ctx.strokeStyle = glowColor
        ctx.lineWidth = target.isPrimary ? 4.5 : 3
        ctx.moveTo(lineStartX, yEntry)
        ctx.lineTo(maxChartX, yEntry)
        ctx.stroke()

        ctx.beginPath()
        ctx.setLineDash(isTriggered || target.isPrimary ? [] : [5, 4])
        ctx.strokeStyle = mainColor
        ctx.lineWidth = target.isPrimary ? 1.8 : 1.3
        ctx.moveTo(lineStartX, yEntry)
        ctx.lineTo(maxChartX, yEntry)
        ctx.stroke()
        ctx.setLineDash([])

        // 2. Sniper Scope Crosshair Reticle (⊕) at sightX
        ctx.globalAlpha = 1.0
        ctx.strokeStyle = mainColor
        ctx.lineWidth = 1.4
        ctx.beginPath()
        ctx.arc(sightX, yEntry, 7, 0, Math.PI * 2)
        ctx.stroke()

        ctx.beginPath()
        ctx.arc(sightX, yEntry, 2.5, 0, Math.PI * 2)
        ctx.fillStyle = mainColor
        ctx.fill()

        ctx.beginPath()
        ctx.moveTo(sightX - 11, yEntry)
        ctx.lineTo(sightX - 4, yEntry)
        ctx.moveTo(sightX + 4, yEntry)
        ctx.lineTo(sightX + 11, yEntry)
        ctx.moveTo(sightX, yEntry - 11)
        ctx.lineTo(sightX, yEntry - 4)
        ctx.moveTo(sightX, yEntry + 4)
        ctx.lineTo(sightX, yEntry + 11)
        ctx.stroke()

        // 3. Thin Sniper SL Risk Bracket Tick
        const ySl = series.priceToCoordinate(target.stopLossPrice)
        if (ySl !== null && ySl >= 0 && ySl <= height) {
          ctx.beginPath()
          ctx.setLineDash([2, 2])
          ctx.strokeStyle = '#ef4444'
          ctx.lineWidth = 1.1
          ctx.globalAlpha = 0.8
          // Vertical risk bar connecting Entry -> SL
          ctx.moveTo(sightX - 14, yEntry)
          ctx.lineTo(sightX - 14, ySl)
          // Short horizontal SL tick
          ctx.lineTo(Math.min(maxChartX, sightX + 30), ySl)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.font = 'bold 8px monospace'
          ctx.fillStyle = '#fca5a5'
          ctx.fillText(`SL -${target.riskPct}%`, sightX + 34, isLong ? ySl + 3 : ySl - 2)
        }

        // 4. Compact Anti-Overlap Sniper Target Badge
        const statusIcon = isTriggered ? '🔥' : isDanger ? '⚠️' : '🎯'
        const statusWord = isTriggered ? 'SNIPER TRIGGERED' : isDanger ? 'BAHAYA JEBOL' : `SNIPER ${target.side}`
        const line1 = `${statusIcon} ${statusWord}: $${formatPrice(target.entryPrice)} (${target.distancePct > 0 ? '+' : ''}${target.distancePct}%) • ${target.confluenceCount}x Conf`
        const layersShort = target.confluenceLayers.slice(0, 2).join(' + ')
        const line2 = `${target.triggerReason} | ${layersShort} | R:R 1:${target.rrRatio}`

        ctx.font = 'bold 9.5px monospace'
        const w1 = ctx.measureText(line1).width
        ctx.font = '8.5px monospace'
        const w2 = ctx.measureText(line2).width

        const pillW = Math.max(w1, w2) + 14
        const pillH = 29
        // Place pill slightly left of far-right X-Ray tags if room allows, else right-aligned with full anti-overlap
        const preferredX = Math.max(10, Math.min(maxChartX - pillW - 10, sightX - pillW / 2))
        let pillY = isLong
          ? Math.min(height - pillH - 22, yEntry + 12)
          : Math.max(8, yEntry - pillH - 12)

        // Resolve collision against all existing right-side Market X-Ray & Sniper badges
        for (let pass = 0; pass < 8; pass++) {
          let collided = false
          for (const occ of occupiedRightBadges) {
            const xOverlap = preferredX < occ.x + occ.w + 6 && preferredX + pillW + 6 > occ.x
            const yOverlap = pillY < occ.y + occ.h + 4 && pillY + pillH + 4 > occ.y
            if (xOverlap && yOverlap) {
              collided = true
              if (isLong) {
                const candidateDown = occ.y + occ.h + 5
                pillY = candidateDown + pillH <= height - 12 ? candidateDown : occ.y - pillH - 5
              } else {
                const candidateUp = occ.y - pillH - 5
                pillY = candidateUp >= 6 ? candidateUp : occ.y + occ.h + 5
              }
              break
            }
          }
          if (!collided) break
        }
        pillY = Math.max(6, Math.min(height - pillH - 10, pillY))
        occupiedRightBadges.push({ x: preferredX, y: pillY, w: pillW, h: pillH })

        // Connector dot + dashed guide if shifted vertically
        const badgeCenterY = pillY + pillH / 2
        if (Math.abs(badgeCenterY - yEntry) >= 16) {
          ctx.beginPath()
          ctx.setLineDash([2, 2])
          ctx.strokeStyle = mainColor
          ctx.lineWidth = 0.9
          ctx.globalAlpha = 0.7
          ctx.moveTo(sightX, yEntry)
          ctx.lineTo(Math.max(preferredX + 6, Math.min(preferredX + pillW - 6, sightX)), isLong ? pillY : pillY + pillH)
          ctx.stroke()
          ctx.setLineDash([])
        }

        // Draw Pill Box
        ctx.globalAlpha = 1.0
        ctx.fillStyle = pillBg
        ctx.strokeStyle = mainColor
        ctx.lineWidth = isTriggered ? 1.6 : 1.2
        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(preferredX, pillY, pillW, pillH, 4)
        } else {
          ctx.rect(preferredX, pillY, pillW, pillH)
        }
        ctx.fill()
        ctx.stroke()

        // Line 1 & Line 2 Text
        ctx.font = 'bold 9.5px monospace'
        ctx.fillStyle = mainColor
        ctx.fillText(line1, preferredX + 7, pillY + 12)

        ctx.font = '8.5px monospace'
        ctx.fillStyle = '#e2e8f0'
        ctx.fillText(line2, preferredX + 7, pillY + 23.5)
      })

      ctx.restore()
    }

    // A0. Trend Strength EMA Ribbon (EMA 8, 21, 55, 200) - Ribbon Stack & Trend Corridor
    if (visibility.trendRibbon && trendStrength?.ribbon_series && trendStrength.ribbon_series.length > 1) {
      const seriesPoints = trendStrength.ribbon_series
      const lastPoint = seriesPoints[seriesPoints.length - 1]
      const isBull = trendStrength.direction === 'BULLISH' || (lastPoint && lastPoint.ema8 >= lastPoint.ema55)

      // 1. Soft Fill Corridor between EMA 8 and EMA 55
      const coords8: { x: number; y: number }[] = []
      const coords55: { x: number; y: number }[] = []

      for (let i = 0; i < seriesPoints.length; i++) {
        const pt = seriesPoints[i]
        const p8 = resolveCoord(pt.time, pt.ema8)
        const p55 = resolveCoord(pt.time, pt.ema55)
        if (p8 && p55) {
          coords8.push(p8)
          coords55.push(p55)
        }
      }

      if (coords8.length > 1 && coords55.length > 1) {
        ctx.save()
        ctx.beginPath()
        ctx.moveTo(coords8[0].x, coords8[0].y)
        for (let i = 1; i < coords8.length; i++) {
          ctx.lineTo(coords8[i].x, coords8[i].y)
        }
        for (let i = coords55.length - 1; i >= 0; i--) {
          ctx.lineTo(coords55[i].x, coords55[i].y)
        }
        ctx.closePath()
        ctx.fillStyle = isBull ? 'rgba(0, 192, 135, 0.08)' : 'rgba(246, 70, 93, 0.08)'
        ctx.fill()
        ctx.restore()
      }

      // 2. Render 4 EMA Ribbon Lines: EMA 8 (#38bdf8), EMA 21 (#f59e0b), EMA 55 (#a855f7), EMA 200 (#ec4899)
      const ribbonConfigs = [
        { key: 'ema8' as const, color: 'rgba(56, 189, 248, 0.85)', width: 1.5 },
        { key: 'ema21' as const, color: 'rgba(245, 158, 11, 0.85)', width: 1.5 },
        { key: 'ema55' as const, color: 'rgba(168, 85, 247, 0.80)', width: 1.2 },
        { key: 'ema200' as const, color: 'rgba(236, 72, 153, 0.80)', width: 1.8 }
      ]

      ribbonConfigs.forEach((cfg) => {
        ctx.save()
        ctx.beginPath()
        ctx.strokeStyle = cfg.color
        ctx.lineWidth = cfg.width
        let started = false

        for (let i = 0; i < seriesPoints.length; i++) {
          const pt = seriesPoints[i]
          const val = pt[cfg.key]
          if (typeof val !== 'number') continue
          const coord = resolveCoord(pt.time, val)
          if (!coord) continue

          if (!started) {
            ctx.moveTo(coord.x, coord.y)
            started = true
          } else {
            ctx.lineTo(coord.x, coord.y)
          }
        }

        if (started) {
          ctx.stroke()
        }
        ctx.restore()
      })
    }

    // A. Support & Resistance Levels (Horizontal S/R Lines)
    if (patterns && visibility.srLevels && patterns.support_resistance) {
      patterns.support_resistance.forEach((sr) => {
        const y = series.priceToCoordinate(sr.price)
        if (y === null || y < 0 || y > height) return

        const isRes = sr.type === 'RESISTANCE'
        ctx.strokeStyle = isRes ? 'rgba(246, 70, 93, 0.45)' : 'rgba(0, 192, 135, 0.45)'
        ctx.lineWidth = 1.5
        ctx.setLineDash([4, 4])

        ctx.beginPath()
        ctx.moveTo(0, y)
        ctx.lineTo(width - 65, y)
        ctx.stroke()
        ctx.setLineDash([])

        // Badge
        ctx.fillStyle = isRes ? '#f6465d' : '#00c087'
        ctx.fillRect(8, y - 8, 130, 16)
        ctx.fillStyle = '#000000'
        ctx.font = 'bold 9px monospace'
        ctx.fillText(`${sr.type[0]}: $${formatPrice(sr.price)} (${sr.strength}x)`, 12, y + 4)
      })
    }

    // B1. SMC Liquidity Pools (EQH & EQL - Dotted Lines)
    if (smc && visibility.smcEvents && smc.liquidity_pools) {
      smc.liquidity_pools.forEach((lp) => {
        if (!lp.times || lp.times.length < 2) return
        const t1 = lp.times[0]
        const t2 = lp.times[lp.times.length - 1]
        const p1 = resolveCoord(t1, lp.price)
        const p2 = resolveCoord(t2, lp.price)
        const y = series.priceToCoordinate(lp.price)
        if (!p1 || !p2 || y === null) return

        const isEqh = lp.type === 'EQH'
        const color = isEqh ? '#f6465d' : '#00c087'

        ctx.save()
        ctx.beginPath()
        ctx.setLineDash([2, 3])
        ctx.strokeStyle = color
        ctx.lineWidth = 1.2
        ctx.moveTo(p1.x, y)
        ctx.lineTo(p2.x, y)
        ctx.stroke()
        ctx.setLineDash([])

        ctx.font = 'bold 9px Inter, monospace'
        ctx.fillStyle = color
        const midX = (p1.x + p2.x) / 2
        ctx.fillText(lp.type, midX - 10, isEqh ? y - 5 : y + 12)
        ctx.restore()
      })
    }

    // B2. SMC Market Structure (BOS & CHoCH Horizontal Lines with Centered Badge)
    if (smc && visibility.smcEvents && smc.events) {
      smc.events.forEach((ev) => {
        const pStart = resolveCoord(ev.level_time, ev.level_price)
        const pBreak = resolveCoord(ev.break_time, ev.break_price)
        const yLevel = series.priceToCoordinate(ev.level_price)
        if (!pStart || !pBreak || yLevel === null) return

        const startX = pStart.x
        const endX = pBreak.x
        if (endX < 0 || startX > width - 65 || endX <= startX) return

        const isBull = ev.direction === 'BULLISH'
        const isChoch = ev.type === 'CHoCH'
        const color = isBull ? '#00c087' : '#f6465d'

        ctx.save()

        // 1. If CHoCH, render subtle vertical dashed line at reversal pivot candle
        if (isChoch) {
          let pivotTime = ev.level_time
          if (Array.isArray(smc?.swings) && smc.swings.length > 0) {
            const candidates = smc.swings.filter(s => s && s.time >= ev.level_time && s.time <= ev.break_time)
            if (candidates.length > 0) {
              if (isBull) {
                const minLow = candidates.reduce((prev, curr) => curr.price < prev.price ? curr : prev)
                pivotTime = minLow.time
              } else {
                const maxHigh = candidates.reduce((prev, curr) => curr.price > prev.price ? curr : prev)
                pivotTime = maxHigh.time
              }
            }
          }
          const pPivot = resolveCoord(pivotTime, ev.level_price)
          if (pPivot && pPivot.x >= 0 && pPivot.x <= width - 65) {
            ctx.beginPath()
            ctx.setLineDash([4, 4])
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.4)'
            ctx.lineWidth = 1
            ctx.moveTo(pPivot.x, 0)
            ctx.lineTo(pPivot.x, height - 26)
            ctx.stroke()
            ctx.setLineDash([])
          }
        }

        // 2. Horizontal Structure Line (Solid for CHoCH, Dashed for BOS)
        ctx.beginPath()
        ctx.strokeStyle = color
        ctx.lineWidth = isChoch ? 1.5 : 1.2
        ctx.setLineDash(isChoch ? [] : [5, 4])
        ctx.moveTo(startX, yLevel)
        ctx.lineTo(endX, yLevel)
        ctx.stroke()
        ctx.setLineDash([])

        // 3. Vertical Step Connector at Breakout Candle
        const yBreak = series.priceToCoordinate(ev.break_price)
        if (yBreak !== null && Math.abs(yBreak - yLevel) > 2) {
          ctx.beginPath()
          ctx.strokeStyle = color
          ctx.lineWidth = 1.2
          ctx.setLineDash([3, 3])
          ctx.moveTo(endX, yLevel)
          ctx.lineTo(endX, yBreak)
          ctx.stroke()
          ctx.setLineDash([])
        }

        // 4. Centered Label (BOS / CHoCH)
        const labelText = ev.type
        ctx.font = isChoch ? 'bold 11px Inter, monospace' : 'bold 10px Inter, monospace'
        const textMetrics = ctx.measureText(labelText)
        const textW = textMetrics.width
        const midX = (startX + endX) / 2
        const padX = isChoch ? 6 : 5
        const pillW = textW + padX * 2
        const pillH = isChoch ? 16 : 14
        const pillX = midX - pillW / 2
        const pillY = isBull ? yLevel - pillH - 3 : yLevel + 3

        // Draw pill background for clean readability over candles
        ctx.fillStyle = 'rgba(11, 14, 20, 0.9)'
        ctx.strokeStyle = color
        ctx.lineWidth = 1
        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          (ctx as any).roundRect(pillX, pillY, pillW, pillH, 3)
        } else {
          ctx.rect(pillX, pillY, pillW, pillH)
        }
        ctx.fill()
        ctx.stroke()

        // Text inside badge
        ctx.fillStyle = color
        ctx.fillText(labelText, pillX + padX, pillY + (isChoch ? 12 : 11))

        ctx.restore()
      })
    }

    // B3. SMC Swings (Clean Text Labels: HH, HL, LH, LL)
    if (smc && visibility.smcSwings && smc.swings) {
      smc.swings.forEach((s) => {
        const c = resolveCoord(s.time, s.price)
        if (!c || c.x < 0 || c.x > width - 65) return
        const isHigh = s.type === 'HH' || s.type === 'LH' || s.type === 'H'
        const color = isHigh ? '#f6465d' : '#00c087'

        ctx.save()
        ctx.font = 'bold 9px Inter, monospace'
        ctx.fillStyle = color
        const w = ctx.measureText(s.type).width
        ctx.fillText(s.type, c.x - w / 2, isHigh ? c.y - 7 : c.y + 14)
        ctx.restore()
      })
    }

    // B4. Order Blocks (OB) - Clean, Fresh (Unmitigated) & Non-Overlapping
    if (smc && visibility.orderBlocks && Array.isArray(smc.order_blocks) && smc.order_blocks.length > 0) {
      const currentCandle = candles.length > 0 ? candles[candles.length - 1] : null
      const currentPrice = currentCandle ? currentCandle.close : 0

      // 1. Filter out INVALIDATED order blocks and only keep active, FRESH (Unmitigated) OBs
      // In professional SMC trading, dead / mitigated / breached OBs create heavy visual clutter
      const freshOBs = smc.order_blocks.filter((ob) => {
        // Exclude invalidated OBs
        if (ob.status === 'INVALIDATED') return false
        // Exclude already mitigated (consumed) OBs to avoid visual clutter
        if (ob.mitigated || ob.status === 'MITIGATED') return false

        // Invalidation sanity check against current live price:
        if (currentPrice > 0) {
          // If Bullish OB is above current price (meaning price broke downwards through it), it is violated
          if (ob.direction === 'BULLISH' && currentPrice < ob.bottom) return false
          // If Bearish OB is below current price (meaning price broke upwards through it), it is violated
          if (ob.direction === 'BEARISH' && currentPrice > ob.top) return false
        }
        return true
      })

      // 2. Separate into Bullish (Demand/Support) and Bearish (Supply/Resistance)
      // Sort by recency (newest first)
      const bullOBs = freshOBs
        .filter((ob) => ob.direction === 'BULLISH')
        .sort((a, b) => b.start_time - a.start_time)
      const bearOBs = freshOBs
        .filter((ob) => ob.direction === 'BEARISH')
        .sort((a, b) => b.start_time - a.start_time)

      // 3. Deduplicate overlapping zones of the same direction (prevent stacking boxes)
      const deduplicateOBs = (list: typeof freshOBs) => {
        const result: typeof freshOBs = []
        for (const ob of list) {
          const overlaps = result.some((existing) => {
            const overlapTop = Math.min(ob.top, existing.top)
            const overlapBottom = Math.max(ob.bottom, existing.bottom)
            if (overlapTop > overlapBottom) {
              const overlapHeight = overlapTop - overlapBottom
              const minHeight = Math.min(ob.top - ob.bottom, existing.top - existing.bottom)
              return minHeight > 0 && (overlapHeight / minHeight) > 0.45
            }
            return false
          })
          if (!overlaps) {
            result.push(ob)
          }
        }
        return result
      }

      // Keep at most the 2 cleanest, most relevant fresh Bullish OBs and 2 fresh Bearish OBs
      const cleanBullOBs = deduplicateOBs(bullOBs).slice(0, 2)
      const cleanBearOBs = deduplicateOBs(bearOBs).slice(0, 2)
      const activeDisplayOBs = [...cleanBullOBs, ...cleanBearOBs]

      activeDisplayOBs.forEach((ob) => {
        const pStart = resolveCoord(ob.start_time, ob.top)
        if (!pStart) return

        const startX = Math.max(0, pStart.x)
        const endX = Math.max(startX + 60, width - 68)

        const topY = series.priceToCoordinate(ob.top)
        const botY = series.priceToCoordinate(ob.bottom)
        if (topY === null || botY === null) return

        const isBull = ob.direction === 'BULLISH'
        const obHeight = Math.max(4, Math.abs(botY - topY))
        const obY = Math.min(topY, botY)
        const obW = Math.max(10, endX - startX)

        if (startX + obW < 0 || startX > width) return

        ctx.save()
        // Subtle, elegant semi-transparent fill
        ctx.fillStyle = isBull ? 'rgba(0, 192, 135, 0.12)' : 'rgba(246, 70, 93, 0.12)'
        ctx.strokeStyle = isBull ? 'rgba(0, 192, 135, 0.85)' : 'rgba(246, 70, 93, 0.85)'
        ctx.lineWidth = 1

        ctx.fillRect(startX, obY, obW, obHeight)
        ctx.strokeRect(startX, obY, obW, obHeight)

        // Pill text badge (TradingView style at the top-left of the zone)
        const labelText = `${isBull ? 'Bullish' : 'Bearish'} OB`
        ctx.font = 'bold 9px Inter, sans-serif'
        const textWidth = ctx.measureText(labelText).width
        const badgeX = Math.max(10, startX + 4)
        const badgeY = Math.max(2, obY + 2)

        if (obHeight >= 14) {
          ctx.fillStyle = isBull ? 'rgba(0, 192, 135, 0.25)' : 'rgba(246, 70, 93, 0.25)'
          ctx.fillRect(badgeX, badgeY, textWidth + 8, 12)
          ctx.fillStyle = isBull ? '#00c087' : '#f6465d'
          ctx.fillText(labelText, badgeX + 4, badgeY + 9)
        } else {
          ctx.fillStyle = isBull ? '#00c087' : '#f6465d'
          ctx.fillText(labelText, badgeX, Math.max(12, obY - 3))
        }

        ctx.restore()
      })
    }

    // C. Fair Value Gaps (FVG) - Clean, Unmitigated Only
    if (smc && visibility.fvgs && Array.isArray(smc.fvgs) && smc.fvgs.length > 0) {
      // Filter out mitigated or filled FVGs to prevent stacking old gap boxes
      const activeFvgs = smc.fvgs
        .filter((fvg) => fvg && !fvg.mitigated && fvg.status !== 'FILLED')
        .slice(-4) // Maximum 4 recent active FVGs

      activeFvgs.forEach((fvg) => {
        const pStart = resolveCoord(fvg.time, fvg.top)
        if (!pStart) return

        const startX = pStart.x
        const endX = Math.max(startX + 60, width - 68)
        const topY = series.priceToCoordinate(fvg.top)
        const botY = series.priceToCoordinate(fvg.bottom)
        if (topY === null || botY === null) return

        const isBull = fvg.direction === 'BULLISH'
        const fvgHeight = Math.max(2, Math.abs(botY - topY))
        const fvgY = Math.min(topY, botY)
        const fvgW = Math.max(10, endX - startX)

        if (startX + fvgW < 0 || startX > width) return

        ctx.save()
        ctx.fillStyle = isBull ? 'rgba(6, 182, 212, 0.12)' : 'rgba(245, 158, 11, 0.12)'
        ctx.strokeStyle = isBull ? 'rgba(6, 182, 212, 0.8)' : 'rgba(245, 158, 11, 0.8)'
        ctx.lineWidth = 1
        ctx.setLineDash([3, 3])

        ctx.fillRect(startX, fvgY, fvgW, fvgHeight)
        ctx.strokeRect(startX, fvgY, fvgW, fvgHeight)

        ctx.setLineDash([])
        ctx.font = 'bold 9px Inter, sans-serif'
        ctx.fillStyle = isBull ? '#06b6d4' : '#f59e0b'
        ctx.fillText(`FVG ${isBull ? '↑' : '↓'}`, Math.max(10, startX + 4), fvgY + 10)
        ctx.restore()
      })
    }

    // D. Render Chart Patterns (Clean Vertical Line at Formation Point - No Cluttering Horizontal Lines)
    if (patterns && visibility.patterns && patterns.patterns) {
      patterns.patterns.forEach((pat, patIdx) => {
        const patName = (pat.name || '').toLowerCase()

        // 1. Triangles & Wedges: Separate upper & lower trendlines + shaded polygon
        if (patName.includes('triangle') || patName.includes('wedge')) {
          const h1 = pat.key_points.find(k => k.name === 'H1')
          const h2 = pat.key_points.find(k => k.name === 'H2')
          const l1 = pat.key_points.find(k => k.name === 'L1')
          const l2 = pat.key_points.find(k => k.name === 'L2')

          if (h1 && h2 && l1 && l2) {
            const pH1 = resolveCoord(h1.time, h1.price)
            const pH2 = resolveCoord(h2.time, h2.price)
            const pL1 = resolveCoord(l1.time, l1.price)
            const pL2 = resolveCoord(l2.time, l2.price)

            if (pH1 && pH2 && pL1 && pL2) {
              // Shaded area inside triangle
              ctx.beginPath()
              ctx.moveTo(pH1.x, pH1.y)
              ctx.lineTo(pH2.x, pH2.y)
              ctx.lineTo(pL2.x, pL2.y)
              ctx.lineTo(pL1.x, pL1.y)
              ctx.closePath()
              ctx.fillStyle = 'rgba(240, 185, 11, 0.08)'
              ctx.fill()

              // Upper Trendline (Resistance)
              ctx.beginPath()
              ctx.strokeStyle = '#f6465d'
              ctx.lineWidth = 1.5
              ctx.moveTo(pH1.x, pH1.y)
              ctx.lineTo(pH2.x, pH2.y)
              ctx.stroke()

              // Lower Trendline (Support)
              ctx.beginPath()
              ctx.strokeStyle = '#00c087'
              ctx.lineWidth = 1.5
              ctx.moveTo(pL1.x, pL1.y)
              ctx.lineTo(pL2.x, pL2.y)
              ctx.stroke()

              // Key Anchor Dots
              ;[pH1, pH2, pL1, pL2].forEach(p => {
                ctx.fillStyle = '#f0b90b'
                ctx.beginPath()
                ctx.arc(p.x, p.y, 3, 0, Math.PI * 2)
                ctx.fill()
              })
            }
          }
        } 
        // 2. Head & Shoulders: Connect chronologically along time
        else if (patName.includes('shoulder')) {
          const sortedKps = [...pat.key_points].sort((a, b) => a.time - b.time)
          ctx.beginPath()
          ctx.strokeStyle = pat.type === 'BEARISH' ? '#f6465d' : '#00c087'
          ctx.lineWidth = 1.5

          let started = false
          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              if (!started) { ctx.moveTo(c.x, c.y); started = true }
              else { ctx.lineTo(c.x, c.y) }
            }
          })
          if (started) ctx.stroke()

          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              ctx.fillStyle = '#f0b90b'
              ctx.beginPath()
              ctx.arc(c.x, c.y, 3, 0, Math.PI * 2)
              ctx.fill()
            }
          })
        }
        // 3. Double Top & Double Bottom: Peak-to-Peak
        else if (patName.includes('double top') || patName.includes('double bottom')) {
          const sortedKps = [...pat.key_points].sort((a, b) => a.time - b.time)
          ctx.beginPath()
          ctx.strokeStyle = pat.type === 'BEARISH' ? '#f6465d' : '#00c087'
          ctx.lineWidth = 1.5

          let started = false
          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              if (!started) { ctx.moveTo(c.x, c.y); started = true }
              else { ctx.lineTo(c.x, c.y) }
            }
          })
          if (started) ctx.stroke()

          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              ctx.fillStyle = '#f0b90b'
              ctx.beginPath()
              ctx.arc(c.x, c.y, 3, 0, Math.PI * 2)
              ctx.fill()
            }
          })
        }
        // 4. Generic Pattern: Sorted strictly ascending by time to prevent backwards lines
        else {
          const sortedKps = [...pat.key_points].sort((a, b) => a.time - b.time)
          ctx.beginPath()
          ctx.strokeStyle = pat.type === 'BULLISH' ? '#00c087' : (pat.type === 'BEARISH' ? '#f6465d' : '#f0b90b')
          ctx.lineWidth = 1.5

          let started = false
          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              if (!started) { ctx.moveTo(c.x, c.y); started = true }
              else { ctx.lineTo(c.x, c.y) }
            }
          })
          if (started) ctx.stroke()

          sortedKps.forEach((kp) => {
            const c = resolveCoord(kp.time, kp.price)
            if (c) {
              ctx.fillStyle = '#f0b90b'
              ctx.beginPath()
              ctx.arc(c.x, c.y, 3, 0, Math.PI * 2)
              ctx.fill()
            }
          })
        }

        // 5. Draw Clean Vertical Formation Line at the exact point/candle where pattern formed
        const sortedKps = pat.key_points && pat.key_points.length > 0
          ? [...pat.key_points].sort((a, b) => a.time - b.time)
          : []
        const formationKp = sortedKps.length > 0 ? sortedKps[sortedKps.length - 1] : null
        const formationTime = pat.breakout_time || pat.end_time || formationKp?.time || pat.start_time
        const formationPrice = pat.breakout_price || formationKp?.price || (candles.length > 0 ? candles[candles.length - 1].close : 0)

        let posX: number | null = null
        let posY: number | null = null
        const c = resolveCoord(formationTime, formationPrice)
        if (c) {
          posX = c.x
          posY = c.y
        } else {
          const rawX = chart.timeScale().timeToCoordinate(formationTime as any)
          if (rawX !== null) {
            posX = rawX
            const rawY = series.priceToCoordinate(formationPrice)
            posY = rawY !== null ? rawY : height / 2
          }
        }

        if (posX !== null && posX >= 0 && posX <= width - 65) {
          const isBull = pat.type === 'BULLISH'
          const isBear = pat.type === 'BEARISH'
          const patColor = isBull ? '#00c087' : (isBear ? '#f6465d' : '#f0b90b')
          const bottomY = height - 26

          ctx.save()

          // Sleek vertical dashed line from top of chart to time axis
          ctx.beginPath()
          ctx.setLineDash([4, 4])
          ctx.strokeStyle = patColor
          ctx.lineWidth = 1.5
          ctx.moveTo(posX, 0)
          ctx.lineTo(posX, bottomY)
          ctx.stroke()
          ctx.setLineDash([])

          // Anchor marker circle at the formation price point
          if (posY !== null && posY >= 0 && posY <= bottomY) {
            ctx.beginPath()
            ctx.arc(posX, posY, 6, 0, Math.PI * 2)
            ctx.fillStyle = isBull ? 'rgba(0, 192, 135, 0.25)' : (isBear ? 'rgba(246, 70, 93, 0.25)' : 'rgba(240, 185, 11, 0.25)')
            ctx.fill()

            ctx.beginPath()
            ctx.arc(posX, posY, 3.5, 0, Math.PI * 2)
            ctx.fillStyle = patColor
            ctx.fill()
            ctx.strokeStyle = '#0b0e14'
            ctx.lineWidth = 1.5
            ctx.stroke()
          }

          // Compact badge at top of the vertical line
          const icon = isBull ? '▲' : (isBear ? '▼' : '◆')
          const badgeText = `${icon} ${pat.name}`
          ctx.font = 'bold 10px Inter, monospace'
          const textMetrics = ctx.measureText(badgeText)
          const badgeW = textMetrics.width + 16
          const badgeH = 20

          // Stagger Y position to avoid overlapping badges if multiple patterns form close together
          const badgeY = 16 + (patIdx % 4) * 24
          const badgeX = Math.max(8, Math.min(width - 70 - badgeW, posX - badgeW / 2))

          // Draw badge pill
          ctx.fillStyle = 'rgba(11, 14, 20, 0.92)'
          ctx.strokeStyle = patColor
          ctx.lineWidth = 1
          ctx.beginPath()
          if (typeof (ctx as any).roundRect === 'function') {
            (ctx as any).roundRect(badgeX, badgeY, badgeW, badgeH, 4)
          } else {
            ctx.rect(badgeX, badgeY, badgeW, badgeH)
          }
          ctx.fill()
          ctx.stroke()

          // Draw badge text
          ctx.fillStyle = patColor
          ctx.fillText(badgeText, badgeX + 8, badgeY + 14)

          ctx.restore()
        }
      })
    }

    // D2. Auto Fibonacci Retracement (Anti-Repaint Algorithm)
    if (visibility.fibonacci && candles.length > 5) {
      const fibConfig = autoFibSettings || DEFAULT_AUTO_FIB_SETTINGS
      const pivotLegs = Math.max(3, fibConfig.pivotLegs || 10)

      let swingHigh: { time: number; price: number } | null = null
      let swingLow: { time: number; price: number } | null = null

      // 1. Pivot Detection Strategy:
      if (fibConfig.source === 'smc_swings' && Array.isArray(smc?.swings) && smc.swings.length >= 2) {
        // Cari Swing High dan Swing Low terkonfirmasi terbaru dari SMC (yang sudah confirmed tanpa repaint)
        const highSwings = smc.swings.filter((s) => s && (s.type === 'H' || s.type === 'HH' || s.type === 'LH'))
        const lowSwings = smc.swings.filter((s) => s && (s.type === 'L' || s.type === 'LL' || s.type === 'HL'))

        if (highSwings.length > 0 && lowSwings.length > 0) {
          const lastHigh = highSwings[highSwings.length - 1]
          const lastLow = lowSwings[lowSwings.length - 1]
          swingHigh = { time: lastHigh.time, price: lastHigh.price }
          swingLow = { time: lastLow.time, price: lastLow.price }
        }
      }

      // Fallback atau jika dipilih zigzag_pivots:
      if (!swingHigh || !swingLow || fibConfig.source === 'zigzag_pivots') {
        // Pure mathematical anti-repaint Zigzag on closed candles:
        // Hanya periksa candle sampai index (candles.length - 1 - pivotLegs)
        // agar kepastian puncak/lembah 100% terkunci oleh penutupan pivotLegs bar di kanannya!
        const maxIdx = candles.length - 1 - pivotLegs
        const L = pivotLegs

        let foundHigh: { time: number; price: number; idx: number } | null = null
        let foundLow: { time: number; price: number; idx: number } | null = null

        for (let i = maxIdx; i >= L; i--) {
          const c = candles[i]
          // Test Swing High
          if (!foundHigh) {
            let isH = true
            for (let k = 1; k <= L; k++) {
              if (candles[i - k].high > c.high || candles[i + k].high >= c.high) {
                isH = false
                break
              }
            }
            if (isH) foundHigh = { time: c.time, price: c.high, idx: i }
          }

          // Test Swing Low
          if (!foundLow) {
            let isL = true
            for (let k = 1; k <= L; k++) {
              if (candles[i - k].low < c.low || candles[i + k].low <= c.low) {
                isL = false
                break
              }
            }
            if (isL) foundLow = { time: c.time, price: c.low, idx: i }
          }

          if (foundHigh && foundLow) break
        }

        if (foundHigh) swingHigh = { time: foundHigh.time, price: foundHigh.price }
        if (foundLow) swingLow = { time: foundLow.time, price: foundLow.price }
      }

      // Jika kedua titik swing berhasil ditemukan:
      if (swingHigh && swingLow && swingHigh.price > swingLow.price) {
        // Tentukan arah tren (Bullish vs Bearish):
        let isBullish: boolean
        if (fibConfig.trendDirection === 'up') {
          isBullish = true
        } else if (fibConfig.trendDirection === 'down') {
          isBullish = false
        } else {
          isBullish = swingHigh.time >= swingLow.time
        }

        // Titik awal dan akhir Fibonacci:
        const origin = isBullish ? swingLow : swingHigh
        const extreme = isBullish ? swingHigh : swingLow

        const pOrigin = resolveCoord(origin.time, origin.price)
        const pExtreme = resolveCoord(extreme.time, extreme.price)

        const highPrice = swingHigh.price
        const lowPrice = swingLow.price
        const priceDiff = highPrice - lowPrice

        // Filter level-level yang aktif
        const rawFibLevels = Array.isArray(fibConfig?.levels) && fibConfig.levels.length > 0
          ? fibConfig.levels
          : DEFAULT_AUTO_FIB_SETTINGS.levels

        const activeLevels = rawFibLevels
          .filter((lvl) => lvl && lvl.enabled)
          .map((lvl) => {
            let effLevel = lvl.level
            if (fibConfig.reverse) {
              effLevel = 1.0 - effLevel
            }

            // Hitung harga level persis
            let levelPrice: number
            if (isBullish) {
              // Bullish: 0.0 di High, 1.0 di Low. Retracement turun dari High
              levelPrice = highPrice - (effLevel * priceDiff)
            } else {
              // Bearish: 0.0 di Low, 1.0 di High. Retracement naik dari Low
              levelPrice = lowPrice + (effLevel * priceDiff)
            }

            const y = series.priceToCoordinate(levelPrice)
            return {
              config: lvl,
              effLevel,
              price: levelPrice,
              y
            }
          })
          .filter((item) => item.y !== null)

        // Urutkan berdasarkan koordinat y (layar) untuk penggambaran background shading antar pita
        const sortedByY = [...activeLevels].sort((a, b) => (a.y as number) - (b.y as number))

        // Batas horizontal garis
        const minAnchorX = pOrigin && pExtreme ? Math.min(pOrigin.x, pExtreme.x) : 0
        const startX = fibConfig.extendLeft ? 0 : Math.max(0, minAnchorX)
        const endX = fibConfig.extendRight ? (width - 65) : Math.max(width - 65, pOrigin && pExtreme ? Math.max(pOrigin.x, pExtreme.x) + 120 : width - 65)

        // 1. Background Shading
        if (fibConfig.backgroundShading && sortedByY.length >= 2) {
          for (let i = 0; i < sortedByY.length - 1; i++) {
            const top = sortedByY[i]
            const bottom = sortedByY[i + 1]
            if (top.y !== null && bottom.y !== null) {
              const bandHeight = Math.abs(bottom.y - top.y)
              if (bandHeight >= 1) {
                const isGoldenPocket =
                  (top.config.level >= 0.618 && top.config.level <= 0.786) ||
                  (bottom.config.level >= 0.618 && bottom.config.level <= 0.786)

                ctx.fillStyle = top.config.color
                ctx.globalAlpha = isGoldenPocket ? Math.min(0.35, (fibConfig.backgroundOpacity || 0.12) * 1.8) : (fibConfig.backgroundOpacity || 0.12)
                ctx.fillRect(startX, Math.min(top.y, bottom.y), endX - startX, bandHeight)
                ctx.globalAlpha = 1.0
              }
            }
          }
        }

        // 2. Garis Baseline Diagonal Penunjuk Swing (Dotted line between Origin and Extreme)
        if (pOrigin && pExtreme) {
          ctx.save()
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.45)'
          ctx.lineWidth = 1
          ctx.setLineDash([3, 3])
          ctx.beginPath()
          ctx.moveTo(pOrigin.x, pOrigin.y)
          ctx.lineTo(pExtreme.x, pExtreme.y)
          ctx.stroke()
          ctx.setLineDash([])

          // Anchor markers
          ;[pOrigin, pExtreme].forEach((pt, pIdx) => {
            ctx.fillStyle = pIdx === 0 ? '#38bdf8' : '#f59e0b'
            ctx.beginPath()
            ctx.arc(pt.x, pt.y, 3.5, 0, Math.PI * 2)
            ctx.fill()
            ctx.strokeStyle = '#0b0e14'
            ctx.lineWidth = 1.5
            ctx.stroke()
          })
          ctx.restore()
        }

        // 3. Level Lines & Labels
        activeLevels.forEach((item) => {
          if (item.y === null) return
          const y = item.y

          ctx.save()
          ctx.strokeStyle = item.config.color
          ctx.lineWidth = fibConfig.lineWidth || 1.2
          if (fibConfig.lineStyle === 'dashed') {
            ctx.setLineDash([5, 4])
          } else if (fibConfig.lineStyle === 'dotted') {
            ctx.setLineDash([2, 2])
          } else {
            ctx.setLineDash([])
          }

          ctx.beginPath()
          ctx.moveTo(startX, y)
          ctx.lineTo(endX, y)
          ctx.stroke()
          ctx.setLineDash([])

          // Format Text Label
          let labelStr = ''
          if (fibConfig.showLevels === 'both') {
            labelStr = `${item.config.level} (${(item.config.level * 100).toFixed(1)}%)`
          } else if (fibConfig.showLevels === 'percent') {
            labelStr = `${(item.config.level * 100).toFixed(1)}%`
          } else {
            labelStr = `${item.config.level}`
          }

          if (fibConfig.showPrices) {
            labelStr += `  $${formatPrice(item.price)}`
          }

          // Posisi Label (Right / Center / Left)
          ctx.font = 'bold 9.5px Inter, monospace'
          const textMetrics = ctx.measureText(labelStr)
          const textW = textMetrics.width
          const padX = 5
          const pillW = textW + padX * 2
          const pillH = 14

          let pillX: number
          if (fibConfig.labelPosition === 'left') {
            pillX = startX + 8
          } else if (fibConfig.labelPosition === 'center') {
            pillX = (startX + endX) / 2 - pillW / 2
          } else {
            pillX = endX - pillW - 6
          }
          const pillY = y - pillH / 2

          // Background pill
          ctx.fillStyle = 'rgba(11, 14, 20, 0.88)'
          ctx.strokeStyle = item.config.color
          ctx.lineWidth = 1
          ctx.beginPath()
          if (typeof (ctx as any).roundRect === 'function') {
            ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 3)
          } else {
            ctx.rect(pillX, pillY, pillW, pillH)
          }
          ctx.fill()
          ctx.stroke()

          // Text
          ctx.fillStyle = item.config.color
          ctx.fillText(labelStr, pillX + padX, pillY + 10.5)

          ctx.restore()
        })
      }
    }

    // E. Render Calibrated Quant Forecast Cone (50%/80%/95% EWMA Fat-Tail) + Upcoming Macro News Markers
    if (forecast && visibility.forecastCone && forecast.cone_points.length > 0) {
      const points = forecast.cone_points
      const isBull = forecast.predicted_trend === 'BULLISH'
      const isBear = forecast.predicted_trend === 'BEARISH'
      const rgb = isBull ? '16, 185, 129' : isBear ? '244, 63, 94' : '240, 185, 11'
      const strokeHex = isBull ? '#10b981' : isBear ? '#f43f5e' : '#f0b90b'

      const drawBand = (
        getUpper: (pt: typeof points[number]) => number | null | undefined,
        getLower: (pt: typeof points[number]) => number | null | undefined,
        fillStyle: string
      ) => {
        ctx.beginPath()
        let first = true
        points.forEach((pt) => {
          const uv = getUpper(pt)
          if (uv == null) return
          const coord = resolveCoord(pt.time, uv)
          if (coord) {
            if (first) { ctx.moveTo(coord.x, coord.y); first = false }
            else { ctx.lineTo(coord.x, coord.y) }
          }
        })
        for (let i = points.length - 1; i >= 0; i--) {
          const lv = getLower(points[i])
          if (lv == null) continue
          const coord = resolveCoord(points[i].time, lv)
          if (coord) ctx.lineTo(coord.x, coord.y)
        }
        if (!first) {
          ctx.closePath()
          ctx.fillStyle = fillStyle
          ctx.fill()
        }
      }

      // 95% Outer Fat-Tail Cone, 80% Primary Cone, and 50% Inner Core
      drawBand((pt) => pt.upper_bound_95, (pt) => pt.lower_bound_95, `rgba(${rgb}, 0.07)`)
      drawBand((pt) => pt.upper_bound_80, (pt) => pt.lower_bound_80, `rgba(${rgb}, 0.14)`)
      drawBand((pt) => pt.upper_bound_50, (pt) => pt.lower_bound_50, `rgba(${rgb}, 0.18)`)

      // Expected Trajectory Path Line
      ctx.beginPath()
      ctx.setLineDash([4, 3])
      ctx.strokeStyle = strokeHex
      ctx.lineWidth = 2
      let firstPoint = true
      points.forEach((pt) => {
        const coord = resolveCoord(pt.time, pt.expected_price)
        if (coord) {
          if (firstPoint) { ctx.moveTo(coord.x, coord.y); firstPoint = false }
          else { ctx.lineTo(coord.x, coord.y) }
        }
      })
      ctx.stroke()
      ctx.setLineDash([])

      // Target Zone (+0.8s) & Invalidation Zone (-0.8s) horizontal guide lines when directional conviction active
      if ((isBull || isBear) && forecast.target_price_zone && forecast.invalidation_price_zone) {
        const cStart = resolveCoord(points[0].time, points[0].expected_price)
        const cEnd = resolveCoord(points[points.length - 1].time, points[points.length - 1].expected_price)
        const yTgt = series.priceToCoordinate(forecast.target_price_zone)
        const yInv = series.priceToCoordinate(forecast.invalidation_price_zone)
        if (cStart && cEnd) {
          if (yTgt !== null) {
            ctx.beginPath()
            ctx.setLineDash([3, 3])
            ctx.strokeStyle = 'rgba(16, 185, 129, 0.75)'
            ctx.lineWidth = 1.2
            ctx.moveTo(cStart.x, yTgt)
            ctx.lineTo(cEnd.x, yTgt)
            ctx.stroke()
            ctx.setLineDash([])
            ctx.fillStyle = '#34d399'
            ctx.font = 'bold 9.5px monospace'
            ctx.fillText(`TGT $${formatPrice(forecast.target_price_zone)}`, cEnd.x + 6, yTgt + 3)
          }
          if (yInv !== null) {
            ctx.beginPath()
            ctx.setLineDash([3, 3])
            ctx.strokeStyle = 'rgba(244, 63, 94, 0.75)'
            ctx.lineWidth = 1.2
            ctx.moveTo(cStart.x, yInv)
            ctx.lineTo(cEnd.x, yInv)
            ctx.stroke()
            ctx.setLineDash([])
            ctx.fillStyle = '#fb7185'
            ctx.font = 'bold 9.5px monospace'
            ctx.fillText(`INV $${formatPrice(forecast.invalidation_price_zone)}`, cEnd.x + 6, yInv + 3)
          }
        }
      }

      // Upcoming Macro News Vertical Markers inside Forecast Horizon (FOMC / CPI / NFP)
      const horizonStartTs = points[0].time
      const horizonEndTs = points[points.length - 1].time
      const inHorizonEvs = (forecast.upcoming_events || []).filter(
        (ev) => ev.timestamp >= horizonStartTs - 3600 && ev.timestamp <= horizonEndTs + 3600
      )
      inHorizonEvs.slice(0, 3).forEach((ev, evIdx) => {
        const refPt = points.reduce((best, cur) =>
          Math.abs(cur.time - ev.timestamp) < Math.abs(best.time - ev.timestamp) ? cur : best
        , points[0])
        const evCoord = resolveCoord(refPt.time, refPt.upper_bound_95)
        const evLow = resolveCoord(refPt.time, refPt.lower_bound_95)
        if (evCoord && evLow) {
          const isHigh = ev.impact === 'HIGH'
          ctx.save()
          ctx.beginPath()
          ctx.setLineDash([4, 4])
          ctx.strokeStyle = isHigh ? 'rgba(251, 191, 36, 0.85)' : 'rgba(56, 189, 248, 0.65)'
          ctx.lineWidth = 1.3
          ctx.moveTo(evCoord.x, Math.max(18, evCoord.y - 24))
          ctx.lineTo(evCoord.x, Math.min(height - 20, evLow.y + 14))
          ctx.stroke()
          ctx.setLineDash([])

          const label = `⚡ ${ev.short_label || 'NEWS'} ${ev.hours_away != null ? `${ev.hours_away}j` : ''}`.trim()
          ctx.font = 'bold 9.5px monospace'
          const tw = ctx.measureText(label).width
          const bx = Math.max(6, Math.min(width - tw - 78, evCoord.x - tw / 2 - 5))
          const by = Math.max(12, evCoord.y - 36 - evIdx * 18)
          ctx.fillStyle = isHigh ? 'rgba(120, 53, 15, 0.92)' : 'rgba(12, 74, 110, 0.90)'
          ctx.strokeStyle = isHigh ? '#fbbf24' : '#38bdf8'
          ctx.lineWidth = 1
          ctx.fillRect(bx, by, tw + 10, 16)
          ctx.strokeRect(bx, by, tw + 10, 16)
          ctx.fillStyle = isHigh ? '#fef3c7' : '#e0f2fe'
          ctx.fillText(label, bx + 5, by + 11)
          ctx.restore()
        }
      })

      // End forecast badge (with calibrated probability & tier!)
      const lastPt = points[points.length - 1]
      const endCoord = resolveCoord(lastPt.time, lastPt.expected_price)
      if (endCoord) {
        ctx.fillStyle = strokeHex
        ctx.beginPath()
        ctx.arc(endCoord.x, endCoord.y, 4, 0, Math.PI * 2)
        ctx.fill()

        const probTag =
          forecast.forecast_probability != null && forecast.conviction_tier && forecast.conviction_tier !== 'NEUTRAL'
            ? ` (${forecast.forecast_probability.toFixed(0)}%)`
            : ''
        const endTxt = `$${formatPrice(lastPt.expected_price)}${probTag}`
        ctx.font = 'bold 10px monospace'
        const tw = ctx.measureText(endTxt).width
        ctx.fillStyle = '#111620'
        ctx.fillRect(endCoord.x + 8, endCoord.y - 10, tw + 10, 20)
        ctx.strokeStyle = strokeHex
        ctx.strokeRect(endCoord.x + 8, endCoord.y - 10, tw + 10, 20)
        ctx.fillStyle = strokeHex
        ctx.fillText(endTxt, endCoord.x + 13, endCoord.y + 4)
      }
    }

    // E2. Render Historical 1-Year Forecast Backtest Verification Markers (✅ Right / ❌ Wrong)
    if (forecastMarkers && forecastMarkers.length > 0) {
      forecastMarkers.forEach((mk) => {
        const coord = resolveCoord(mk.time, mk.price)
        if (!coord || coord.x < 10 || coord.x > width - 65) return
        const isRight = mk.outcome === 'RIGHT'
        const yOff = mk.direction === 'BULLISH' ? 14 : -14
        const cy = Math.max(14, Math.min(height - 14, coord.y + yOff))
        ctx.save()
        ctx.beginPath()
        ctx.arc(coord.x, cy, 7, 0, Math.PI * 2)
        ctx.fillStyle = isRight ? 'rgba(16, 185, 129, 0.90)' : 'rgba(244, 63, 94, 0.90)'
        ctx.fill()
        ctx.strokeStyle = '#0b0e14'
        ctx.lineWidth = 1.5
        ctx.stroke()
        ctx.fillStyle = '#ffffff'
        ctx.font = 'bold 9px sans-serif'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(isRight ? '✓' : '✕', coord.x, cy + 0.5)
        ctx.restore()
      })
    }

    // F. Render Forecast Scenarios Paths & Targets
    if (forecast && visibility.forecastScenarios && forecast.scenarios) {
      forecast.scenarios.forEach((sc) => {
        if (sc.path && sc.path.length >= 2) {
          ctx.beginPath()
          ctx.strokeStyle = sc.name.includes('Bullish') ? 'rgba(0, 192, 135, 0.7)' : 'rgba(246, 70, 93, 0.7)'
          ctx.lineWidth = 1.5
          ctx.setLineDash([3, 3])

          let started = false
          sc.path.forEach((pt) => {
            const coord = resolveCoord(pt.time, pt.price)
            if (coord) {
              if (!started) { ctx.moveTo(coord.x, coord.y); started = true }
              else { ctx.lineTo(coord.x, coord.y) }
            }
          })
          if (started) ctx.stroke()
          ctx.setLineDash([])
        }
      })
    }

    // F2. Render Valid Entry Box Area (Position Box: Entry Zone, TP Green Box, SL Red Box, R:R Badge)
    // CRITICAL: Strictly draw ONLY when a setup is genuinely VALID (is_valid === true && R:R >= 1.5 && status === 'VALID_ENTRY')
    // NEVER force or draw fallback boxes when setups are invalid (LOW_RR, COUNTER_TREND, etc.)!
    if (forecast && visibility.entryBoxes && Array.isArray(forecast.scenarios) && forecast.scenarios.length > 0) {
      const validSetups = forecast.scenarios.filter(
        (s) => s && s.is_valid === true && (s.risk_reward_ratio || 0) >= 1.5 && s.status === 'VALID_ENTRY'
      )

      // If no valid setup exists, DRAW NOTHING! (Do not force an entry box!)
      if (validSetups.length > 0) {
        validSetups.slice(0, 1).forEach((sc) => {
        const isLocked = Boolean(sc.id?.startsWith('locked_') || sc.name?.includes('[POSISI AKTIF]') || sc.name?.includes('[TERKUNCI]'))
        const isLong = sc.direction === 'LONG' || sc.name.toLowerCase().includes('bullish')
        const currentCandle = candles.length > 0 ? candles[candles.length - 1] : null
        const entryPrice = Number(sc.entry_price || (currentCandle ? currentCandle.close : 0))
        if (!Number.isFinite(entryPrice) || entryPrice <= 0) return

        let targetPrice = Number(sc.target_price || 0)
        let invalidationPrice = Number(sc.invalidation_price || 0)
        if (!Number.isFinite(targetPrice) || targetPrice <= 0) {
          targetPrice = isLong ? entryPrice * 1.03 : entryPrice * 0.97
        }
        if (!Number.isFinite(invalidationPrice) || invalidationPrice <= 0) {
          invalidationPrice = isLong ? entryPrice * 0.985 : entryPrice * 1.015
        }
        const startTime = sc.entry_time || (currentCandle ? currentCandle.time : 0)

        // Live Invalidation Check for uncommitted setup forecasts:
        // (Jika bukan posisi aktif terkunci, candle yang close menembus SL akan menghapus box)
        if (!isLocked && currentCandle) {
          if (isLong && currentCandle.close <= invalidationPrice) return
          if (!isLong && currentCandle.close >= invalidationPrice) return
        }

        // End time diproyeksikan dari candle saat ini ke masa depan (agar box membentang mulus dari entry ke horizon)
        const timeStep = candles.length > 1 ? (candles[1].time - candles[0].time) : 900
        const projectionHorizon = forecast.horizon_candles || 15

        // Titik awal box: jika entry_time adalah candle terbaru, mundurkan 6-8 bar agar
        // box membungkus candle pemicu entry secara rapi, tidak mengambang sendirian di area kosong sebelah kanan
        let effectiveStartTime = sc.entry_time || (currentCandle ? currentCandle.time : 0)
        if (currentCandle && effectiveStartTime >= currentCandle.time) {
          effectiveStartTime = Math.max(candles[0].time, currentCandle.time - 6 * timeStep)
        }

        const futureTime = (currentCandle ? currentCandle.time : effectiveStartTime) + (timeStep * projectionHorizon)
        const pathEndTime = (sc.path && sc.path.length > 0) ? sc.path[sc.path.length - 1].time : 0
        const endTime = Math.max(futureTime, pathEndTime)

        const pStart = resolveCoord(effectiveStartTime, entryPrice)
        const pEnd = resolveCoord(endTime, entryPrice)
        const yEntry = series.priceToCoordinate(entryPrice)
        const yTarget = series.priceToCoordinate(targetPrice)
        const yStop = series.priceToCoordinate(invalidationPrice)

        if (!pStart || yEntry === null || yTarget === null || yStop === null) return

        // Batasi batas horizontal maksimum agar tidak menembus sumbu harga (priceScale) di sisi kanan
        const maxChartX = Math.max(20, width - 68)
        const startX = Math.max(6, pStart.x)

        // Beri alokasi ruang di sebelah kanan luar box untuk label/badge TP, Entry, dan SL
        const estimatedBadgeW = 120
        const maxBoxEndX = Math.max(startX + 35, maxChartX - estimatedBadgeW - 12)
        const rawEndX = pEnd ? Math.max(startX + 50, pEnd.x) : startX + 160
        const endX = Math.min(maxBoxEndX, Math.max(startX + 35, rawEndX))
        const boxWidth = Math.max(20, endX - startX)

        if (startX >= maxChartX || startX + boxWidth < 0) return

        // 1. Take Profit Box (Green Zone)
        const tpY = Math.min(yEntry, yTarget)
        const tpHeight = Math.max(4, Math.abs(yEntry - yTarget))
        ctx.fillStyle = 'rgba(0, 192, 135, 0.16)'
        ctx.strokeStyle = '#00c087'
        ctx.lineWidth = 1.5

        ctx.fillRect(startX, tpY, boxWidth, tpHeight)
        ctx.strokeRect(startX, tpY, boxWidth, tpHeight)

        // 2. Stop Loss Box (Red Zone)
        const slY = Math.min(yEntry, yStop)
        const slHeight = Math.max(4, Math.abs(yEntry - yStop))
        ctx.fillStyle = 'rgba(246, 70, 93, 0.16)'
        ctx.strokeStyle = '#f6465d'
        ctx.lineWidth = 1.5

        ctx.fillRect(startX, slY, boxWidth, slHeight)
        ctx.strokeRect(startX, slY, boxWidth, slHeight)

        // 3. Optional Entry Zone Buffer (High - Low bounds if available)
        if (sc.entry_zone_high && sc.entry_zone_low && sc.entry_zone_high > sc.entry_zone_low) {
          const yZh = series.priceToCoordinate(sc.entry_zone_high)
          const yZl = series.priceToCoordinate(sc.entry_zone_low)
          if (yZh !== null && yZl !== null) {
            const zTop = Math.min(yZh, yZl)
            const zHeight = Math.max(3, Math.abs(yZh - yZl))
            ctx.fillStyle = 'rgba(56, 189, 248, 0.15)'
            ctx.strokeStyle = '#38bdf8'
            ctx.lineWidth = 1
            ctx.setLineDash([3, 3])
            ctx.fillRect(startX, zTop, boxWidth, zHeight)
            ctx.strokeRect(startX, zTop, boxWidth, zHeight)
            ctx.setLineDash([])
          }
        }

        // 4. Center Entry Divider Line
        ctx.beginPath()
        ctx.strokeStyle = '#38bdf8'
        ctx.lineWidth = 2
        ctx.moveTo(startX, yEntry)
        ctx.lineTo(startX + boxWidth, yEntry)
        ctx.stroke()

        // 5. Badges & Text Labels (Di Kanan Luar Kotak / TradingView Style)
        const profitPct = Math.abs(((targetPrice - entryPrice) / entryPrice) * 100)
        const lossPct = Math.abs(((invalidationPrice - entryPrice) / entryPrice) * 100)

        ctx.save()
        ctx.font = 'bold 9.5px Inter, monospace'

        const isCompact = width < 520
        const tpLabel = isCompact
          ? `TP: $${formatPrice(targetPrice)} (+${profitPct.toFixed(1)}%)`
          : `TP: $${formatPrice(targetPrice)} (+${profitPct.toFixed(2)}%)`

        const slLabel = isCompact
          ? `SL: $${formatPrice(invalidationPrice)} (-${lossPct.toFixed(1)}%)`
          : `SL: $${formatPrice(invalidationPrice)} (-${lossPct.toFixed(2)}%)`

        const isPending = sc.name?.includes('Pending') || sc.name?.includes('PENDING') || sc.status === 'PENDING_LIMIT'
        const entryText = isLocked
          ? (isPending
              ? `⏳ LIMIT ${isLong ? 'BUY' : 'SELL'}: $${formatPrice(entryPrice)} (PENDING)`
              : `🔒 ${isLong ? 'BUY' : 'SELL'}: $${formatPrice(entryPrice)}`)
          : `ENTRY: $${formatPrice(entryPrice)}${isCompact ? '' : ` (1:${sc.risk_reward_ratio})`}`

        // Hitung Y posisi vertikal masing-masing badge di kanan luar kotak
        // Agar sejajar dengan level harga masing-masing dan tidak saling bertumpuk
        const minGap = 18
        let tpBadgeY: number = Number(yTarget)
        let entryBadgeY: number = Number(yEntry)
        let slBadgeY: number = Number(yStop)

        if (isLong) {
          // LONG: yTarget < yEntry < yStop (karena koordinat Y canvas 0 di atas)
          if (entryBadgeY - tpBadgeY < minGap) {
            tpBadgeY = entryBadgeY - minGap
          }
          if (slBadgeY - entryBadgeY < minGap) {
            slBadgeY = entryBadgeY + minGap
          }
        } else {
          // SHORT: yStop < yEntry < yTarget
          if (entryBadgeY - slBadgeY < minGap) {
            slBadgeY = entryBadgeY - minGap
          }
          if (tpBadgeY - entryBadgeY < minGap) {
            tpBadgeY = entryBadgeY + minGap
          }
        }

        // Clamp agar tidak keluar dari batas canvas atas dan bawah
        const chartTop = 10
        const chartBottom = height - 25
        tpBadgeY = Math.max(chartTop, Math.min(chartBottom, tpBadgeY))
        entryBadgeY = Math.max(chartTop, Math.min(chartBottom, entryBadgeY))
        slBadgeY = Math.max(chartTop, Math.min(chartBottom, slBadgeY))

        // Helper untuk menggambar rounded pill badge DI KANAN LUAR KOTAK
        const drawSetupBadge = (
          text: string,
          yCenter: number,
          levelY: number,
          textColor: string,
          borderColor: string,
          bgColor = 'rgba(11, 15, 25, 0.94)'
        ) => {
          const textW = ctx.measureText(text).width
          const padX = 6
          const badgeW = textW + padX * 2
          const badgeH = 16

          // Posisi horizontal: PASTI DI KANAN LUAR KOTAK (endX + 8)
          let bX = endX + 8

          // Proteksi: jangan sampai melewati sumbu harga di sisi kanan canvas
          if (bX + badgeW > maxChartX - 2) {
            bX = Math.max(startX + 4, maxChartX - badgeW - 2)
          }

          const bY = yCenter - badgeH / 2

          // Connector line dari ujung kanan kotak (endX, levelY) ke badge luar kotak (bX, yCenter)
          if (bX > endX) {
            ctx.beginPath()
            ctx.strokeStyle = borderColor
            ctx.lineWidth = 1.2
            ctx.moveTo(endX, levelY)
            ctx.lineTo(bX - 2, yCenter)
            ctx.stroke()
          }

          // Background pill
          ctx.fillStyle = bgColor
          ctx.strokeStyle = borderColor
          ctx.lineWidth = 1.2
          ctx.beginPath()
          if (typeof (ctx as any).roundRect === 'function') {
            ;(ctx as any).roundRect(bX, bY, badgeW, badgeH, 3)
          } else {
            ctx.rect(bX, bY, badgeW, badgeH)
          }
          ctx.fill()
          ctx.stroke()

          // Text inside badge
          ctx.textAlign = 'left'
          ctx.fillStyle = textColor
          ctx.fillText(text, bX + padX, bY + 11.5)
        }

        // Gambar ketiga badge secara terpisah di kanan luar kotak
        drawSetupBadge(tpLabel, tpBadgeY, yTarget, '#00c087', '#00c087')
        drawSetupBadge(entryText, entryBadgeY, yEntry, '#38bdf8', '#38bdf8')
        drawSetupBadge(slLabel, slBadgeY, yStop, '#f6465d', '#f6465d')

        ctx.restore()
      })
      }
    }

    // G. Render Manual Drawings
    drawings.forEach((d) => {
      // 1. Trendline
      if (d.type === 'trendline' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          ctx.save()
          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.lineWidth = d.lineWidth || 2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          if (d.id === selectedDrawingId || d.id === hoveredDrawingId) {
            ctx.shadowColor = d.color || '#38bdf8'
            ctx.shadowBlur = 6
          }
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 2. Ray (One-directional infinite line to future)
      else if (d.type === 'ray' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          ctx.save()
          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.lineWidth = d.lineWidth || 2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          if (d.id === selectedDrawingId || d.id === hoveredDrawingId) {
            ctx.shadowColor = d.color || '#38bdf8'
            ctx.shadowBlur = 6
          }
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          const dx = p2.x - p1.x
          const dy = p2.y - p1.y
          ctx.lineTo(p1.x + 50 * dx, p1.y + 50 * dy)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 3. Info line (Trendline with quantitative data card)
      else if (d.type === 'info_line' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          ctx.save()
          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.lineWidth = d.lineWidth || 2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()
          ctx.restore()

          const deltaP = d.points[1].price - d.points[0].price
          const deltaPct = (deltaP / (d.points[0].price || 1)) * 100
          const timeSecs = Math.abs(d.points[1].time - d.points[0].time)
          const days = Math.floor(timeSecs / 86400)
          const hours = Math.floor((timeSecs % 86400) / 3600)
          const mins = Math.floor((timeSecs % 3600) / 60)
          const timeStr = days > 0 ? `${days}d ${hours}h` : hours > 0 ? `${hours}h ${mins}m` : `${mins}m`
          const angleDeg = (Math.atan2(-(p2.y - p1.y), p2.x - p1.x) * 180 / Math.PI).toFixed(1)

          const midX = (p1.x + p2.x) / 2
          const midY = (p1.y + p2.y) / 2
          const badgeW = 150
          const badgeH = 34

          ctx.save()
          ctx.fillStyle = '#161a25'
          ctx.strokeStyle = deltaP >= 0 ? '#00c087' : '#f6465d'
          ctx.lineWidth = 1.2
          ctx.beginPath()
          ctx.rect(midX - badgeW / 2, midY - badgeH - 8, badgeW, badgeH)
          ctx.fill()
          ctx.stroke()

          ctx.fillStyle = deltaP >= 0 ? '#00c087' : '#f6465d'
          ctx.font = 'bold 9.5px monospace'
          ctx.fillText(`Δ: ${deltaP >= 0 ? '+' : ''}${formatPrice(deltaP)} (${deltaPct >= 0 ? '+' : ''}${deltaPct.toFixed(2)}%)`, midX - badgeW / 2 + 6, midY - badgeH + 6)
          ctx.fillStyle = '#94a3b8'
          ctx.font = '8.5px monospace'
          ctx.fillText(`${timeStr} | ∠ ${angleDeg}°`, midX - badgeW / 2 + 6, midY - badgeH + 19)
          ctx.restore()
        }
      }
      // 4. Extended line (Infinite in both directions)
      else if (d.type === 'extended_line' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          ctx.save()
          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.lineWidth = d.lineWidth || 2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          if (d.id === selectedDrawingId || d.id === hoveredDrawingId) {
            ctx.shadowColor = d.color || '#38bdf8'
            ctx.shadowBlur = 6
          }
          ctx.beginPath()
          const dx = p2.x - p1.x
          const dy = p2.y - p1.y
          ctx.moveTo(p1.x - 50 * dx, p1.y - 50 * dy)
          ctx.lineTo(p2.x + 50 * dx, p2.y + 50 * dy)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 5. Trend angle
      else if (d.type === 'trend_angle' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          ctx.save()
          ctx.strokeStyle = d.color || '#f0b90b'
          ctx.lineWidth = d.lineWidth || 2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()

          ctx.setLineDash([3, 2])
          ctx.strokeStyle = '#64748b'
          ctx.lineWidth = 1
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p1.x + 40, p1.y)
          ctx.stroke()

          const angleRad = Math.atan2(-(p2.y - p1.y), p2.x - p1.x)
          const degText = `${(angleRad * 180 / Math.PI).toFixed(1)}°`
          ctx.setLineDash([])
          ctx.strokeStyle = d.color || '#f0b90b'
          ctx.beginPath()
          ctx.arc(p1.x, p1.y, 22, 0, -angleRad, angleRad > 0)
          ctx.stroke()

          ctx.fillStyle = d.color || '#f0b90b'
          ctx.font = 'bold 9.5px monospace'
          ctx.fillText(degText, p1.x + 28, p1.y - 6)
          ctx.restore()
        }
      }
      // 6. Horizontal line (Full screen horizontal at fixed price)
      else if (d.type === 'horizontal_line' && d.points.length >= 1) {
        const p = resolveCoord(d.points[0].time, d.points[0].price)
        if (p) {
          ctx.save()
          ctx.strokeStyle = d.color || '#f59e0b'
          ctx.lineWidth = d.lineWidth || 1.5
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [5, 4])
          ctx.beginPath()
          ctx.moveTo(0, p.y)
          ctx.lineTo(width - 65, p.y)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.fillStyle = d.color || '#f59e0b'
          ctx.fillRect(width - 64, p.y - 9, 62, 18)
          ctx.fillStyle = '#000000'
          ctx.font = 'bold 9.5px monospace'
          ctx.fillText(`$${formatPrice(d.points[0].price)}`, width - 60, p.y + 3)
          ctx.restore()
        }
      }
      // 7. Horizontal ray (Starts at point, extends right to future)
      else if (d.type === 'horizontal_ray' && d.points.length >= 1) {
        const p = resolveCoord(d.points[0].time, d.points[0].price)
        if (p) {
          ctx.save()
          ctx.strokeStyle = d.color || '#f59e0b'
          ctx.lineWidth = d.lineWidth || 1.5
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [5, 4])
          ctx.beginPath()
          ctx.moveTo(p.x, p.y)
          ctx.lineTo(width - 65, p.y)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.fillStyle = '#ffffff'
          ctx.beginPath()
          ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2)
          ctx.fill()

          ctx.fillStyle = d.color || '#f59e0b'
          ctx.fillRect(width - 64, p.y - 9, 62, 18)
          ctx.fillStyle = '#000000'
          ctx.font = 'bold 9.5px monospace'
          ctx.fillText(`$${formatPrice(d.points[0].price)}`, width - 60, p.y + 3)
          ctx.restore()
        }
      }
      // 8. Vertical line (Full height vertical line at timestamp)
      else if (d.type === 'vertical_line' && d.points.length >= 1) {
        const p = resolveCoord(d.points[0].time, d.points[0].price)
        if (p) {
          ctx.save()
          ctx.strokeStyle = d.color || '#a855f7'
          ctx.lineWidth = d.lineWidth || 1.5
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [5, 4])
          ctx.beginPath()
          ctx.moveTo(p.x, 0)
          ctx.lineTo(p.x, height - 22)
          ctx.stroke()
          ctx.setLineDash([])

          const date = new Date(d.points[0].time * 1000)
          const dateStr = `${date.getHours().toString().padStart(2, '0')}:${date.getMinutes().toString().padStart(2, '0')}`
          ctx.fillStyle = d.color || '#a855f7'
          ctx.fillRect(p.x - 22, height - 20, 44, 16)
          ctx.fillStyle = '#ffffff'
          ctx.font = 'bold 9px monospace'
          ctx.fillText(dateStr, p.x - 14, height - 8)

          ctx.fillStyle = '#ffffff'
          ctx.beginPath()
          ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2)
          ctx.fill()
          ctx.restore()
        }
      }
      // 9. Crossline (Simultaneous horizontal & vertical crosshair)
      else if (d.type === 'crossline' && d.points.length >= 1) {
        const p = resolveCoord(d.points[0].time, d.points[0].price)
        if (p) {
          ctx.save()
          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.lineWidth = d.lineWidth || 1.2
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [4, 3])
          ctx.beginPath()
          ctx.moveTo(0, p.y)
          ctx.lineTo(width - 65, p.y)
          ctx.moveTo(p.x, 0)
          ctx.lineTo(p.x, height - 22)
          ctx.stroke()
          ctx.setLineDash([])

          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.fillStyle = 'rgba(56, 189, 248, 0.3)'
          ctx.beginPath()
          ctx.arc(p.x, p.y, 4, 0, Math.PI * 2)
          ctx.fill()
          ctx.stroke()

          ctx.fillStyle = d.color || '#38bdf8'
          ctx.fillRect(width - 64, p.y - 9, 62, 18)
          ctx.fillStyle = '#000000'
          ctx.font = 'bold 9.5px monospace'
          ctx.fillText(`$${formatPrice(d.points[0].price)}`, width - 60, p.y + 3)
          ctx.restore()
        }
      }
      // 10. Parallel channel (Base trendline, parallel boundary, dashed 50% midline, and shaded fill)
      else if (d.type === 'parallel_channel' && d.points.length >= 3) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        const p3 = resolveCoord(d.points[2].time, d.points[2].price)
        if (p1 && p2 && p3) {
          const dx = p2.x - p1.x
          const dy = p2.y - p1.y
          const baseLineYAtP3 = p1.y + (dx !== 0 ? (dy / dx) * (p3.x - p1.x) : 0)
          const offset = p3.y - baseLineYAtP3

          ctx.save()
          const chanColor = d.color || '#38bdf8'
          const chanWidth = d.lineWidth || 1.8
          ctx.fillStyle = chanColor.startsWith('#') ? `${chanColor}20` : 'rgba(56, 189, 248, 0.12)'
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.lineTo(p2.x, p2.y + offset)
          ctx.lineTo(p1.x, p1.y + offset)
          ctx.closePath()
          ctx.fill()

          ctx.strokeStyle = chanColor
          ctx.lineWidth = chanWidth
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()

          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y + offset)
          ctx.lineTo(p2.x, p2.y + offset)
          ctx.stroke()

          ctx.setLineDash([4, 3])
          ctx.strokeStyle = '#94a3b8'
          ctx.lineWidth = 1
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y + offset / 2)
          ctx.lineTo(p2.x, p2.y + offset / 2)
          ctx.stroke()
          ctx.restore()

          ctx.fillStyle = '#ffffff'
          ctx.beginPath()
          ctx.arc(p1.x, p1.y, 3, 0, Math.PI * 2)
          ctx.arc(p2.x, p2.y, 3, 0, Math.PI * 2)
          ctx.arc(p3.x, p3.y, 3, 0, Math.PI * 2)
          ctx.fill()
        }
      }
      // 11. Regression trend
      else if (d.type === 'regression_trend' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          const xStart = Math.min(p1.x, p2.x)
          const xEnd = Math.max(p1.x, p2.x)
          const bandHeight = Math.max(Math.abs(p2.y - p1.y), 24)

          ctx.save()
          ctx.fillStyle = 'rgba(168, 85, 247, 0.12)'
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y - bandHeight)
          ctx.lineTo(p2.x, p2.y - bandHeight)
          ctx.lineTo(p2.x, p2.y + bandHeight)
          ctx.lineTo(p1.x, p1.y + bandHeight)
          ctx.closePath()
          ctx.fill()

          ctx.strokeStyle = '#a855f7'
          ctx.lineWidth = 1.8
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()

          ctx.strokeStyle = '#c084fc'
          ctx.setLineDash([3, 2])
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y - bandHeight)
          ctx.lineTo(p2.x, p2.y - bandHeight)
          ctx.moveTo(p1.x, p1.y + bandHeight)
          ctx.lineTo(p2.x, p2.y + bandHeight)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 12. Flat top/bottom
      else if (d.type === 'flat_top_bottom' && d.points.length >= 3) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        const p3 = resolveCoord(d.points[2].time, d.points[2].price)
        if (p1 && p2 && p3) {
          ctx.save()
          ctx.fillStyle = 'rgba(240, 185, 11, 0.12)'
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.lineTo(p2.x, p3.y)
          ctx.lineTo(p1.x, p3.y)
          ctx.closePath()
          ctx.fill()

          ctx.strokeStyle = '#f0b90b'
          ctx.lineWidth = 1.8
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()

          ctx.strokeStyle = '#38bdf8'
          ctx.beginPath()
          ctx.moveTo(p1.x, p3.y)
          ctx.lineTo(p2.x, p3.y)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 13. Disjoint channel
      else if (d.type === 'disjoint_channel' && d.points.length >= 3) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        const p3 = resolveCoord(d.points[2].time, d.points[2].price)
        if (p1 && p2 && p3) {
          ctx.save()
          ctx.fillStyle = 'rgba(56, 189, 248, 0.1)'
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.lineTo(p2.x, p3.y)
          ctx.lineTo(p1.x, p3.y - (p2.y - p1.y) * 0.5)
          ctx.closePath()
          ctx.fill()

          ctx.strokeStyle = '#38bdf8'
          ctx.lineWidth = 1.8
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(p2.x, p2.y)
          ctx.stroke()

          ctx.beginPath()
          ctx.moveTo(p1.x, p3.y - (p2.y - p1.y) * 0.5)
          ctx.lineTo(p2.x, p3.y)
          ctx.stroke()
          ctx.restore()
        }
      }
      // 14. Pitchforks (Andrews, Schiff, Modified Schiff, Inside Pitchfork)
      else if (
        (d.type === 'pitchfork' ||
         d.type === 'schiff_pitchfork' ||
         d.type === 'modified_schiff' ||
         d.type === 'inside_pitchfork') &&
        d.points.length >= 3
      ) {
        let p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        const p3 = resolveCoord(d.points[2].time, d.points[2].price)
        if (p1 && p2 && p3) {
          if (d.type === 'schiff_pitchfork') {
            p1 = { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 }
          } else if (d.type === 'modified_schiff') {
            p1 = { x: p1.x + (p2.x - p1.x) * 0.5, y: p1.y + (p2.y - p1.y) * 0.5 }
          } else if (d.type === 'inside_pitchfork') {
            p1 = { x: (p2.x + p3.x) / 2, y: (p2.y + p3.y) / 2 }
          }

          const midX = (p2.x + p3.x) / 2
          const midY = (p2.y + p3.y) / 2
          const dx = midX - p1.x
          const dy = midY - p1.y

          const projLen = Math.max(width - p1.x, 240)
          const scale = dx !== 0 ? projLen / Math.abs(dx) : 1
          const endMidX = p1.x + dx * scale
          const endMidY = p1.y + dy * scale

          const endUpperX = p2.x + dx * scale
          const endUpperY = p2.y + dy * scale

          const endLowerX = p3.x + dx * scale
          const endLowerY = p3.y + dy * scale

          ctx.save()
          ctx.fillStyle = 'rgba(56, 189, 248, 0.08)'
          ctx.beginPath()
          ctx.moveTo(p2.x, p2.y)
          ctx.lineTo(endUpperX, endUpperY)
          ctx.lineTo(endLowerX, endLowerY)
          ctx.lineTo(p3.x, p3.y)
          ctx.closePath()
          ctx.fill()

          ctx.setLineDash([3, 3])
          ctx.strokeStyle = '#64748b'
          ctx.lineWidth = 1
          ctx.beginPath()
          ctx.moveTo(p2.x, p2.y)
          ctx.lineTo(p3.x, p3.y)
          ctx.stroke()

          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          ctx.lineWidth = d.lineWidth || 1.8
          ctx.strokeStyle = d.color || '#f0b90b'
          ctx.beginPath()
          ctx.moveTo(p1.x, p1.y)
          ctx.lineTo(endMidX, endMidY)
          ctx.stroke()

          ctx.strokeStyle = d.color || '#38bdf8'
          ctx.beginPath()
          ctx.moveTo(p2.x, p2.y)
          ctx.lineTo(endUpperX, endUpperY)
          ctx.moveTo(p3.x, p3.y)
          ctx.lineTo(endLowerX, endLowerY)
          ctx.stroke()
          ctx.restore()

          ctx.fillStyle = '#ffffff'
          ctx.beginPath()
          ctx.arc(p1.x, p1.y, 3, 0, Math.PI * 2)
          ctx.arc(p2.x, p2.y, 3, 0, Math.PI * 2)
          ctx.arc(p3.x, p3.y, 3, 0, Math.PI * 2)
          ctx.fill()
        }
      }
      // 15. Rectangle
      else if (d.type === 'rectangle' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          const rx = Math.min(p1.x, p2.x)
          const ry = Math.min(p1.y, p2.y)
          const rw = Math.abs(p2.x - p1.x)
          const rh = Math.abs(p2.y - p1.y)
          const rectColor = d.color || '#38bdf8'
          ctx.fillStyle = rectColor.startsWith('#') ? `${rectColor}26` : 'rgba(56, 189, 248, 0.15)'
          ctx.strokeStyle = rectColor
          ctx.lineWidth = d.lineWidth || 1.5
          ctx.setLineDash(d.lineStyle === 'dashed' ? [6, 4] : d.lineStyle === 'dotted' ? [2, 3] : [])
          ctx.fillRect(rx, ry, rw, rh)
          ctx.strokeRect(rx, ry, rw, rh)
          ctx.setLineDash([])
        }
      }
      // 16. Fibonacci Retracement
      else if (d.type === 'fibonacci' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          const levels = [
            { r: 0.0, label: '0.0%' },
            { r: 0.236, label: '23.6%' },
            { r: 0.382, label: '38.2%' },
            { r: 0.5, label: '50.0%' },
            { r: 0.618, label: '61.8%' },
            { r: 0.786, label: '78.6%' },
            { r: 1.0, label: '100.0%' }
          ]
          const priceDiff = d.points[1].price - d.points[0].price
          levels.forEach((lvl) => {
            const price = d.points[0].price + priceDiff * lvl.r
            const y = series.priceToCoordinate(price)
            if (y !== null) {
              ctx.strokeStyle = lvl.r === 0.5 || lvl.r === 0.618 ? '#f59e0b' : '#64748b'
              ctx.lineWidth = lvl.r === 0.618 ? 1.5 : 1
              ctx.beginPath()
              ctx.moveTo(0, y)
              ctx.lineTo(width - 65, y)
              ctx.stroke()
              ctx.fillStyle = ctx.strokeStyle
              ctx.font = '9px monospace'
              ctx.fillText(`${lvl.label} ($${formatPrice(price)})`, 10, y - 3)
            }
          })
        }
      }
      // 17. Measure (Ruler)
      else if (d.type === 'measure' && d.points.length >= 2) {
        const p1 = resolveCoord(d.points[0].time, d.points[0].price)
        const p2 = resolveCoord(d.points[1].time, d.points[1].price)
        if (p1 && p2) {
          const deltaPrice = d.points[1].price - d.points[0].price
          const deltaPct = (deltaPrice / (d.points[0].price || 1)) * 100
          const rx = Math.min(p1.x, p2.x)
          const ry = Math.min(p1.y, p2.y)
          const rw = Math.abs(p2.x - p1.x)
          const rh = Math.abs(p2.y - p1.y)

          ctx.fillStyle = deltaPrice >= 0 ? 'rgba(0, 192, 135, 0.15)' : 'rgba(246, 70, 93, 0.15)'
          ctx.strokeStyle = deltaPrice >= 0 ? '#00c087' : '#f6465d'
          ctx.lineWidth = 1
          ctx.fillRect(rx, ry, rw, rh)
          ctx.strokeRect(rx, ry, rw, rh)

          ctx.fillStyle = '#111620'
          ctx.fillRect(p2.x + 8, p2.y - 15, 125, 30)
          ctx.strokeStyle = ctx.strokeStyle
          ctx.strokeRect(p2.x + 8, p2.y - 15, 125, 30)
          ctx.fillStyle = deltaPrice >= 0 ? '#00c087' : '#f6465d'
          ctx.font = 'bold 10px monospace'
          ctx.fillText(`Δ: ${deltaPrice >= 0 ? '+' : ''}${formatPrice(deltaPrice)} (${deltaPct.toFixed(2)}%)`, p2.x + 12, p2.y)
        }
      }

      // Render prominent anchor handles if this drawing is currently selected
      if (d.id === selectedDrawingId) {
        d.points.forEach((pt, pIdx) => {
          const cp = resolveCoord(pt.time, pt.price)
          if (cp) {
            ctx.save()
            const isHandleHovered = hoveredDrawingId === d.id && hoveredHandleIndex === pIdx
            ctx.shadowColor = 'rgba(0, 0, 0, 0.7)'
            ctx.shadowBlur = 6
            ctx.shadowOffsetY = 1

            ctx.fillStyle = '#ffffff'
            ctx.strokeStyle = isHandleHovered ? '#f0b90b' : (d.color || '#38bdf8')
            ctx.lineWidth = 2.5
            ctx.beginPath()
            ctx.arc(cp.x, cp.y, isHandleHovered ? 6.5 : 4.5, 0, Math.PI * 2)
            ctx.fill()
            ctx.stroke()
            ctx.restore()
          }
        })
      }
    })

    // H. Render active preview while dragging / clicking points
    if (isDrawing && (drawingStart || pendingPoints.length > 0) && currentMouse) {
      const pStartRaw = pendingPoints[0] || drawingStart
      if (pStartRaw) {
        const pStart = resolveCoord(pStartRaw.time, pStartRaw.price) || { x: pStartRaw.x, y: pStartRaw.y }
        if (
          activeTool === 'trendline' ||
          activeTool === 'ray' ||
          activeTool === 'info_line' ||
          activeTool === 'extended_line' ||
          activeTool === 'trend_angle'
        ) {
          ctx.strokeStyle = '#f0b90b'
          ctx.lineWidth = 2
          ctx.setLineDash([4, 2])
          ctx.beginPath()
          ctx.moveTo(pStart.x, pStart.y)
          ctx.lineTo(currentMouse.x, currentMouse.y)
          ctx.stroke()
          ctx.setLineDash([])

          // Info Line live floating preview badge
          if (activeTool === 'info_line') {
            const deltaP = currentMouse.price - pStartRaw.price
            const deltaPct = (deltaP / (pStartRaw.price || 1)) * 100
            const timeSecs = Math.abs(currentMouse.time - pStartRaw.time)
            const days = Math.floor(timeSecs / 86400)
            const hours = Math.floor((timeSecs % 86400) / 3600)
            const mins = Math.floor((timeSecs % 3600) / 60)
            const timeStr = days > 0 ? `${days}d ${hours}h` : hours > 0 ? `${hours}h ${mins}m` : `${mins}m`
            const angleDeg = (Math.atan2(-(currentMouse.y - pStart.y), currentMouse.x - pStart.x) * 180 / Math.PI).toFixed(1)
            const midX = (pStart.x + currentMouse.x) / 2
            const midY = (pStart.y + currentMouse.y) / 2
            const badgeW = 150
            const badgeH = 34

            ctx.save()
            ctx.fillStyle = '#161a25'
            ctx.strokeStyle = deltaP >= 0 ? '#00c087' : '#f6465d'
            ctx.lineWidth = 1.2
            ctx.beginPath()
            ctx.rect(midX - badgeW / 2, midY - badgeH - 8, badgeW, badgeH)
            ctx.fill()
            ctx.stroke()

            ctx.fillStyle = deltaP >= 0 ? '#00c087' : '#f6465d'
            ctx.font = 'bold 9.5px monospace'
            ctx.fillText(`Δ: ${deltaP >= 0 ? '+' : ''}${formatPrice(deltaP)} (${deltaPct >= 0 ? '+' : ''}${deltaPct.toFixed(2)}%)`, midX - badgeW / 2 + 6, midY - badgeH + 6)
            ctx.fillStyle = '#94a3b8'
            ctx.font = '8.5px monospace'
            ctx.fillText(`${timeStr} | ∠ ${angleDeg}°`, midX - badgeW / 2 + 6, midY - badgeH + 19)
            ctx.restore()
          } else if (activeTool === 'trend_angle') {
            // Trend angle live baseline & arc
            ctx.save()
            ctx.setLineDash([3, 2])
            ctx.strokeStyle = '#64748b'
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.moveTo(pStart.x, pStart.y)
            ctx.lineTo(pStart.x + 40, pStart.y)
            ctx.stroke()

            const angleRad = Math.atan2(-(currentMouse.y - pStart.y), currentMouse.x - pStart.x)
            const degText = `${(angleRad * 180 / Math.PI).toFixed(1)}°`
            ctx.setLineDash([])
            ctx.strokeStyle = '#f0b90b'
            ctx.beginPath()
            ctx.arc(pStart.x, pStart.y, 22, 0, -angleRad, angleRad > 0)
            ctx.stroke()

            ctx.fillStyle = '#f0b90b'
            ctx.font = 'bold 9.5px monospace'
            ctx.fillText(degText, pStart.x + 28, pStart.y - 6)
            ctx.restore()
          }
        } else if (
          activeTool === 'parallel_channel' ||
          activeTool === 'flat_top_bottom' ||
          activeTool === 'disjoint_channel'
        ) {
          if (pendingPoints.length <= 1) {
            ctx.strokeStyle = '#f0b90b'
            ctx.lineWidth = 2
            ctx.setLineDash([4, 2])
            ctx.beginPath()
            ctx.moveTo(pStart.x, pStart.y)
            ctx.lineTo(currentMouse.x, currentMouse.y)
            ctx.stroke()
            ctx.setLineDash([])
          } else {
            const p1 = resolveCoord(pendingPoints[0].time, pendingPoints[0].price) || { x: pendingPoints[0].x, y: pendingPoints[0].y }
            const p2 = resolveCoord(pendingPoints[1].time, pendingPoints[1].price) || { x: pendingPoints[1].x, y: pendingPoints[1].y }
            const dx = p2.x - p1.x
            const dy = p2.y - p1.y
            const baseLineY = p1.y + (dx !== 0 ? (dy / dx) * (currentMouse.x - p1.x) : 0)
            const offset = currentMouse.y - baseLineY

            ctx.save()
            ctx.fillStyle = 'rgba(240, 185, 11, 0.12)'
            ctx.beginPath()
            ctx.moveTo(p1.x, p1.y)
            ctx.lineTo(p2.x, p2.y)
            ctx.lineTo(p2.x, p2.y + offset)
            ctx.lineTo(p1.x, p1.y + offset)
            ctx.closePath()
            ctx.fill()

            ctx.strokeStyle = '#f0b90b'
            ctx.lineWidth = 1.5
            ctx.setLineDash([3, 3])
            ctx.stroke()
            ctx.restore()
          }
        } else if (
          activeTool === 'pitchfork' ||
          activeTool === 'schiff_pitchfork' ||
          activeTool === 'modified_schiff' ||
          activeTool === 'inside_pitchfork'
        ) {
          if (pendingPoints.length <= 1) {
            ctx.strokeStyle = '#f0b90b'
            ctx.setLineDash([4, 2])
            ctx.beginPath()
            ctx.moveTo(pStart.x, pStart.y)
            ctx.lineTo(currentMouse.x, currentMouse.y)
            ctx.stroke()
            ctx.setLineDash([])
          } else {
            const p1 = resolveCoord(pendingPoints[0].time, pendingPoints[0].price) || { x: pendingPoints[0].x, y: pendingPoints[0].y }
            const p2 = resolveCoord(pendingPoints[1].time, pendingPoints[1].price) || { x: pendingPoints[1].x, y: pendingPoints[1].y }
            const p3 = currentMouse
            const midX = (p2.x + p3.x) / 2
            const midY = (p2.y + p3.y) / 2
            ctx.strokeStyle = '#f0b90b'
            ctx.setLineDash([3, 3])
            ctx.beginPath()
            ctx.moveTo(p1.x, p1.y)
            ctx.lineTo(midX, midY)
            ctx.moveTo(p2.x, p2.y)
            ctx.lineTo(p3.x, p3.y)
            ctx.stroke()
            ctx.setLineDash([])
          }
        } else if (activeTool === 'rectangle' || activeTool === 'measure') {
          const rx = Math.min(pStart.x, currentMouse.x)
          const ry = Math.min(pStart.y, currentMouse.y)
          const rw = Math.abs(currentMouse.x - pStart.x)
          const rh = Math.abs(currentMouse.y - pStart.y)
          ctx.strokeStyle = '#f0b90b'
          ctx.setLineDash([3, 3])
          ctx.strokeRect(rx, ry, rw, rh)
          ctx.setLineDash([])
        }
      }
    }

    // G.5. Active Open Position Plan Lines (TradingView Style: Entry, SL, TP + Profit/Risk Zones)
    if (
      activePosition &&
      activePosition.symbol?.toUpperCase() === symbol.toUpperCase() &&
      activePosition.entryPrice > 0
    ) {
      const scaleW = chart.priceScale('right')?.width() || 65
      const maxChartX = Math.max(40, width - scaleW)
      const isLong = activePosition.side === 'LONG'
      const entryP = activePosition.entryPrice
      const slP = activePosition.stopLoss && activePosition.stopLoss > 0 ? activePosition.stopLoss : null
      const tpP = activePosition.takeProfit && activePosition.takeProfit > 0 ? activePosition.takeProfit : null
      const qty = Math.abs(activePosition.positionAmt || 0)
      const liveP = candles.length > 0 ? candles[candles.length - 1].close : (activePosition.markPrice || entryP)
      const margin = activePosition.margin && activePosition.margin > 0
        ? activePosition.margin
        : (entryP * qty) / Math.max(1, activePosition.leverage || 1)
      const livePnl = qty > 0
        ? (isLong ? liveP - entryP : entryP - liveP) * qty
        : (activePosition.unrealizedProfit || 0)
      const liveRoe = margin > 0 ? (livePnl / margin) * 100 : (activePosition.roePct || 0)
      const modeTag = (activePosition.accountMode || (activePosition.is_simulated ? 'demo' : 'live')).toUpperCase()

      const yEntry = series.priceToCoordinate(entryP)
      const ySl = slP ? series.priceToCoordinate(slP) : null
      const yTp = tpP ? series.priceToCoordinate(tpP) : null

      ctx.save()

      // 1. Subtle Translucent Profit Zone (Entry <-> TP) & Risk Zone (Entry <-> SL)
      if (yEntry !== null && yTp !== null && Number.isFinite(yEntry) && Number.isFinite(yTp)) {
        const topY = Math.min(yEntry, yTp)
        const boxH = Math.abs(yTp - yEntry)
        if (boxH > 1) {
          ctx.fillStyle = 'rgba(16, 185, 129, 0.08)'
          ctx.fillRect(0, topY, maxChartX, boxH)
          ctx.fillStyle = 'rgba(16, 185, 129, 0.55)'
          ctx.fillRect(maxChartX - 3, topY, 3, boxH)
        }
      }
      if (yEntry !== null && ySl !== null && Number.isFinite(yEntry) && Number.isFinite(ySl)) {
        const topY = Math.min(yEntry, ySl)
        const boxH = Math.abs(ySl - yEntry)
        if (boxH > 1) {
          ctx.fillStyle = 'rgba(244, 63, 94, 0.08)'
          ctx.fillRect(0, topY, maxChartX, boxH)
          ctx.fillStyle = 'rgba(244, 63, 94, 0.55)'
          ctx.fillRect(maxChartX - 3, topY, 3, boxH)
        }
      }

      const drawPositionLine = (
        yVal: number | null,
        priceNum: number,
        lineColor: string,
        bgColor: string,
        textColor: string,
        labelText: string,
        isDashed: boolean,
        lineWidth = 1.5
      ) => {
        if (yVal === null || !Number.isFinite(yVal) || yVal < -10 || yVal > height + 10) return
        ctx.beginPath()
        ctx.strokeStyle = lineColor
        ctx.lineWidth = lineWidth
        if (isDashed) ctx.setLineDash([6, 4])
        else ctx.setLineDash([])
        ctx.moveTo(0, yVal)
        ctx.lineTo(maxChartX, yVal)
        ctx.stroke()
        ctx.setLineDash([])

        // Left-aligned Floating Plan Pill (clear of right-edge Whale labels)
        ctx.font = 'bold 10px "JetBrains Mono", Menlo, monospace'
        const tw = ctx.measureText(labelText).width
        const pillW = tw + 14
        const pillH = 18
        const pillX = 14
        const pillY = Math.max(4, Math.min(height - pillH - 22, yVal - pillH / 2))

        ctx.fillStyle = bgColor
        ctx.strokeStyle = lineColor
        ctx.lineWidth = 1.1
        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 4)
        } else {
          ctx.rect(pillX, pillY, pillW, pillH)
        }
        ctx.fill()
        ctx.stroke()

        ctx.fillStyle = textColor
        ctx.textAlign = 'left'
        ctx.textBaseline = 'middle'
        ctx.fillText(labelText, pillX + 7, pillY + pillH / 2 + 0.5)

        // Price Tag on Right Price Scale Edge
        const pTag = `$${formatPrice(priceNum)}`
        ctx.font = 'bold 9.5px "JetBrains Mono", Menlo, monospace'
        const pTagW = Math.max(48, scaleW - 4)
        const pTagH = 16
        const pTagX = maxChartX + 2
        const pTagY = Math.max(2, Math.min(height - pTagH - 22, yVal - pTagH / 2))
        ctx.fillStyle = lineColor
        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(pTagX, pTagY, pTagW, pTagH, 3)
        } else {
          ctx.rect(pTagX, pTagY, pTagW, pTagH)
        }
        ctx.fill()
        ctx.fillStyle = '#04070d'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(pTag, pTagX + pTagW / 2, pTagY + pTagH / 2 + 0.5)
      }

      // 2. Take Profit Line
      if (tpP) {
        const estTpUsd = qty > 0 ? (isLong ? tpP - entryP : entryP - tpP) * qty : 0
        const tpTxt = `🏁 TP TARGET: $${formatPrice(tpP)}${estTpUsd > 0 ? ` (+$${estTpUsd.toFixed(2)})` : ''}`
        drawPositionLine(yTp, tpP, '#10b981', 'rgba(6, 78, 59, 0.94)', '#a7f3d0', tpTxt, true, 1.4)
      }

      // 3. Stop Loss Line
      if (slP) {
        const estSlUsd = qty > 0 ? (isLong ? slP - entryP : entryP - slP) * qty : 0
        const isBeSafe = estSlUsd >= 0
        const slTxt = isBeSafe
          ? `🛡️ SL+ AMAN: $${formatPrice(slP)} (+$${estSlUsd.toFixed(2)})`
          : `🛡️ STOP LOSS: $${formatPrice(slP)} (-$${Math.abs(estSlUsd).toFixed(2)})`
        drawPositionLine(
          ySl,
          slP,
          isBeSafe ? '#10b981' : '#f43f5e',
          isBeSafe ? 'rgba(6, 78, 59, 0.94)' : 'rgba(136, 19, 55, 0.94)',
          isBeSafe ? '#a7f3d0' : '#fecdd3',
          slTxt,
          true,
          1.4
        )
      }

      // 4. Entry Line (drawn last so it sits cleanly on top)
      const pnlSign = livePnl >= 0 ? '+' : '-'
      const entryTxt = `● [${modeTag}] ${activePosition.side} ${activePosition.leverage || 10}x • ENTRY $${formatPrice(entryP)} • PnL ${pnlSign}$${Math.abs(livePnl).toFixed(2)} (${pnlSign}${Math.abs(liveRoe).toFixed(1)}%)`
      const entryColor = livePnl >= 0 ? '#38bdf8' : '#fb923c'
      drawPositionLine(
        yEntry,
        entryP,
        entryColor,
        livePnl >= 0 ? 'rgba(12, 74, 110, 0.96)' : 'rgba(124, 45, 18, 0.96)',
        '#f8fafc',
        entryTxt,
        false,
        1.8
      )

      ctx.restore()
    }

    // H. Countdown to Bar Close (TradingView Style Price Line & Price Scale Countdown)
    if ((visibility.countdownBar ?? true) && candles && candles.length > 0) {
      const lastCandle = candles[candles.length - 1]
      const currentPrice = lastCandle.close
      const y = series.priceToCoordinate(currentPrice)
      if (y !== null && Number.isFinite(y) && y >= 0 && y <= height) {
        const { formatted, isClosingSoon } = calculateBarCountdown(timeframe, lastCandle.time)
        const scaleW = chart.priceScale('right')?.width() || 65
        const borderX = width - scaleW

        ctx.save()

        // 1. Sleek Pill on the horizontal Price Line (just before the price scale)
        const pillW = 62
        const pillH = 16
        const pillX = borderX - pillW - 6
        const pillY = y - pillH / 2

        ctx.fillStyle = isClosingSoon ? 'rgba(220, 38, 38, 0.95)' : 'rgba(11, 14, 20, 0.92)'
        ctx.strokeStyle = isClosingSoon ? '#ef4444' : 'rgba(240, 185, 11, 0.6)'
        ctx.lineWidth = 1

        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(pillX, pillY, pillW, pillH, 4)
        } else {
          ctx.rect(pillX, pillY, pillW, pillH)
        }
        ctx.fill()
        ctx.stroke()

        ctx.font = 'bold 9.5px "JetBrains Mono", Menlo, monospace'
        ctx.fillStyle = isClosingSoon ? '#ffffff' : '#f0b90b'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(`⏳ ${formatted}`, pillX + pillW / 2, pillY + pillH / 2)

        // 2. TradingView-style Countdown Tag on the right Price Scale (beneath the price badge)
        const tagW = Math.max(46, scaleW - 6)
        const tagH = 15
        const tagX = borderX + (scaleW - tagW) / 2
        const tagY = y + 10 + tagH <= height - 22 ? y + 10 : y - 10 - tagH

        ctx.fillStyle = isClosingSoon ? 'rgba(220, 38, 38, 0.95)' : 'rgba(18, 24, 38, 0.95)'
        ctx.strokeStyle = isClosingSoon ? '#ef4444' : '#334155'
        ctx.lineWidth = 1

        ctx.beginPath()
        if (typeof (ctx as any).roundRect === 'function') {
          ;(ctx as any).roundRect(tagX, tagY, tagW, tagH, 3)
        } else {
          ctx.rect(tagX, tagY, tagW, tagH)
        }
        ctx.fill()
        ctx.stroke()

        ctx.font = 'bold 9.5px "JetBrains Mono", Menlo, monospace'
        ctx.fillStyle = isClosingSoon ? '#ffffff' : '#e2e8f0'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(formatted, tagX + tagW / 2, tagY + tagH / 2)

        ctx.restore()
      }
    }

    // I. Live Placement Guides for 1-Point Tools (Alt+H, Alt+J, Alt+V, Alt+C)
    if (!isDrawing && currentMouse && (
      activeTool === 'horizontal_line' ||
      activeTool === 'horizontal_ray' ||
      activeTool === 'vertical_line' ||
      activeTool === 'crossline'
    )) {
      if (activeTool === 'horizontal_line') {
        ctx.save()
        ctx.strokeStyle = '#f59e0b'
        ctx.lineWidth = 1.5
        ctx.setLineDash([4, 4])
        ctx.beginPath()
        ctx.moveTo(0, currentMouse.y)
        ctx.lineTo(width - 65, currentMouse.y)
        ctx.stroke()
        ctx.fillStyle = '#f59e0b'
        ctx.fillRect(width - 64, currentMouse.y - 9, 62, 18)
        ctx.fillStyle = '#000000'
        ctx.font = 'bold 9.5px monospace'
        ctx.fillText(`$${formatPrice(currentMouse.price)}`, width - 60, currentMouse.y + 3)
        ctx.restore()
      } else if (activeTool === 'horizontal_ray') {
        ctx.save()
        ctx.strokeStyle = '#f59e0b'
        ctx.lineWidth = 1.5
        ctx.setLineDash([4, 4])
        ctx.beginPath()
        ctx.moveTo(currentMouse.x, currentMouse.y)
        ctx.lineTo(width - 65, currentMouse.y)
        ctx.stroke()
        ctx.fillStyle = '#f59e0b'
        ctx.fillRect(width - 64, currentMouse.y - 9, 62, 18)
        ctx.fillStyle = '#000000'
        ctx.font = 'bold 9.5px monospace'
        ctx.fillText(`$${formatPrice(currentMouse.price)}`, width - 60, currentMouse.y + 3)
        ctx.restore()
      } else if (activeTool === 'vertical_line') {
        ctx.save()
        ctx.strokeStyle = '#a855f7'
        ctx.lineWidth = 1.5
        ctx.setLineDash([4, 4])
        ctx.beginPath()
        ctx.moveTo(currentMouse.x, 0)
        ctx.lineTo(currentMouse.x, height - 22)
        ctx.stroke()
        const date = new Date(currentMouse.time * 1000)
        const dateStr = `${date.getHours().toString().padStart(2, '0')}:${date.getMinutes().toString().padStart(2, '0')}`
        ctx.fillStyle = '#a855f7'
        ctx.fillRect(currentMouse.x - 22, height - 20, 44, 16)
        ctx.fillStyle = '#ffffff'
        ctx.font = 'bold 9px monospace'
        ctx.fillText(dateStr, currentMouse.x - 14, height - 8)
        ctx.restore()
      } else if (activeTool === 'crossline') {
        ctx.save()
        ctx.strokeStyle = '#38bdf8'
        ctx.lineWidth = 1.2
        ctx.setLineDash([4, 3])
        ctx.beginPath()
        ctx.moveTo(0, currentMouse.y)
        ctx.lineTo(width - 65, currentMouse.y)
        ctx.moveTo(currentMouse.x, 0)
        ctx.lineTo(currentMouse.x, height - 22)
        ctx.stroke()
        ctx.fillStyle = '#38bdf8'
        ctx.fillRect(width - 64, currentMouse.y - 9, 62, 18)
        ctx.fillStyle = '#000000'
        ctx.font = 'bold 9.5px monospace'
        ctx.fillText(`$${formatPrice(currentMouse.price)}`, width - 60, currentMouse.y + 3)
        ctx.restore()
      }
    }
  }, [
    smc,
    patterns,
    visibility,
    htfOverlay,
    forecast,
    forecastMarkers,
    drawings,
    selectedDrawingId,
    hoveredDrawingId,
    hoveredHandleIndex,
    isDrawing,
    drawingStart,
    pendingPoints,
    currentMouse,
    activeTool,
    resolveCoord,
    sessionLines,
    sessionZones,
    sessionSettings,
    activeSessionInfo,
    timeframe,
    candles,
    autoFibSettings,
    vpvrSettings,
    orderflowSettings,
    visibility.marketXray,
    xrayData,
    visibility.smartDivergence,
    smartDivergenceSignals,
    visibility.sniperEntry,
    sniperTargets,
    openInterest,
    activePosition
  ])

  // Always update the ref with the latest redraw function
  useEffect(() => {
    redrawCanvasRef.current = redrawCanvas
    try {
      redrawCanvas()
    } catch (err) {
      console.warn('Canvas redraw caught error:', err)
    }
  }, [redrawCanvas])

  // Keyboard listener: Delete/Backspace removes selected drawing, Ctrl+Z undoes, Escape deselects
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName)) return

      if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selectedDrawingId) {
          e.preventDefault()
          onRemoveDrawing(selectedDrawingId)
          setSelectedDrawingId(null)
        }
      } else if ((e.ctrlKey || e.metaKey) && (e.key === 'z' || e.key === 'Z')) {
        e.preventDefault()
        onUndoDrawing?.()
      } else if (e.key === 'Escape') {
        if (isDrawing) {
          setIsDrawing(false)
          setPendingPoints([])
          setDrawingStart(null)
        }
        if (selectedDrawingId) {
          setSelectedDrawingId(null)
        }
        if (activeTool !== 'cursor') {
          onSelectTool?.('cursor')
        }
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [selectedDrawingId, isDrawing, activeTool, onRemoveDrawing, onUndoDrawing, onSelectTool])

  // Mouse Handlers for Drawing Toolbar & Interactive Selection
  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (e.button === 2) {
      if (isDrawing) {
        setIsDrawing(false)
        setPendingPoints([])
        setDrawingStart(null)
        onSelectTool?.('cursor')
      }
      setSelectedDrawingId(null)
      return
    }

    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top

    const time = getTimeFromCoordinate(x)
    const price = getPriceFromCoordinate(y)
    if (time === null || price === null) return

    const point = { time, price, x, y }

    // In Cursor mode: Select drawing or start dragging handle/body
    if (activeTool === 'cursor') {
      const hit = findDrawingAt(x, y)
      if (hit) {
        setSelectedDrawingId(hit.drawing.id)
        setHoveredDrawingId(hit.drawing.id)
        setHoveredHandleIndex(hit.handleIndex)
        setDragMode(hit.handleIndex !== null ? 'handle' : 'move')
        dragStartRef.current = {
          x,
          y,
          time,
          price,
          points: hit.drawing.points.map((p) => ({ ...p }))
        }
      } else {
        setSelectedDrawingId(null)
      }
      return
    }

    // Eraser mode: remove clicked drawing
    if (activeTool === 'eraser') {
      const hit = findDrawingAt(x, y)
      if (hit) onRemoveDrawing(hit.drawing.id)
      return
    }

    // 1-Point Instant Placement Tools
    if (
      activeTool === 'horizontal_line' ||
      activeTool === 'horizontal_ray' ||
      activeTool === 'vertical_line' ||
      activeTool === 'crossline'
    ) {
      const newId = `${activeTool}_${Date.now()}`
      onAddDrawing({
        id: newId,
        type: activeTool,
        points: [{ time, price }],
        color:
          activeTool === 'crossline'
            ? '#38bdf8'
            : activeTool === 'vertical_line'
              ? '#a855f7'
              : '#f59e0b',
        lineWidth: 2,
        lineStyle: 'solid'
      })
      setSelectedDrawingId(newId)
      onSelectTool?.('cursor')
      return
    }

    // 3-Point Multi-Click Tools
    const isThreePointTool = [
      'parallel_channel',
      'flat_top_bottom',
      'disjoint_channel',
      'pitchfork',
      'schiff_pitchfork',
      'modified_schiff',
      'inside_pitchfork'
    ].includes(activeTool)

    if (isThreePointTool) {
      if (pendingPoints.length === 0) {
        setPendingPoints([point])
        setIsDrawing(true)
        setDrawingStart(point)
      } else if (pendingPoints.length === 1) {
        setPendingPoints([pendingPoints[0], point])
        setDrawingStart(point)
      } else if (pendingPoints.length >= 2) {
        const newId = `${activeTool}_${Date.now()}`
        onAddDrawing({
          id: newId,
          type: activeTool,
          points: [
            { time: pendingPoints[0].time, price: pendingPoints[0].price },
            { time: pendingPoints[1].time, price: pendingPoints[1].price },
            { time: point.time, price: point.price }
          ],
          color: '#38bdf8',
          lineWidth: 2,
          lineStyle: 'solid'
        })
        setSelectedDrawingId(newId)
        setPendingPoints([])
        setIsDrawing(false)
        setDrawingStart(null)
        onSelectTool?.('cursor')
      }
      return
    }

    // 2-Point Tools (Trendline, Ray, Extended line, Info line, etc.)
    if (pendingPoints.length === 0) {
      setPendingPoints([point])
      setIsDrawing(true)
      setDrawingStart(point)
    } else {
      const newId = `${activeTool}_${Date.now()}`
      onAddDrawing({
        id: newId,
        type: activeTool,
        points: [
          { time: pendingPoints[0].time, price: pendingPoints[0].price },
          { time: point.time, price: point.price }
        ],
        color: activeTool === 'trendline' ? '#38bdf8' : '#f0b90b',
        lineWidth: 2,
        lineStyle: 'solid'
      })
      setSelectedDrawingId(newId)
      setPendingPoints([])
      setIsDrawing(false)
      setDrawingStart(null)
      onSelectTool?.('cursor')
    }
  }

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!chartRef.current || !candleSeriesRef.current) return
    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top

    const time = getTimeFromCoordinate(x)
    const price = getPriceFromCoordinate(y)
    if (time !== null && price !== null) {
      setCurrentMouse({ x, y, time, price })

      // Dragging an existing drawing or handle
      if (dragMode && dragStartRef.current && selectedDrawingId) {
        const drawing = drawings.find((d) => d.id === selectedDrawingId)
        if (drawing) {
          const initPoints = dragStartRef.current.points
          if (dragMode === 'handle' && hoveredHandleIndex !== null && hoveredHandleIndex < initPoints.length) {
            const newPoints = [...initPoints]
            newPoints[hoveredHandleIndex] = { time, price }
            onUpdateDrawing?.({ ...drawing, points: newPoints })
          } else if (dragMode === 'move') {
            const dTime = time - dragStartRef.current.time
            const dPrice = price - dragStartRef.current.price
            const newPoints = initPoints.map((p) => ({
              time: p.time + dTime,
              price: p.price + dPrice
            }))
            onUpdateDrawing?.({ ...drawing, points: newPoints })
          }
        }
        return
      }

      if (activeTool !== 'cursor') {
        redrawCanvas()
      } else {
        const hit = findDrawingAt(x, y)
        if (hit) {
          setHoveredDrawingId(hit.drawing.id)
          setHoveredHandleIndex(hit.handleIndex)
          setIsHoveringDrawing(true)
        } else {
          if (isHoveringDrawing) {
            setIsHoveringDrawing(false)
            setHoveredDrawingId(null)
            setHoveredHandleIndex(null)
          }
        }
      }

      if (syncCrosshairRef.current) {
        window.dispatchEvent(
          new CustomEvent('cp_sync_crosshair_move', {
            detail: {
              sourceId: chartIdRef.current,
              time: time as Time,
              price: price
            }
          })
        )
      }
    }
  }

  const handleMouseUp = () => {
    if (dragMode) {
      setDragMode(null)
      dragStartRef.current = null
      redrawCanvas()
    }

    if (!isDrawing || !drawingStart || !currentMouse) return

    // Drag-to-draw release for 2-point tools
    const dist = Math.hypot(currentMouse.x - drawingStart.x, currentMouse.y - drawingStart.y)
    if (dist > 12) {
      const isThreePointTool = [
        'parallel_channel',
        'flat_top_bottom',
        'disjoint_channel',
        'pitchfork',
        'schiff_pitchfork',
        'modified_schiff',
        'inside_pitchfork'
      ].includes(activeTool)

      if (!isThreePointTool) {
        const newId = `${activeTool}_${Date.now()}`
        onAddDrawing({
          id: newId,
          type: activeTool,
          points: [
            { time: drawingStart.time, price: drawingStart.price },
            { time: currentMouse.time, price: currentMouse.price }
          ],
          color: activeTool === 'trendline' ? '#38bdf8' : '#f0b90b',
          lineWidth: 2,
          lineStyle: 'solid'
        })
        setSelectedDrawingId(newId)
        setIsDrawing(false)
        setDrawingStart(null)
        setPendingPoints([])
        setCurrentMouse(null)
        onSelectTool?.('cursor')
      }
    }
  }

  const handleContainerMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (activeTool !== 'cursor' || dragMode !== null) return
    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top

    const hit = findDrawingAt(x, y)
    if (hit) {
      setHoveredDrawingId(hit.drawing.id)
      setHoveredHandleIndex(hit.handleIndex)
      setIsHoveringDrawing(true)
    } else {
      if (isHoveringDrawing) {
        setIsHoveringDrawing(false)
        setHoveredDrawingId(null)
        setHoveredHandleIndex(null)
      }
    }
  }

  const handleContainerMouseDown = () => {
    if (activeTool === 'cursor' && selectedDrawingId && !isHoveringDrawing) {
      setSelectedDrawingId(null)
    }
  }

  // Floating Action Toolbar screen position calculator for selected drawing
  const selectedFloatingPos = useMemo(() => {
    if (!selectedDrawingId) return null
    const d = drawings.find((item) => item.id === selectedDrawingId)
    if (!d || d.points.length === 0) return null

    let minX = Infinity
    let maxX = -Infinity
    let minY = Infinity
    for (const pt of d.points) {
      const c = resolveCoord(pt.time, pt.price)
      if (c) {
        if (c.x < minX) minX = c.x
        if (c.x > maxX) maxX = c.x
        if (c.y < minY) minY = c.y
      }
    }
    if (minX === Infinity) return null

    const midX = (minX + maxX) / 2
    const canvasW = canvasRef.current?.width || 800
    const posX = Math.max(140, Math.min(canvasW - 160, midX))
    const posY = Math.max(38, minY - 16)

    return { x: posX, y: posY, drawing: d }
  }, [selectedDrawingId, drawings, resolveCoord])

  const getCanvasCursor = () => {
    if (activeTool !== 'cursor') {
      if (activeTool === 'eraser') return 'cursor-pointer'
      return 'cursor-crosshair'
    }
    if (dragMode === 'handle' || hoveredHandleIndex !== null) {
      return 'cursor-crosshair'
    }
    if (dragMode === 'move' || hoveredDrawingId !== null) {
      return 'cursor-grab'
    }
    return 'cursor-default'
  }

  const isCanvasInteractive = activeTool !== 'cursor' || isHoveringDrawing || dragMode !== null

  const handleInteraction = () => {
    requestAnimationFrame(() => redrawCanvasRef.current())
  }

  const handleContainerMouseLeave = () => {
    if (syncCrosshairRef.current) {
      window.dispatchEvent(
        new CustomEvent('cp_sync_crosshair_clear', {
          detail: { sourceId: chartIdRef.current }
        })
      )
    }
  }

  return (
    <div 
      className="relative w-full h-full flex flex-col overflow-hidden select-none"
      onWheel={handleInteraction}
      onMouseMove={handleInteraction}
      onMouseLeave={handleContainerMouseLeave}
    >
      {/* Main Candlestick Chart Area */}
      <div 
        className="relative flex-1 w-full min-h-0 overflow-hidden"
        onMouseMove={handleContainerMouseMove}
        onMouseDown={handleContainerMouseDown}
      >
        <div ref={containerRef} className="w-full h-full" />
        <canvas
          ref={canvasRef}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onContextMenu={(e) => {
            e.preventDefault()
            if (isDrawing) {
              setIsDrawing(false)
              setPendingPoints([])
              setDrawingStart(null)
              onSelectTool?.('cursor')
            }
            setSelectedDrawingId(null)
          }}
          className={`absolute inset-0 z-10 ${getCanvasCursor()} ${
            isCanvasInteractive ? 'pointer-events-auto' : 'pointer-events-none'
          }`}
        />

        {/* Floating Action Toolbar for Selected Drawing (TradingView Style) */}
        {selectedFloatingPos && (
          <div
            style={{
              left: `${selectedFloatingPos.x}px`,
              top: `${selectedFloatingPos.y}px`,
              transform: 'translate(-50%, -100%)'
            }}
            className="absolute z-30 flex items-center space-x-2 px-2.5 py-1.5 rounded-lg bg-[#181d26]/95 border border-[#2e3646] shadow-2xl backdrop-blur-md font-mono select-none"
          >
            {/* Tool Name Badge */}
            <span className="text-[10px] text-slate-400 font-semibold uppercase tracking-wider pr-1 border-r border-[#2e3646]">
              {selectedFloatingPos.drawing.type.replace('_', ' ')}
            </span>

            {/* Quick Color Swatches */}
            <div className="flex items-center space-x-1 border-r border-[#2e3646] pr-2">
              {[
                { name: 'Cyan', color: '#38bdf8' },
                { name: 'Gold', color: '#f0b90b' },
                { name: 'Green', color: '#10b981' },
                { name: 'Red', color: '#f43f5e' },
                { name: 'Purple', color: '#a855f7' },
                { name: 'White', color: '#ffffff' }
              ].map((c) => (
                <button
                  key={c.color}
                  type="button"
                  onClick={() => onUpdateDrawing?.({ ...selectedFloatingPos.drawing, color: c.color })}
                  title={`Warna: ${c.name}`}
                  className={`w-3.5 h-3.5 rounded-full border transition-transform hover:scale-125 ${
                    (selectedFloatingPos.drawing.color || '#38bdf8') === c.color
                      ? 'border-white ring-1 ring-white/50 scale-110'
                      : 'border-transparent opacity-80 hover:opacity-100'
                  }`}
                  style={{ backgroundColor: c.color }}
                />
              ))}
            </div>

            {/* Line Thickness Picker */}
            <div className="flex items-center space-x-1 border-r border-[#2e3646] pr-2 text-[10px]">
              {[1, 2, 3, 4].map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => onUpdateDrawing?.({ ...selectedFloatingPos.drawing, lineWidth: w })}
                  title={`Ketebalan: ${w}px`}
                  className={`px-1.5 py-0.5 rounded text-[10px] font-semibold transition-colors ${
                    (selectedFloatingPos.drawing.lineWidth || 2) === w
                      ? 'bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/40'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-[#222836]'
                  }`}
                >
                  {w}px
                </button>
              ))}
            </div>

            {/* Line Style (Solid / Dashed / Dotted) */}
            <div className="flex items-center space-x-1 border-r border-[#2e3646] pr-2">
              <button
                type="button"
                onClick={() => onUpdateDrawing?.({ ...selectedFloatingPos.drawing, lineStyle: 'solid' })}
                title="Garis Solid"
                className={`px-1.5 py-0.5 rounded text-[10px] transition-colors ${
                  (!selectedFloatingPos.drawing.lineStyle || selectedFloatingPos.drawing.lineStyle === 'solid')
                    ? 'bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                —
              </button>
              <button
                type="button"
                onClick={() => onUpdateDrawing?.({ ...selectedFloatingPos.drawing, lineStyle: 'dashed' })}
                title="Garis Putus-Putus (Dashed)"
                className={`px-1.5 py-0.5 rounded text-[10px] transition-colors ${
                  selectedFloatingPos.drawing.lineStyle === 'dashed'
                    ? 'bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                - -
              </button>
              <button
                type="button"
                onClick={() => onUpdateDrawing?.({ ...selectedFloatingPos.drawing, lineStyle: 'dotted' })}
                title="Garis Titik-Titik (Dotted)"
                className={`px-1.5 py-0.5 rounded text-[10px] transition-colors ${
                  selectedFloatingPos.drawing.lineStyle === 'dotted'
                    ? 'bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                ···
              </button>
            </div>

            {/* Delete Button */}
            <button
              type="button"
              onClick={() => {
                onRemoveDrawing(selectedFloatingPos.drawing.id)
                setSelectedDrawingId(null)
              }}
              title="Hapus Garis (Delete / Backspace)"
              className="p-1 rounded text-rose-400 hover:text-rose-200 hover:bg-rose-500/20 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>

            {/* Deselect / Close */}
            <button
              type="button"
              onClick={() => setSelectedDrawingId(null)}
              title="Tutup (Esc)"
              className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-[#222836] transition-colors"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Floating Active Market Session Indicator - Pojok Sebelah Kiri */}
        {visibility.marketSessions && (sessionSettings.showHudBar ?? true) && (
          <div
            className="absolute top-2 left-2 sm:left-4 z-20 hidden sm:flex items-center space-x-2 px-2.5 py-1 rounded-md bg-[#0d1117]/90 border border-[#21262d] backdrop-blur-sm shadow-md font-mono text-[11px] select-none pointer-events-auto"
            title="Sesi Pasar: Klik ikon pengaturan untuk mengatur jam dan warna sesi"
          >
            <Clock className="w-3.5 h-3.5 text-amber-400" />
            <span className="text-slate-300 font-semibold text-[10.5px]">
              {activeSessionInfo.clockTimeString || activeSessionInfo.utcTimeString}:
            </span>
            <span
              className={`font-semibold flex items-center space-x-1 ${
                activeSessionInfo.activeSessions.length > 0 ? 'text-amber-400' : 'text-slate-400'
              }`}
            >
              {activeSessionInfo.activeSessions.length > 0 ? (
                <>
                  <span
                    className="w-1.5 h-1.5 rounded-full animate-pulse inline-block mr-1"
                    style={{ backgroundColor: activeSessionInfo.activeSessions[0]?.color || '#10b981' }}
                  />
                  <span>{activeSessionInfo.label}</span>
                </>
              ) : (
                <span>{activeSessionInfo.label}</span>
              )}
            </span>

            {/* Next Upcoming Session Countdown */}
            {activeSessionInfo.nextSession && (
              <span className="text-slate-400 text-[10px] border-l border-[#21262d] pl-2 flex items-center space-x-1">
                <span className="text-slate-500">Berikutnya:</span>
                <span className="font-bold" style={{ color: activeSessionInfo.nextSession.session.color }}>
                  {activeSessionInfo.nextSession.session.label}
                </span>
                <span className="text-amber-400/90 font-mono font-medium">
                  {activeSessionInfo.nextSession.formattedTime}
                </span>
                <span className="text-slate-300 font-bold">
                  ({activeSessionInfo.nextSession.countdownStr})
                </span>
              </span>
            )}

            {/* Quick Settings Button */}
            {onOpenMarketSessionSettings && (
              <button
                type="button"
                onClick={onOpenMarketSessionSettings}
                className="ml-1 p-0.5 rounded hover:bg-[#1f2637] text-slate-400 hover:text-amber-400 transition-colors"
                title="Buka Pengaturan Sesi Pasar"
              >
                <Sliders className="w-3 h-3" />
              </button>
            )}
          </div>
        )}

        {/* Floating Market X-Ray: Big Data Stop Loss Radar (Pojok Bawah Kiri / Bebas Digeser) */}
        {visibility.marketXray && xrayData && (
          <div
            className={`absolute z-20 bg-[#0d1117]/94 border border-rose-900/50 backdrop-blur-md rounded-lg shadow-2xl p-2 select-none font-mono text-[10px] w-64 sm:w-72 pointer-events-auto transition-all xray-radar-card ${
              xrayCardPos ? '' : 'bottom-8 left-2 sm:left-4'
            }`}
            style={xrayCardPos ? { left: `${xrayCardPos.x}px`, top: `${xrayCardPos.y}px`, bottom: 'auto' } : undefined}
          >
            {/* Header Row (Bisa Digeser) */}
            <div className="flex items-center justify-between pb-1.5 border-b border-[#21262d]">
              <div
                className="flex items-center space-x-1.5 cursor-grab active:cursor-grabbing group/drag py-0.5"
                onMouseDown={handleXrayCardDragStart}
                title="Klik dan geser untuk memindahkan posisi kartu radar"
              >
                <Move className="w-3 h-3 text-slate-500 group-hover/drag:text-rose-400 transition-colors" />
                <Radar className="w-3.5 h-3.5 text-rose-400 animate-pulse" />
                <span className="font-bold text-white text-[10.5px]">Market X-Ray Radar</span>
              </div>
              <div className="flex items-center space-x-1.5">
                {xrayCardPos && (
                  <button
                    type="button"
                    onClick={resetXrayCardPos}
                    className="p-0.5 rounded text-slate-500 hover:text-rose-400 hover:bg-[#1f293d] transition-colors"
                    title="Kembalikan ke posisi awal (Pojok Kiri Bawah)"
                  >
                    <RotateCcw className="w-2.5 h-2.5" />
                  </button>
                )}
                <span
                  className={`px-1.5 py-0.5 rounded text-[9px] font-bold ${
                    xrayData.telemetry.intent === 'HUNTING_SHORT_SL'
                      ? 'bg-rose-950/80 text-rose-300 border border-rose-800/60'
                      : xrayData.telemetry.intent === 'HUNTING_LONG_SL'
                      ? 'bg-emerald-950/80 text-emerald-300 border border-emerald-800/60'
                      : 'bg-slate-800 text-slate-300 border border-slate-700'
                  }`}
                >
                  {xrayData.telemetry.confidence}% Conf
                </span>
                <button
                  type="button"
                  onClick={toggleXrayCard}
                  className="p-0.5 rounded text-slate-400 hover:text-white hover:bg-[#1f293d] transition-colors"
                  title={isXrayCardCollapsed ? 'Klik untuk membuka rincian Market X-Ray' : 'Klik untuk meminimalkan'}
                >
                  <ChevronDown
                    className={`w-3.5 h-3.5 transition-transform ${
                      isXrayCardCollapsed ? '-rotate-90' : ''
                    }`}
                  />
                </button>
              </div>
            </div>

            {!isXrayCardCollapsed ? (
              <div className="space-y-1.5 mt-1.5">
                {/* Intent Description Banner */}
                <div className="bg-[#161b22] p-1.5 rounded border border-[#21262d] text-slate-300 leading-snug">
                  <div className="text-[9px] font-bold text-rose-400 mb-0.5 flex items-center justify-between">
                    <span>
                      {xrayData.telemetry.intent === 'HUNTING_SHORT_SL' && '🔥 BERBURU SHORT STOP LOSS'}
                      {xrayData.telemetry.intent === 'HUNTING_LONG_SL' && '🩸 PEMBANTAIAN LONG STOP LOSS'}
                      {xrayData.telemetry.intent === 'WHALE_BUY_WALL_DEFENSE' && '🛡️ PERTAHANAN TEMBOK PAUS'}
                      {xrayData.telemetry.intent === 'WHALE_SELL_WALL_PRESSURE' && '🧱 TEKANAN TEMBOK JUAL'}
                      {xrayData.telemetry.intent === 'NEUTRAL_ACCUMULATION' && '⚖️ KONSOLIDASI NETRAL'}
                    </span>
                  </div>
                  <p className="text-[9.5px] text-slate-300">{xrayData.telemetry.intent_description}</p>
                </div>

                {/* Whale vs Retail Comparison Bar */}
                <div className="space-y-0.5">
                  <div className="flex justify-between text-[9px] text-slate-400">
                    <span>Paus: <strong className="text-emerald-400">{xrayData.telemetry.whale_bias_pct}% Beli</strong></span>
                    <span>Ritel: <strong className="text-amber-400">{xrayData.telemetry.retail_long_pct}% Long</strong></span>
                  </div>
                  <div className="w-full h-1.5 bg-[#21262d] rounded-full overflow-hidden flex">
                    <div className="bg-emerald-500 h-full" style={{ width: `${xrayData.telemetry.whale_bias_pct}%` }} />
                    <div className="bg-rose-500 h-full flex-1" />
                  </div>
                </div>

                {/* Key SL Liquidity Targets */}
                <div className="grid grid-cols-2 gap-1 text-[9px] pt-0.5 border-t border-[#21262d]">
                  <div className="bg-rose-950/20 p-1 rounded border border-rose-900/40">
                    <div className="text-rose-400 font-bold truncate">Short SL Magnet</div>
                    <div className="text-white font-mono font-bold">${xrayData.stop_loss_pools.short_sl_magnet.price.toLocaleString()}</div>
                    <div className="text-slate-400 text-[8.5px]">~${(xrayData.stop_loss_pools.short_sl_magnet.est_usd / 1e6).toFixed(1)}M pool</div>
                  </div>
                  <div className="bg-emerald-950/20 p-1 rounded border border-emerald-900/40">
                    <div className="text-emerald-400 font-bold truncate">Long SL Cascade</div>
                    <div className="text-white font-mono font-bold">${xrayData.stop_loss_pools.long_sl_cascade.price.toLocaleString()}</div>
                    <div className="text-slate-400 text-[8.5px]">~${(xrayData.stop_loss_pools.long_sl_cascade.est_usd / 1e6).toFixed(1)}M pool</div>
                  </div>
                </div>

                {/* Average Limit Orders (Whale & Retail Cohorts) */}
                {xrayData.average_limit_orders && (
                  <div className="pt-1 border-t border-[#21262d] space-y-1">
                    <div className="text-[9px] font-bold text-slate-400 flex items-center justify-between">
                      <span>Rata-Rata Limit Order (DOM L2)</span>
                    </div>
                    <div className="grid grid-cols-2 gap-1 text-[8.5px]">
                      {/* Whale Avg Long & Short */}
                      <div className="bg-[#121b28] p-1 rounded border border-cyan-900/40">
                        <div className="text-cyan-400 font-bold flex items-center justify-between">
                          <span>🐋 Paus Long</span>
                          <span className="text-[7.5px] text-slate-400">{xrayData.average_limit_orders.whale_avg_long.distance_pct}%</span>
                        </div>
                        <div className="text-white font-mono font-bold">${xrayData.average_limit_orders.whale_avg_long.price.toLocaleString()}</div>
                      </div>
                      <div className="bg-[#241a0e] p-1 rounded border border-amber-900/40">
                        <div className="text-amber-400 font-bold flex items-center justify-between">
                          <span>🐋 Paus Short</span>
                          <span className="text-[7.5px] text-slate-400">+{xrayData.average_limit_orders.whale_avg_short.distance_pct}%</span>
                        </div>
                        <div className="text-white font-mono font-bold">${xrayData.average_limit_orders.whale_avg_short.price.toLocaleString()}</div>
                      </div>
                      {/* Retail Avg Long & Short */}
                      <div className="bg-[#0f1f18] p-1 rounded border border-emerald-900/40">
                        <div className="text-emerald-400 font-bold flex items-center justify-between">
                          <span>🦐 Ritel Long</span>
                          <span className="text-[7.5px] text-slate-400">{xrayData.average_limit_orders.retail_avg_long.distance_pct}%</span>
                        </div>
                        <div className="text-white font-mono font-bold">${xrayData.average_limit_orders.retail_avg_long.price.toLocaleString()}</div>
                      </div>
                      <div className="bg-[#261118] p-1 rounded border border-rose-900/40">
                        <div className="text-rose-400 font-bold flex items-center justify-between">
                          <span>🦐 Ritel Short</span>
                          <span className="text-[7.5px] text-slate-400">+{xrayData.average_limit_orders.retail_avg_short.distance_pct}%</span>
                        </div>
                        <div className="text-white font-mono font-bold">${xrayData.average_limit_orders.retail_avg_short.price.toLocaleString()}</div>
                      </div>
                    </div>
                  </div>
                )}

                {/* Spot vs Futures CVD & 4-Quadrant OI Flush Telemetry */}
                {(xrayData.spot_vs_futures || xrayData.oi_regime) && (
                  <div className="pt-1 border-t border-[#21262d] grid grid-cols-2 gap-1 text-[8.5px]">
                    {xrayData.spot_vs_futures && (
                      <div className="bg-[#111822] p-1 rounded border border-slate-800">
                        <div className="text-slate-400 font-bold">Spot vs Fut CVD</div>
                        <div
                          className={`font-bold truncate ${
                            xrayData.spot_vs_futures.regime === 'SPOT_ABSORPTION_BULLISH' || xrayData.spot_vs_futures.regime === 'ALIGNED_BULLISH'
                              ? 'text-emerald-400'
                              : xrayData.spot_vs_futures.regime === 'SPOT_DISTRIBUTION_BEARISH' || xrayData.spot_vs_futures.regime === 'ALIGNED_BEARISH'
                              ? 'text-rose-400'
                              : 'text-slate-300'
                          }`}
                        >
                          {xrayData.spot_vs_futures.regime === 'SPOT_ABSORPTION_BULLISH' && '🛡️ Spot Serap'}
                          {xrayData.spot_vs_futures.regime === 'SPOT_DISTRIBUTION_BEARISH' && '⚠️ Spot Buang'}
                          {xrayData.spot_vs_futures.regime === 'ALIGNED_BULLISH' && '🟢 Searah Beli'}
                          {xrayData.spot_vs_futures.regime === 'ALIGNED_BEARISH' && '🔴 Searah Jual'}
                          {xrayData.spot_vs_futures.regime === 'NEUTRAL' && '⚖️ Netral'}
                        </div>
                      </div>
                    )}
                    {xrayData.oi_regime && (
                      <div className="bg-[#111822] p-1 rounded border border-slate-800">
                        <div className="text-slate-400 font-bold">Rezim OI ({xrayData.oi_regime.oi_change_pct > 0 ? '+' : ''}{xrayData.oi_regime.oi_change_pct}%)</div>
                        <div
                          className={`font-bold truncate ${
                            xrayData.oi_regime.regime === 'LONG_LIQUIDATION_FLUSH' || xrayData.oi_regime.regime === 'LONG_BUILD_UP'
                              ? 'text-amber-400'
                              : xrayData.oi_regime.regime === 'SHORT_COVERING_SQUEEZE'
                              ? 'text-cyan-400'
                              : xrayData.oi_regime.regime === 'SHORT_BUILD_UP'
                              ? 'text-rose-400'
                              : 'text-slate-300'
                          }`}
                        >
                          {xrayData.oi_regime.regime === 'LONG_LIQUIDATION_FLUSH' && '🩸 Long Flush'}
                          {xrayData.oi_regime.regime === 'SHORT_COVERING_SQUEEZE' && '🔥 Short Squeeze'}
                          {xrayData.oi_regime.regime === 'LONG_BUILD_UP' && '🟢 Long Build'}
                          {xrayData.oi_regime.regime === 'SHORT_BUILD_UP' && '🔴 Short Build'}
                          {xrayData.oi_regime.regime === 'NEUTRAL' && '⚖️ OI Stabil'}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Action Buttons: Buka DOM Matrix L2 & ITI Workspace */}
                <div className="flex items-center space-x-1.5 mt-1.5 pt-1 border-t border-[#21262d]">
                  {onOpenLiquidityMatrix && (
                    <button
                      type="button"
                      onClick={onOpenLiquidityMatrix}
                      className="flex-1 py-1 px-1.5 rounded bg-rose-900/40 hover:bg-rose-800/60 text-rose-200 border border-rose-700/50 flex items-center justify-center space-x-1 transition-colors text-[9px] font-semibold"
                      title="Buka Orderbook DOM Matriks L2"
                    >
                      <Activity className="w-3 h-3 text-rose-400" />
                      <span>DOM L2</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      window.dispatchEvent(new CustomEvent('cp_open_tab', { detail: 'iti' }))
                    }}
                    className="flex-1 py-1 px-1.5 rounded bg-indigo-900/40 hover:bg-indigo-800/60 text-indigo-200 border border-indigo-700/50 flex items-center justify-center space-x-1 transition-colors text-[9px] font-semibold"
                    title="Buka Workspace Institutional Trading Intelligence (ITI)"
                  >
                    <Shield className="w-3 h-3 text-indigo-400" />
                    <span>ITI Intel</span>
                  </button>
                </div>
              </div>
            ) : (
              <div 
                className="flex items-center justify-between mt-1 text-[9px] text-slate-400 cursor-pointer hover:text-white transition-colors"
                onClick={toggleXrayCard}
                title="Klik untuk membuka rincian Market X-Ray"
              >
                <span className="truncate">
                  {xrayData.telemetry.intent === 'HUNTING_SHORT_SL' ? '🔥 Berburu Short SL' : xrayData.telemetry.intent === 'HUNTING_LONG_SL' ? '🩸 Target Long SL' : '⚖️ Orderbook Stabil'}
                </span>
                <span className="font-bold text-white ml-2 font-mono">${xrayData.stop_loss_pools.short_sl_magnet.price.toLocaleString()}</span>
              </div>
            )}
          </div>
        )}


        {/* Floating Mini Table: Trend Strength Index (TSI) - Pojok Sebelah Kanan */}
        {visibility.trendStrengthMeter && trendStrength && (
          <div
            className="absolute top-2 right-14 sm:right-16 z-20 bg-[#0d1117]/92 border border-[#21262d] backdrop-blur-md rounded-lg shadow-2xl p-2 select-none font-mono text-[10px] w-48 sm:w-52 pointer-events-auto transition-all"
            title={`Analisis Kekuatan Tren: ${trendStrength.label}`}
          >
            {/* Header / Title Row */}
            <div
              className="flex items-center justify-between pb-1.5 mb-1.5 border-b border-[#21262d] cursor-pointer group/hdr"
              onClick={toggleTsiTable}
              title={isTsiTableCollapsed ? 'Klik untuk memperluas tabel' : 'Klik untuk meminimalkan tabel'}
            >
              <div className="flex items-center space-x-1.5">
                <Gauge className="w-3.5 h-3.5 text-amber-400" />
                <span className="font-bold text-white text-[10.5px]">Kekuatan Tren</span>
              </div>
              <div className="flex items-center space-x-1.5">
                <span
                  className={`w-2 h-2 rounded-full ${
                    trendStrength.score >= 65
                      ? 'bg-emerald-400 animate-pulse'
                      : trendStrength.score >= 40
                      ? 'bg-amber-400'
                      : 'bg-slate-500'
                  }`}
                />
                <span
                  className={`font-black text-xs ${
                    trendStrength.direction === 'BULLISH'
                      ? 'text-[#00c087]'
                      : trendStrength.direction === 'BEARISH'
                      ? 'text-[#f6465d]'
                      : 'text-slate-400'
                  }`}
                >
                  {trendStrength.score.toFixed(0)}%
                </span>
                <ChevronDown
                  className={`w-3 h-3 text-slate-400 group-hover/hdr:text-white transition-transform ${
                    isTsiTableCollapsed ? '-rotate-90' : ''
                  }`}
                />
              </div>
            </div>

            {/* Table Body (Collapsible) */}
            {!isTsiTableCollapsed && (
              <div className="space-y-1">
                <div className="flex items-center justify-between py-0.5 border-b border-[#1f242c]/70">
                  <span className="text-slate-400">Status</span>
                  <span
                    className={`font-bold ${
                      trendStrength.direction === 'BULLISH'
                        ? 'text-emerald-400'
                        : trendStrength.direction === 'BEARISH'
                        ? 'text-rose-400'
                        : 'text-slate-300'
                    }`}
                  >
                    {trendStrength.label.split('(')[0].trim()}
                  </span>
                </div>

                <div className="flex items-center justify-between py-0.5 border-b border-[#1f242c]/70">
                  <span className="text-slate-400">ADX (14)</span>
                  <span className="font-bold text-amber-400">
                    {trendStrength.adx.toFixed(1)}{' '}
                    <span className="text-slate-500 font-normal text-[9px]">
                      ({trendStrength.adx >= 25 ? 'Kuat' : trendStrength.adx >= 20 ? 'Tumbuh' : 'Lemah'})
                    </span>
                  </span>
                </div>

                <div className="flex items-center justify-between py-0.5 border-b border-[#1f242c]/70">
                  <span className="text-slate-400">Pita EMA</span>
                  <span className="font-bold text-purple-400 text-[9.5px]">
                    {trendStrength.ribbon_alignment.replace(/_/g, ' ')}
                  </span>
                </div>

                <div className="flex items-center justify-between py-0.5 border-b border-[#1f242c]/70">
                  <span className="text-slate-400">RVOL Vol</span>
                  <span className="font-bold text-cyan-400">
                    {trendStrength.rvol.toFixed(2)}x{' '}
                    <span className="text-slate-500 font-normal text-[9px]">
                      ({trendStrength.buy_ratio_pct.toFixed(0)}% Buy)
                    </span>
                  </span>
                </div>

                <div className="flex items-center justify-between py-0.5">
                  <span className="text-slate-400">Konsensus MTF</span>
                  <span className="font-bold text-[#38bdf8] bg-sky-950/40 px-1 rounded border border-sky-800/40 text-[9.5px]">
                    {trendStrength.mtf_consensus}
                  </span>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Loading state indicator when candles are empty */}
        {candles.length === 0 && (
          <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0b0e14]/80 text-slate-400 font-mono text-xs space-y-3 pointer-events-none">
            <div className="w-6 h-6 border-2 border-[#f0b90b] border-t-transparent rounded-full animate-spin" />
            <div className="text-center space-y-1">
              <p className="text-slate-200 font-semibold">Sinkronisasi Data Candlestick {symbol}...</p>
              <p className="text-[11px] text-slate-500">Menghubungkan ke upstream Binance...</p>
            </div>
          </div>
        )}

        {/* Floating Action: Snap View On Point to the latest price & setup */}
        {candles.length > 0 && (
          <button
            type="button"
            onClick={() => focusRecentBars(candles.length)}
            title="Fokus ke harga terbaru & area setup (On Point)"
            className="absolute bottom-8 right-16 z-20 flex items-center space-x-1.5 px-2 py-1 rounded bg-[#161b22]/90 hover:bg-[#1f2634] border border-[#30363d] hover:border-[#f0b90b]/60 text-slate-300 hover:text-[#f0b90b] text-[10px] font-mono font-semibold shadow-lg backdrop-blur-sm transition-all"
          >
            <Crosshair className="w-3 h-3 text-[#f0b90b]" />
            <span>On Point</span>
          </button>
        )}
      </div>

      {/* Sub-Chart Pane: Open Interest Indicator Graph at the bottom */}
      {visibility.openInterest && market === 'futures' && (
        <OpenInterestPane
          symbol={symbol}
          timeframe={timeframe}
          candles={candles}
          openInterest={openInterest}
          mainChart={chartRef.current}
          onClose={() => onToggleLayer?.('openInterest')}
        />
      )}

      {/* Sub-Chart Pane: Funding Rate Indicator Graph at the bottom */}
      {visibility.fundingRate && market === 'futures' && (
        <FundingRatePane
          symbol={symbol}
          timeframe={timeframe}
          candles={candles}
          fundingRate={fundingRate}
          mainChart={chartRef.current}
          onClose={() => onToggleLayer?.('fundingRate')}
        />
      )}
    </div>
  )
}

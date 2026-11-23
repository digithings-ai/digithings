/**
 * finance-tearsheet family barrel (#1463) — the print-grade SVG tearsheet
 * grammar reverse-promoted from apps/digiquant-web/components/tearsheet/.
 * Everything here participates in the PDF export (flushSync + window.print
 * over ONE render tree), so the charts are pure SVG — the canvas
 * finance-charts / finance-composites families are the screen-only DASHBOARD
 * grammar. The split ruling lives in packages/ui/CHARTS.md.
 *
 * Wiring (consuming app):
 *   globals.css   @import "@digithings-ai/ui/styles/finance-tearsheet.css";
 *                 (plainly — the sheet manages its own layering)
 *                 @source "<path-to>/packages/ui/src/components/finance-tearsheet";
 * Data derivation (series clipping, pivot stats, trade sorting, CAGR et al.)
 * stays app-owned — components take render-ready props.
 */

export {
  CandlestickChart,
  TimeSeries,
  MultiTimeSeries,
  RiskBandStrip,
  AllocationStepChart,
  SignedBars,
  ContributionReturnChart,
  TradeReturnChart,
  SegToggle,
  ChartLegend,
  ChartResetButton,
  LOOKBACK_OPTIONS,
  MIN_VIEW,
  clampView,
  viewWindowForPreset,
  viewWindowLastYear,
  matchLookbackPreset,
  viewsNear,
  sliceByView,
  type CandlestickChartProps,
  type TimeSeriesProps,
  type MultiTimeSeriesProps,
  type OverlaySeries,
  type RiskBandStripProps,
  type AllocationStepChartProps,
  type AllocationFillMarker,
  type SignedBarsProps,
  type ContributionReturnChartProps,
  type ContributionReturnPoint,
  type TradeReturnChartProps,
  type ChartScale,
  type ChartTone,
  type OverlayTone,
  type ReferenceTone,
  type ReferenceLineSpec,
  type ReferenceBandSpec,
  type ReferenceMarkerSpec,
  type ChartReferences,
  type ChartLegendKind,
  type ViewWindow,
  type LookbackPreset,
} from "./charts";
export { RISK_BANDS, riskBandLabel, dcaRateCopy, type RiskBand } from "./risk-bands";
export { ReturnsMatrix, type ReturnsPeriod, type MatrixMetric } from "./ReturnsMatrix";
export { KpiStrip, Kpi, type KpiStripProps, type KpiProps } from "./KpiStrip";
export {
  TradeLogTable,
  DirectionPill,
  type TradeLogTableProps,
  type TradeLogColumn,
  type TradeLogRow,
} from "./TradeLogTable";
export {
  TearsheetCard,
  TearsheetCardKpis,
  TearsheetCardKpi,
  type TearsheetCardProps,
} from "./TearsheetCard";
export { LiveBadge, type LiveBadgeProps } from "./LiveBadge";
export { PRINT_FULL_VIEW, runTearsheetPrint } from "./print";
export {
  isOpenTrade,
  type TearsheetSeriesPoint,
  type TearsheetOhlcBar,
  type TearsheetTrade,
  type TradeReturnBar,
} from "./types";
export { fmtCompact, fmtPct, fmtMoney, fmtNum, toneClass } from "./format";
export { dailyReturnsFromEquity, annualizedVolPct } from "./stats";
/* ---- multi-page A4 document family (paper-update L1, 2026-11-23) ---- */
export { TearsheetDocument } from "./TearsheetDocument";
export { PortfolioPage } from "./PortfolioPage";
export { StrategyDocumentPage } from "./StrategyDocumentPage";
export {
  buildPortfolioPage,
  buildStrategyDocumentPage,
  buildTearsheetDocument,
  drawdownFromEquity,
  equityDomain,
  fmtAxisUsd,
  fromTearsheetData,
  PRINT_CHART_BOX,
  type DocumentKpi,
  type DocumentChartSeries,
  type DocumentRiskCell,
  type DocumentRiskMatrix,
  type DocumentSeriesRef,
  type DocumentTableSpec,
  type DocumentTableRow,
  type DocumentTone,
  type PaperBookJson,
  type PaperFill,
  type PaperMetricEnvelope,
  type PaperPortfolioBook,
  type PaperPortfolioJson,
  type PaperTearsheetBundle,
  type PaperTradeRecord,
  type PortfolioBook,
  type PortfolioPageModel,
  type StrategyDocumentPageModel,
  type TearsheetDocumentModel,
  type TearsheetDocumentPageModel,
  type TearsheetDocumentPayload,
  type TearsheetDocumentPortfolio,
  type TearsheetDocumentStrategy,
} from "./document-model";
export {
  countedWinRate,
  formatHonestRate,
  paperWinRate,
  ratioFromRows,
  returnFromRows,
  wilsonInterval,
  WARN_FLOOR,
  REFUSE_FLOOR,
  MIN_RATIO_ROWS,
  MIN_RETURN_ROWS,
  Z_95,
  type WilsonInterval,
} from "./stats";
export {
  computeLivePerformanceKpis,
  computeLiveVsMarkPct,
  dayReturnAnchorNav,
  derivePriceAsOfDate,
  inceptionSignAgreesWithBase100,
  informationRatioFromDaily,
  olsBeta,
  overlappingDailyReturns,
  navHistoryForLiveOverlap,
  relativeMetricsFromReturnSeries,
  sinceInceptionPctFromNav,
  MIN_OVERLAP_DAYS,
  type LiveKpiPosition,
  type LiveKpiNavPoint,
  type LiveKpiBenchmarkPoint,
  type LivePerformanceKpis,
  type LivePerformanceKpisInput,
  // Moved to @digithings-ai/perf-math so framework-free consumers (contract, the R5
  // Worker bundle) never pull React. Re-exported here so existing imports from
  // `@digithings-ai/ui` keep working.
} from "@digithings-ai/perf-math/live-performance-kpis";
export { TEARSHEET_DEMO } from "./demo-data";
export { StrategyTearsheet } from "./StrategyTearsheet";
export {
  buildStrategyTearsheet,
  seriesOrNull,
  seriesSparkline,
  sheetCagr,
  type StrategySheetBar,
  type StrategySheetMetric,
  type StrategySheetModel,
  type StrategySheetPoint,
} from "./strategy-sheet-model";

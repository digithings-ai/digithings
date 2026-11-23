import type { ReactNode } from "react";
import { MultiTimeSeries, TimeSeries } from "./charts";
import type { DocumentKpi, DocumentRiskCell, PortfolioPageModel } from "./document-model";
import { fmtAxisUsd, PRINT_CHART_BOX } from "./document-model";
import { Kpi, KpiStrip } from "./KpiStrip";
import { TradeLogTable } from "./TradeLogTable";

function Value({ kpi }: { kpi: DocumentKpi }): ReactNode {
  const cls = kpi.tone === "pos" ? "is-pos" : kpi.tone === "neg" ? "is-neg" : undefined;
  return <span className={cls}>{kpi.value}</span>;
}

function RiskCell({ cell }: { cell: DocumentRiskCell }): ReactNode {
  const cls = cell.na ? "td-na" : cell.tone === "pos" ? "is-pos" : cell.tone === "neg" ? "is-neg" : undefined;
  return <span className={cls}>{cell.text}</span>;
}

/**
 * The portfolio page of the tearsheet document — the combined view an
 * update opens with. Content model adapted from digiquant-web's
 * DashboardTearsheetView (performance KPI row, holdings/strategy table,
 * combined risk matrix) plus the allocation line and the Alerts & health
 * box the daily update carries. Server component — no state, no effects;
 * charts render static (interactive off) because this page exists for
 * paper.
 */
export function PortfolioPage({ model }: { model: PortfolioPageModel }) {
  return (
    <div className="td-portfolio" data-portfolio-page="">
      <div className="td-hd">
        <div>
          <h2 className="td-name">{model.title}</h2>
          <p className="td-sub">{model.subtitle}</p>
        </div>
        <span className="td-badge">{model.badge}</span>
      </div>

      <section className="td-section" aria-label="Portfolio headline">
        <KpiStrip ariaLabel="Portfolio headline">
          {model.kpis.map((k) => (
            <Kpi key={k.label} label={k.label} value={<Value kpi={k} />} sub={k.sub} />
          ))}
        </KpiStrip>
      </section>

      {model.combinedEquity || model.bookRelatives.length > 0 ? (
        <section className="td-section" aria-label="Portfolio charts">
          <div className="td-charts">
            {model.combinedEquity ? (
              <div className="td-panel">
                <div className="td-pt">Combined equity · USD · dashed = start</div>
                <div className="ts-chart td-chart">
                  <TimeSeries
                    points={model.combinedEquity.points}
                    height={190}
                    fmt={fmtAxisUsd}
                    domain={model.combinedEquity.domain ?? undefined}
                    staticBox={PRINT_CHART_BOX.wide}
                    interactive={false}
                    references={
                      model.combinedEquity.baseline !== null
                        ? {
                            lines: [
                              {
                                value: model.combinedEquity.baseline,
                                dashed: true,
                                tone: "mute",
                                label: model.combinedEquity.baselineLabel ?? undefined,
                              },
                            ],
                          }
                        : undefined
                    }
                    ariaLabel="Combined equity, all books, USD"
                  />
                </div>
              </div>
            ) : null}
            {model.bookRelatives.length > 0 ? (
              <div className="td-panel">
                <div className="td-pt">Return since start · by book · %</div>
                <div className="ts-chart td-chart">
                  <MultiTimeSeries
                    series={model.bookRelatives.map((r) => ({
                      id: r.id,
                      label: r.label,
                      points: r.points,
                      color: r.swatch,
                    }))}
                    height={190}
                    fmt={(v) => `${v.toFixed(2)}%`}
                    zeroBaseline={true}
                    staticBox={PRINT_CHART_BOX.narrow}
                    interactive={false}
                    ariaLabel="Return since start by book, percent"
                  />
                </div>
              </div>
            ) : null}
          </div>
          {model.bookRelatives.length > 0 ? (
            <div className="td-legend">
              {model.bookRelatives.map((r) => (
                <span key={r.id}>
                  <span className="td-legend-swatch" style={{ "--sw": r.swatch } as React.CSSProperties} />
                  {r.label}
                </span>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      <section className="td-section" aria-label="Strategy table">
        <h3 className="td-slabel">Strategy table</h3>
        <TradeLogTable
          columns={model.strategyTable.columns.map((label, index) => ({
            label,
            numeric: index >= 1,
          }))}
          rows={model.strategyTable.rows.map((row, index) => ({
            key: index,
            cells: row.cells.map((cell, ci) =>
              ci === 0 ? cell : <Value key={ci} kpi={{ label: "", value: cell, tone: row.cellTones?.[ci] }} />,
            ),
          }))}
          ariaLabel="Strategy table"
        />
        {model.strategyTable.foot ? <p className="td-table-foot">{model.strategyTable.foot}</p> : null}
      </section>

      <section className="td-section" aria-label="Risk matrix">
        <h3 className="td-slabel">Risk matrix</h3>
        <TradeLogTable
          columns={["Metric", ...model.riskMatrix.columns].map((label) => ({ label }))}
          rows={model.riskMatrix.rows.map((row, index) => ({
            key: index,
            cells: [row.metric, ...row.cells.map((cell, ci) => <RiskCell key={ci} cell={cell} />)],
          }))}
          ariaLabel="Combined risk matrix"
        />
      </section>

      <section className="td-section" aria-label="Allocation">
        <h3 className="td-slabel">Allocation</h3>
        <div className="td-alloc">
          <div className="td-pt">Allocation · current sleeve</div>
          {model.allocation.barPct !== null ? (
            <div className="td-alloc-bar">
              <div style={{ width: `${model.allocation.barPct}%` }} />
            </div>
          ) : null}
          {model.allocation.cashPct !== null && model.allocation.deployedPct !== null ? (
            <div>
              {model.allocation.cashPct.toFixed(0)}% cash · {model.allocation.deployedPct.toFixed(0)}% deployed
            </div>
          ) : null}
          {model.allocation.note ? <p className="td-note">{model.allocation.note}</p> : null}
        </div>
      </section>

      <section className="td-section" aria-label="Alerts and health">
        <div className="td-health">
          <div className="td-pt">Alerts &amp; health</div>
          {model.healthRows.map((row) => (
            <div className="td-health-row" key={row.label}>
              <span>{row.label}</span>
              <b>{row.value}</b>
            </div>
          ))}
        </div>
        {model.events ? <div className="td-ev">{model.events}</div> : null}
      </section>

      <p className="td-footnote">
        <b>Evidence:</b> {model.footnote}
      </p>
    </div>
  );
}

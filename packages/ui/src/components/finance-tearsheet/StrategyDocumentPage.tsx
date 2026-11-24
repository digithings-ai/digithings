import type { ReactNode } from "react";
import { TimeSeries } from "./charts";
import type { DocumentKpi, StrategyDocumentPageModel } from "./document-model";
import { fmtAxisUsd, PRINT_CHART_BOX } from "./document-model";
import { Kpi, KpiStrip } from "./KpiStrip";
import { TradeLogTable } from "./TradeLogTable";

function Value({ kpi }: { kpi: DocumentKpi }): ReactNode {
  const cls = kpi.tone === "pos" ? "is-pos" : kpi.tone === "neg" ? "is-neg" : undefined;
  return <span className={cls}>{kpi.value}</span>;
}

/**
 * One sub-strategy's page of the tearsheet document — the paper-book page
 * the update continues with after the portfolio page. Same grammar as the
 * portfolio page (KpiStrip, pure-SVG TimeSeries panels, the family table)
 * with the strategy-specific honesty line: ratio-class figures that need
 * 30 equity rows render an em dash plus the insufficient-history chip, and
 * a paper book's win rate is an em dash plus the fill count. Server
 * component — no state, no effects.
 */
export function StrategyDocumentPage({ model }: { model: StrategyDocumentPageModel }) {
  return (
    <div className="td-strategy" data-strategy-page="">
      <div className="td-hd">
        <div>
          <h2 className="td-name">{model.title}</h2>
          <p className="td-sub">{model.subtitle}</p>
        </div>
        <span className="td-badge">{model.badge}</span>
      </div>

      <section className="td-section" aria-label="Headline performance">
        <KpiStrip primary ariaLabel="Headline performance">
          {model.kpis.map((k) => (
            <Kpi key={k.label} label={k.label} value={<Value kpi={k} />} sub={k.sub} />
          ))}
        </KpiStrip>
        <div className="td-riskline">
          {model.riskLine.map((r) => (
            <span key={r.label}>
              {r.label} <b>{r.text}</b>
            </span>
          ))}
          {model.insufficient ? <span className="td-insuff">{model.insufficient}</span> : null}
        </div>
      </section>

      {model.equity || model.drawdown ? (
        <section className="td-section" aria-label="Performance charts">
          <div className="td-charts">
            {model.equity ? (
              <div className="td-panel">
                <div className="td-pt">Equity · USD · dashed = start</div>
                <div className="ts-chart td-chart">
                  <TimeSeries
                    points={model.equity.points}
                    height={190}
                    fmt={fmtAxisUsd}
                    domain={model.equity.domain ?? undefined}
                    staticBox={PRINT_CHART_BOX.wide}
                    interactive={false}
                    references={
                      model.equity.baseline !== null
                        ? {
                            lines: [
                              {
                                value: model.equity.baseline,
                                dashed: true,
                                tone: "mute",
                                label: model.equity.baselineLabel ?? undefined,
                              },
                            ],
                          }
                        : undefined
                    }
                    ariaLabel={`${model.title} equity, USD`}
                  />
                </div>
              </div>
            ) : null}
            {model.drawdown ? (
              <div className="td-panel">
                <div className="td-pt">Drawdown · vs start peak</div>
                <div className="ts-chart td-chart">
                  <TimeSeries
                    points={model.drawdown.points}
                    height={190}
                    tone="down"
                    fmt={(v) => `${(v * 100).toFixed(2)}%`}
                    zeroBaseline={true}
                    staticBox={PRINT_CHART_BOX.narrow}
                    interactive={false}
                    ariaLabel={`${model.title} drawdown, percent`}
                  />
                </div>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <section className="td-section" aria-label="Current positions">
        <h3 className="td-slabel">Current positions</h3>
        <div className="td-flat">
          <span>
            {model.positions === null || model.positions.legs === null ? (
              <>
                <b>—</b> — position legs not reported
              </>
            ) : model.positions.legs === 0 ? (
              <>
                <b>Flat</b> — no open positions
              </>
            ) : (
              <>
                <b>{model.positions.legs} open leg{model.positions.legs === 1 ? "" : "s"}</b>
              </>
            )}
          </span>
          <span>
            gross exposure{" "}
            {model.positions?.grossUsd === null || model.positions === null
              ? "—"
              : `$${model.positions.grossUsd.toFixed(2)}`}{" "}
            ·{" "}
            {model.positions?.legs === null || model.positions === null
              ? "—"
              : `${model.positions.legs} leg${model.positions.legs === 1 ? "" : "s"}`}
          </span>
        </div>
      </section>

      {model.fills ? (
        <section className="td-section" aria-label="Trade log">
          <h3 className="td-slabel">Trade log · {model.fills.rows.length} fills</h3>
          <TradeLogTable
            columns={model.fills.columns.map((label, index) => ({ label, numeric: index >= 3 }))}
            rows={model.fills.rows.map((row, index) => ({
              key: index,
              cells: row.cells.map((cell, ci) =>
                ci === 2 ? (
                  <span key={ci} className={row.tone === "pos" ? "is-pos" : "is-neg"}>
                    {cell}
                  </span>
                ) : (
                  cell
                ),
              ),
            }))}
            ariaLabel="Trade log"
          />
          {model.fills.foot ? <p className="td-table-foot">{model.fills.foot}</p> : null}
        </section>
      ) : null}

      <p className="td-footnote">
        <b>Evidence:</b> {model.footnote}
      </p>
    </div>
  );
}

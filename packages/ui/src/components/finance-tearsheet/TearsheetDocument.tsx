import type { PortfolioPageModel, StrategyDocumentPageModel, TearsheetDocumentModel } from "./document-model";
import { PortfolioPage } from "./PortfolioPage";
import { StrategyDocumentPage } from "./StrategyDocumentPage";

/**
 * The multi-page A4 tearsheet document — the print family's pagination
 * primitive. Each child page is one A4 sheet (182×273mm inside the 12/14mm
 * @page margins) with a running header, a running footer pinned to the
 * sheet bottom, and page n/N numbering computed at render time (CSS
 * counters cannot know N). Pages break after themselves in print
 * (`break-after: page`, last page excepted) — geometry and every visual
 * value live in styles/tearsheet-document{,-tokens}.css. Page order is
 * decided: the portfolio page first, then one page per sub-strategy.
 * Server component — no state, no effects, safe for renderToStaticMarkup.
 */
export function TearsheetDocument({ model }: { model: TearsheetDocumentModel }) {
  const total = model.pages.length;
  return (
    <div className="td-doc" data-tearsheet-document="">
      {model.pages.map((page, index) => (
        <article className="td-page" key={page.key} aria-label={page.ariaLabel}>
          <header className="td-runhead">
            <span>
              <b>{model.title}</b>
              {model.asOf ? ` · ${model.asOf}` : ""}
            </span>
            <span>{model.runHeadRight}</span>
          </header>
          <div className="td-page-body">
            {page.kind === "portfolio" ? (
              <PortfolioPage model={page as PortfolioPageModel} />
            ) : (
              <StrategyDocumentPage model={page as StrategyDocumentPageModel} />
            )}
          </div>
          <footer className="td-runfoot">
            <span>
              generated {model.generatedAt} · {model.provenance}
            </span>
            <span>
              page {index + 1} / {total}
            </span>
          </footer>
        </article>
      ))}
    </div>
  );
}

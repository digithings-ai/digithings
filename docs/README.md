# docs

Index of the digithings repository docs. Runtime behaviour lives in code and in each module's `ARCHITECTURE.md`. This directory is reference material.

Work is tracked on the internal board. Do not add new task lists here.

## Start here

| File | What it is |
| --- | --- |
| [REPO_MAP.md](REPO_MAP.md) | The eight repositories, and why there is no monorepo |
| [VISION.md](VISION.md) | Product direction |
| [DEPLOYMENT.md](DEPLOYMENT.md) | How a release is deployed |
| [LOCAL_STACK.md](LOCAL_STACK.md) | Local stack |
| [SELF_HOST.md](SELF_HOST.md) | Self-hosting |
| MERGE_QUEUE.md | How `develop` merges |
| Branch protection | Private runbook |
| [LLM_PROVIDERS.md](LLM_PROVIDERS.md) | Model providers used by the product |
| [MODEL_CATALOG.md](MODEL_CATALOG.md) | Model catalog |
| [LICENSING.md](LICENSING.md) | Licensing |
| [VENDOR_CONTENT_BOUNDARY.md](VENDOR_CONTENT_BOUNDARY.md) | What vendor content may be committed |
| [WORKFLOW_WALKTHROUGH.md](WORKFLOW_WALKTHROUGH.md) | Workflow walkthrough |

Module architecture stays next to the module (`digiquant/ARCHITECTURE.md`, `digigraph/ARCHITECTURE.md`, and the other `*/ARCHITECTURE.md` files).

## Directories

| Path | What belongs here |
| --- | --- |
| [adr](adr/) | Architecture decision records |
| [architecture](architecture/) | Stack-level architecture notes |
| [agents](agents/) | Agent workflow |
| [agent-skills](agent-skills/) | Skill notes |
| `agent-backlog/` (internal) | Historical task breakdowns. Live work is tracked internally. Kept in the internal repo, not published |
| `backlog/` (internal) | Old epic write-ups. Live work is tracked internally. Kept in the internal repo, not published |
| [design](design/) | Design notes |
| [digichat](digichat/) | digichat reference |
| [free-providers](free-providers/) | Free-model provider notes |
| `legal/` (internal) | Legal text that ships with the product. Kept in the internal repo, not published |
| [openapi](openapi/) | API specs |
| [ops](ops/) | Operator runbooks |
| [perf](perf/) | Performance notes |
| `plans/` (internal) | Implementation plans, many of them already shipped. Kept in the internal repo, not published |
| `projects/` (internal) | Per-project briefs and doc indexes. Kept in the internal repo, not published |
| [providers](providers/) | Model-provider notes |
| [research](research/) | Research notes |
| `reviews/` (internal) | Old review artefacts. Do not add files. Kept in the internal repo, not published |
| `scoring/` (internal) | Score rubrics. Kept in the internal repo, not published |
| [spec](spec/) | Project spec |
| `superpowers/` (internal) | Shipped plans and design specs. Kept in the internal repo, not published |
| [surfaces](surfaces/) | Surface parity notes |
| [templates](templates/) | Doc templates |
| [vision](vision/) | Longer product-vision notes |

Dated one-offs at the top of `docs/` (`free-model-benchmark-2026-10-12.md`, `local-stack-ui-target-inventory.md`) are measurements, not manuals.

# Explicit shared persistence

Research consumers select `build_persistence(backend="sqlite" | "d1", workspace_id=...,
executor=..., archive_store=...)` from `digiquant.data.store`. SQLite callers may instead
pass `connection=`. Supply one idle connection or executor, never both. Compiled LangGraph
uses worker threads: callers choose an appropriate connection thread policy and coordinate
access outside the saver.

The caller supplies `workspaces(id TEXT PRIMARY KEY)`, explicit workspace rows, and applies
`digiquant.data.store.d1_schema.schema_sql()`. The factory validates; it never provisions or
migrates the target. Version 1 has SHA-256
`bf6b6ecd816a8f28fd6fb49a6488c3bceb3fd46e286edb8619153840bb2c34cc`.
Setup checks the package digest, catalog definitions, column/index/FK structure, the parent
key and foreign-key enforcement. Extra triggers/indexes on owned tables are rejected. The
disposable reference catalog used for validation contains no job state.

`PersistenceBundle` exposes a workspace-scoped `client`, a synchronous saver wrapped by
`McpTokenRedactingCheckpointer`, and the same `archive_store`. The client carries an
`ObjectPublisher` for unchanged research publish/prior-context and archive/hydrate calls.
Objects are verified before pointers commit; storage and metadata have no shared transaction.
Preserve historical keys and reconcile unknown commit outcomes before replay. Namespace and
version combinations colliding on historical object keys fail instead of overwriting bytes.

All resources are **borrowed**. `close()` and context-manager exit never close the connection,
executor, HTTP transport or store. Callers close them after graph work ends. Explicit
SQLite/D1 selection never reads Supabase config or falls back to memory.

Pass `bundle.checkpointer` into `build_research_graph`. After a crash, reopen the resources,
rebuild the bundle/graph and call `digiquant.ops.checkpoint_resume.resume_graph(graph,
checkpointer=bundle.checkpointer, config=config)`. Strict resume requires an existing
checkpoint and propagates corruption/ownership failures. LangGraph root invocation uses
an empty namespace; LangGraph manages nested namespaces. The saver also supports direct
explicit namespaces. The saver/helper stay public in their modules. Legacy best-effort
resume and all legacy constructors/defaults retain their behavior.

`backend="supabase"` delegates to `build_digiquant_client()` when config is omitted,
including its missing-config `None` result, or research `build_client(supabase_config)`
when supplied. Only Supabase permits absent client/checkpointer/archive store.

## Offline acceptance

From the feature worktree, use the existing interpreter under the loopback sandbox:

```sh
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=digiquant/src:digibase/src:digigraph/src:digillm/src \
/usr/bin/sandbox-exec -f tests/dq/data/fixtures/loopback.sb \
/Users/chrisstefan/Code/digithings/.venv/bin/python -m pytest \
  tests/dq/data/test_persistence.py tests/dq/research/test_d1_offline_job.py \
  tests/dq/data/test_d1_distribution.py -q
```

Build wheel/sdist first with `python -m build --no-isolation --outdir
.agent-tmp/d1-58-dist digiquant`. Distribution acceptance inspects SQL bytes in both
archives and uses existing `uv pip --offline --no-deps --target` to install the wheel in
temporary storage. An isolated interpreter outside the checkout imports the public exports
and loads SQL from that installed package. No downloads or dependency changes are permitted.

Ordinary selection proves the SQLite mirror only. `D1_LOCAL_TEST=1` adds D1 acceptance when
`D1_LOCAL_TEST_URL` identifies an already-running disposable loopback worker implementing
the test fixture protocol. Missing runtime fails explicitly; the test never starts Wrangler.
Use an empty test database: the fixture explicitly applies schema and seeds synthetic
house/system/private IDs. Mirror and local runtime results do not prove cloud D1 behavior,
runner cutover, or release readiness. This interface belongs to digithings.

# digibot – Gateway & runtime layer. Phase 3: heartbeat + audit + agent scheduler.
# See digibot/ARCHITECTURE.md. OpenClaw integration deferred.

# Single source for the package version, read by `digibot --version`
# (digibot/cli.py). Kept as a plain literal — matching digivault and digillm —
# rather than importlib.metadata, so `import digibot` stays dependency-free and
# the CLI works from a source tree that was never installed.
__version__ = "0.1.0"

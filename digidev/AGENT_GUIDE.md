# Agent guide

A lane is a long-running workstream thread that owns one area and splits work into leaves.

Plan mode is the default for new work. A plan lists blockers, credentials and decisions up front. After one approval, work runs to the stated stop point. It always stops before credentials, deploys or destructive actions. A blocking owner decision goes on a question card. A non-blocking question goes on the open items list.

The orchestrator routes and records; lanes split work into leaves of one or two files, run as subagents; a leaf does its own work and does not delegate further. A leaf that grows past one or two files stops and says so. A scout is read-only.

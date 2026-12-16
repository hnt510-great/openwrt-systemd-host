# Scheduled maintenance is disabled

Automatic maintenance was disabled on 2026-10-18 and the host cron entry
was removed. Preserve the saved logs, state and backups. Do not start,
resume or schedule this workflow without a new explicit request.
The disabled setting applies to scheduled execution. Manual execution
can still change the workspace and publish packages.

To inspect the saved status without starting a run, use
`python3 scripts/scheduled-maintenance.py --status`.

For manual work follow the [native build guide](local-build.md) and
[host publication workflow](lan-apk-feeds.md). The [archived runner](archive/release/scheduled-maintenance.md)
and [validation record](archive/release/scheduled-maintenance-validation.md)
predate the current coordinator. Review and port the runner before any reactivation.

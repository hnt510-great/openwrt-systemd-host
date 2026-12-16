# Earlier publication checks

> **Archived for reference only.** Commands and paths below belong to the original environment.
> Do not run them in a current checkout or against a live destination. See [native builds](../../local-build.md) and [publication](../../lan-apk-feeds.md).

## Native release evidence

The first native release at `7.3.8-92-openwrt` passed the frozen ISO VM
installation and the physical router's coordinated preflight. The router
fetched both feeds and installed `colrm` in a separate transaction.
[Publication and router record](native-publications.md#native-first-release-validation)

## Legacy validation on 2026-10-30

The focused suites passed 136 tests: 59 coordinator, 28 upgrade preflight,
23 ELF ABI and 26 LAN publisher tests. They include signed APK fixtures,
multiple missing/malformed inventories in one report, unselected/local/retained
migration outputs, preservation of explicit selections and protected pins,
early rejection before feed staging, baseline changes and long solver errors.
Complete-build argument forwarding is tested with mocked make; no new full
firmware build is implied.

The real `publish-changed-feeds.sh --dry-run` completed successfully against the
router running g40. Tracker/lock readiness ran at 4.7 seconds and the full
preflight passed; active feed aliases and `.config` were unchanged. No feed
promotion, router package transaction or reboot was performed for this change.
Evidence is under `bin/validation/publication-prevention-20261030/`.

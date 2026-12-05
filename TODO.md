# TODO

- [x] Add a **Custom EQ** shortcut on Home for devices with validated custom EQ support. Clicking it should open Settings with the EQ panel expanded; the editor stays in Settings.
- [ ] Add **error report idempotency** across API and client: verify/add optional `Idempotency-Key` deduplication on `POST /v1/errors`, then send the queued report's local UUID (`path.stem` in `ReportQueue`) on every retry and accept the duplicate-safe success status in `ErrorReportClient`.

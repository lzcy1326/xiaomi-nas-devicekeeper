# Changelog

## 1.0.3 - 2026-12-20

- Added idempotent `--ensure` and `--no-backup` modes to
  `deploy/register-plugin.py` with retry handling for concurrent rewrites.
- Added `devicekeeper-keepalive.path` and `devicekeeper-keepalive.service` to
  watch `/data/plugin/u<uid>.list` and automatically restore `devicekeeper`
  after periodic `plugincenter update` / `upgrade --auto` runs.
- Updated `deploy/install-nas.sh` to install and enable the keepalive units.
- Added unit tests for plugin registration and keepalive recovery.
- Sidebar footer version now reads `/api/v1/health` instead of a hard-coded
  `v1.0`; version source is a single `VERSION` file copied into the image and
  also returned by `/api/v1/health` and the HTTP `Server` header.
- `deploy/install-nas.sh` derives the default image tag from `VERSION`.
- Serve `app.js` and `styles.css` with `Cache-Control: no-store` and add a
  `?v=1.0.3` query in `index.html`, so an updated shell is never paired with a
  stale script cached by the desktop WebView.

## 1.0.2 - 2026-10-31

- Keep the desktop sidebar inside the plugin modal by using a contained grid
  layout instead of viewport-fixed positioning.
- Scroll the plugin workspace inside the modal on desktop.

## 1.0.1 - 2026-10-31

- Fixed desktop client API requests resolving to `/D:/plugin/...` instead of
  `/plugin/...`.
- Documented the one-time desktop client restart needed after installing a
  plugin while the client is already running.

## 1.0.0 - 2026-10-30

- Initial read-only Xiaomi NAS device monitor.
- CPU, memory, load, uptime, temperature, fan, network, storage and Docker
  snapshots.
- Fixed systemd service whitelist.
- Local SQLite history and rule events.
- Responsive desktop and mobile UI.
- Docker healthcheck and host-probe timer.
- Fixed `devicekeeper.cgi` UI directory resolution when started through
  `plugin.cgi` `fexecve`.
- Added admin-only CGI permission check based on the logged-in user `MIUID`.
- Verified 18 unit tests and 72/72 deployment acceptance checks.

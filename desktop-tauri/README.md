# Dispatch Desktop React workspace

Run the usual local Python dashboard, then use `npm ci` and `npm run dev` in this directory for frontend development. Vite proxies the existing local API at port 8765. You can set `DISPATCH_DEV_ORIGIN` to use a dashboard on a different local port, such as an isolated test database.

Run `npm run build` to produce `dist/`. The Python dashboard serves that build at its root URL. On Linux, `python -m src.desktop` opens the full React workspace in a Chromium app window. Start it through the repository virtual environment.

The optional Tauri wrapper exposes the Command Center, Content Studio, Render Packs, Calendar, Approvals, Insights, and scheduler tools through its existing native bridge. With Rust, the [Tauri Linux prerequisites](https://v2.tauri.app/start/prerequisites/), and the local service installed, run `npm run tauri -- dev` for the tray wrapper. The tray manages the systemd user service. Closing the Tauri window hides it in the tray.

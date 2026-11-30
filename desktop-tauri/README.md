# Dispatch Desktop shell

This Linux Tauri 2 scaffold uses the systemd user service to supervise the Python backend. Start and stop the service from the tray. Stop signals the backend with SIGTERM, which lets the scheduler finish its active job within the service timeout. The login controls enable or disable the backend at login. Closing the shell window hides it in the tray.

From the repository root, generate the user unit with `python3 deploy/install-service.py`. The installer registers the unit without starting or enabling it. Close any standalone Dispatch backend on port 8765 before starting the user service so the two launchers do not contend for the port or database. After a drive remount under a different name, rerun the installer from the mounted project.

With Rust and the [Tauri Linux prerequisites](https://v2.tauri.app/start/prerequisites/) installed, run `npm install` and `npm run tauri -- dev` from desktop-tauri. A desktop environment with tray support is required for the menu. The Command Deck polls the local backend and shows scheduler state, CPU and memory, and the next approved Instagram slot in PKT and ET. Gemini quota remains unavailable until quota tracking is connected.

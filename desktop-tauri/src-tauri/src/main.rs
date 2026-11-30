use std::{process::Command, time::Duration};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager,
};

const CONTROL_URL: &str = "http://127.0.0.1:8765/api/lifecycle";

fn service(action: &str) -> Result<(), String> {
    let output = Command::new("systemctl")
        .args(["--user", action, "dispatch.service"])
        .output()
        .map_err(|error| error.to_string())?;
    if output.status.success() {
        Ok(())
    } else {
        Err(String::from_utf8_lossy(&output.stderr).trim().to_owned())
    }
}

fn control(action: &str) -> Result<(), String> {
    match action {
        "start" | "stop" | "enable" | "disable" => service(action),
        "pause" | "resume" | "drain" => ureq::AgentBuilder::new()
            .timeout(Duration::from_secs(8))
            .redirects(0)
            .build()
            .post(CONTROL_URL)
            .send_json(serde_json::json!({ "action": action }))
            .map(|_| ())
            .map_err(|error| format!("Scheduler control failed: {error}")),
        _ => Err("Unknown control".into()),
    }
}

#[tauri::command]
async fn read_telemetry() -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(|| {
        ureq::AgentBuilder::new().timeout(Duration::from_secs(4)).redirects(0)
            .build().get("http://127.0.0.1:8765/api/telemetry").call()
            .map_err(|e| e.to_string())?.into_json().map_err(|e| e.to_string())
    }).await.map_err(|e| e.to_string())?
}

#[tauri::command]
async fn deck_control(action: String) -> Result<(), String> {
    if !matches!(action.as_str(), "start" | "pause" | "resume" | "drain") {
        return Err("Unsupported Command Deck action".into());
    }
    tauri::async_runtime::spawn_blocking(move || control(&action))
        .await.map_err(|e| e.to_string())?
}

#[tauri::command]
async fn render_packs(action: String, payload: Option<serde_json::Value>) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let agent = ureq::AgentBuilder::new().timeout(Duration::from_secs(55)).redirects(0).build();
        let base = "http://127.0.0.1:8765/api/packs";
        let response = match action.as_str() {
            "list" => agent.get(base).call(),
            "plan" | "export" | "rate" => agent.post(&format!("{base}/{action}"))
                .send_json(payload.unwrap_or_else(|| serde_json::json!({}))),
            _ => return Err("Unknown Render Pack action".into()),
        };
        match response {
            Ok(response) => response.into_json().map_err(|error| error.to_string()),
            Err(ureq::Error::Status(_, response)) => Err(response.into_json::<serde_json::Value>()
                .ok().and_then(|value| value.get("error")?.as_str().map(str::to_owned))
                .unwrap_or_else(|| "Render Pack request failed.".into())),
            Err(error) => Err(error.to_string()),
        }
    }).await.map_err(|error| error.to_string())?
}

#[tauri::command]
async fn instagram_workflow(action: String, mut payload: serde_json::Value) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let agent = ureq::AgentBuilder::new().timeout(Duration::from_secs(440)).redirects(0).build();
        let base = "http://127.0.0.1:8765/api/instagram";
        let response = match action.as_str() {
            "read" => agent.get(base).call(),
            "connect" | "wake" | "insights" => agent.post(&format!("{base}/{action}")).send_json(payload),
            "page_plan" | "page_schedule" | "page_refresh" | "page_reconcile" => {
                let id = payload.get("id").and_then(|id| id.as_u64()).filter(|id| *id > 0)
                    .ok_or_else(|| "Choose a Page post.".to_owned())?;
                payload["action"] = serde_json::Value::String(
                    if action == "page_plan" { "plan".into() } else { action });
                agent.post(&format!("http://127.0.0.1:8765/api/drafts/{id}")).send_json(payload)
            }
            "plan" | "save" | "approve" | "reopen" | "publish" | "reconcile" => {
                let id = payload.get("id").and_then(|id| id.as_u64()).filter(|id| *id > 0)
                    .ok_or_else(|| "Choose a Reel.".to_owned())?;
                payload["action"] = serde_json::Value::String(action);
                agent.post(&format!("{base}/post/{id}")).send_json(payload)
            }
            _ => return Err("Unknown Instagram action".into()),
        };
        match response {
            Ok(response) => response.into_json().map_err(|error| error.to_string()),
            Err(ureq::Error::Status(_, response)) => Err(response.into_json::<serde_json::Value>()
                .ok().and_then(|value| value.get("error")?.as_str().map(str::to_owned))
                .unwrap_or_else(|| "Instagram request failed.".into())),
            Err(error) => Err(error.to_string()),
        }
    }).await.map_err(|error| error.to_string())?
}

#[tauri::command]
async fn workspace_api(operation: String, payload: Option<serde_json::Value>) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let agent = ureq::AgentBuilder::new().timeout(Duration::from_secs(12)).redirects(0).build();
        let response = match operation.as_str() {
            "readSettings" => agent.get("http://127.0.0.1:8765/api/state").call(),
            "readJobs" => agent.get("http://127.0.0.1:8765/api/workspace/jobs").call(),
            "saveSettings" => agent.post("http://127.0.0.1:8765/api/settings")
                .send_json(payload.ok_or_else(|| "Settings are required.".to_owned())?),
            _ => return Err("Unknown workspace operation".into()),
        };
        match response {
            Ok(response) => response.into_json().map_err(|error| error.to_string()),
            Err(ureq::Error::Status(_, response)) => Err(response.into_json::<serde_json::Value>()
                .ok().and_then(|body| body.get("error")?.as_str().map(str::to_owned))
                .unwrap_or_else(|| "Workspace request failed.".into())),
            Err(error) => Err(error.to_string()),
        }
    }).await.map_err(|error| error.to_string())?
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![read_telemetry, deck_control, render_packs, instagram_workflow, workspace_api])
        .setup(|app| {
            let entries = [
                ("open", "Open Dispatch Desktop"),
                ("start", "Start service"),
                ("pause", "Pause scheduler"),
                ("resume", "Resume scheduler"),
                ("drain", "Drain and stop"),
                ("stop", "Stop service"),
                ("enable", "Start service at login"),
                ("disable", "Disable service at login"),
                ("quit", "Quit desktop shell"),
            ];
            let menu = Menu::new(app)?;
            for (id, label) in entries {
                menu.append(&MenuItem::with_id(app, id, label, true, None::<&str>)?)?;
            }
            TrayIconBuilder::new()
                .icon(tauri::include_image!("icons/icon.png"))
                .menu(&menu)
                .on_menu_event(|app, event| {
                    let action = event.id().as_ref().to_owned();
                    match action.as_str() {
                        "quit" => app.exit(0),
                        "open" => {
                            if let Some(window) = app.get_webview_window("main") {
                                let _ = window.show();
                                let _ = window.set_focus();
                            }
                        }
                        _ => {
                            std::thread::spawn(move || {
                                let message = match control(&action) {
                                    Ok(()) => format!("Completed: {action}"),
                                    Err(error) => format!("{action}: {error}"),
                                };
                                eprintln!("{message}");
                            });
                        }
                    }
                })
                .build(app)?;
            if let Some(window) = app.get_webview_window("main") {
                let handle = window.clone();
                window.on_window_event(move |event| {
                    if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                        api.prevent_close();
                        let _ = handle.hide();
                    }
                });
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Could not run Dispatch Desktop");
}

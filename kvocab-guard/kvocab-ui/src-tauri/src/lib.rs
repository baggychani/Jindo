mod engine;

use std::sync::Arc;

use serde_json::Value;
use tauri::{async_runtime, Manager, RunEvent, State};

#[derive(Default)]
struct Session {
    sidecar: Option<engine::Sidecar>,
    installing: bool,
}

type Engine = Arc<async_runtime::Mutex<Session>>;

fn installer_started(method: &str, data: &Value) -> bool {
    !cfg!(debug_assertions)
        && matches!(method, "update_install" | "update_on_exit")
        && data.get("phase").and_then(Value::as_str) == Some("installing")
}

#[tauri::command]
async fn kvocab_rpc(
    app: tauri::AppHandle,
    engine: State<'_, Engine>,
    method: String,
    params: Value,
) -> Result<Value, String> {
    // Only one request at a time on the JSON-lines pipe. Don't occupy a
    // blocking thread while waiting behind another analysis.
    let mut session = engine.inner().clone().lock_owned().await;
    async_runtime::spawn_blocking(move || {
        if session.installing {
            return Err("업데이트 설치를 위해 앱을 종료하고 있습니다.".into());
        }
        let data = engine::call(&mut session.sidecar, method.clone(), params)?;
        if installer_started(&method, &data) {
            // Stop the engine before the updater sees our PID disappear.
            // Queued requests must not start another process during shutdown.
            session.installing = true;
            session.sidecar.take();
            drop(session);
            app.exit(0);
        }
        Ok(data)
    })
    .await
    .map_err(|e| format!("분석기 호출 실패: {e}"))?
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(Engine::default())
        .invoke_handler(tauri::generate_handler![kvocab_rpc])
        .build(tauri::generate_context!())
        .expect("앱을 시작할 수 없습니다.")
        .run(|app, event| {
            if matches!(event, RunEvent::Exit) {
                // An in-flight database write can finish before the engine sees EOF.
                if let Ok(mut session) = app.state::<Engine>().try_lock() {
                    session.sidecar.take();
                }
            }
        });
}

#[cfg(test)]
mod tests {
    use super::installer_started;
    use serde_json::json;

    #[test]
    fn exit_only_after_a_confirmed_release_install() {
        let started = json!({"phase": "installing"});
        for method in ["update_install", "update_on_exit"] {
            assert_eq!(installer_started(method, &started), !cfg!(debug_assertions));
            for phase in ["ready", "error", "downloading", "idle"] {
                assert!(!installer_started(method, &json!({"phase": phase})));
            }
            assert!(!installer_started(method, &json!({})));
        }
        for method in ["update_check", "update_status", "update_download"] {
            assert!(!installer_started(method, &started));
        }
    }
}

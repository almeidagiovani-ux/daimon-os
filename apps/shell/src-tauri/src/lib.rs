use serde::Serialize;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::Duration;
use tauri::{AppHandle, Manager, RunEvent, State};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::time::{sleep, timeout};

const ORCHESTRATOR_PORT: u16 = 8000;
const SIDE_CAR_NAME: &str = "daimon-orchestrator";
const STARTUP_TIMEOUT: Duration = Duration::from_secs(20);

#[derive(Default)]
struct SidecarState {
    child: Mutex<Option<CommandChild>>,
    start_lock: tokio::sync::Mutex<()>,
}

struct OrchestratorPaths {
    data_directory: PathBuf,
    env_file: PathBuf,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct OrchestratorStatus {
    connected: bool,
    spawned_by_app: bool,
}

async fn orchestrator_is_healthy() -> bool {
    let address = SocketAddr::from(([127, 0, 0, 1], ORCHESTRATOR_PORT));
    let Ok(Ok(mut stream)) = timeout(
        Duration::from_millis(350),
        TcpStream::connect(address),
    )
    .await
    else {
        return false;
    };
    if !matches!(
        timeout(
            Duration::from_millis(350),
            stream.write_all(
            b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
            ),
        )
        .await,
        Ok(Ok(()))
    ) {
        return false;
    }
    let mut response = Vec::new();
    if !matches!(
        timeout(Duration::from_millis(350), stream.read_to_end(&mut response)).await,
        Ok(Ok(_))
    ) {
        return false;
    }
    let response = String::from_utf8_lossy(&response);
    let Some((headers, body)) = response.split_once("\r\n\r\n") else {
        return false;
    };
    let status_ok = headers.starts_with("HTTP/1.1 200") || headers.starts_with("HTTP/1.0 200");
    let body_ok = body.contains("\"status\": \"ok\"") || body.contains("\"status\":\"ok\"");
    status_ok && body_ok
}

fn orchestrator_paths(app: &AppHandle) -> Result<OrchestratorPaths, String> {
    let configured_directory = std::env::var_os("DAIMON_DESKTOP_DATA_DIR")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from);
    if let Some(directory) = &configured_directory {
        if !directory.is_absolute() {
            return Err("DAIMON_DESKTOP_DATA_DIR precisa ser um caminho absoluto.".to_string());
        }
    }

    #[cfg(debug_assertions)]
    let paths = if let Some(directory) = configured_directory {
        OrchestratorPaths {
            env_file: directory.join(".env"),
            data_directory: directory,
        }
    } else {
        let project_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..")
            .join("..")
            .canonicalize()
            .map_err(|error| format!("Não foi possível localizar a raiz do projeto: {error}"))?;
        OrchestratorPaths {
            data_directory: project_root.join("data"),
            env_file: project_root.join(".env"),
        }
    };

    #[cfg(not(debug_assertions))]
    let paths = if let Some(directory) = configured_directory {
        OrchestratorPaths {
            env_file: directory.join(".env"),
            data_directory: directory,
        }
    } else {
        let directory = app
            .path()
            .app_data_dir()
            .map_err(|error| format!("Não foi possível localizar a pasta de dados do Daimon OS: {error}"))?;
        OrchestratorPaths {
            env_file: directory.join(".env"),
            data_directory: directory,
        }
    };

    std::fs::create_dir_all(&paths.data_directory)
        .map_err(|error| format!("Não foi possível criar a pasta de dados do Daimon OS: {error}"))?;
    Ok(paths)
}

#[tauri::command]
async fn ensure_orchestrator(
    app: AppHandle,
    state: State<'_, SidecarState>,
) -> Result<OrchestratorStatus, String> {
    let _start_guard = state.start_lock.lock().await;
    if orchestrator_is_healthy().await {
        return Ok(OrchestratorStatus {
            connected: true,
            spawned_by_app: false,
        });
    }

    {
        let mut child_slot = state
            .child
            .lock()
            .map_err(|_| "O estado do orquestrador ficou indisponível.".to_string())?;
        if let Some(previous_child) = child_slot.take() {
            let _ = previous_child.kill();
        }
    }

    let paths = orchestrator_paths(&app)?;
    let command = app
        .shell()
        .sidecar(SIDE_CAR_NAME)
        .map_err(|error| format!("O sidecar do orquestrador não está disponível no pacote: {error}"))?
        .env(
            "DAIMON_DATA_DIR",
            paths.data_directory.to_string_lossy().to_string(),
        )
        .env("DAIMON_ALLOW_EXTERNAL_DATA_DIR", "1")
        .env("DAIMON_ENV_FILE", paths.env_file.to_string_lossy().to_string())
        .env("ORCHESTRATOR_PORT", ORCHESTRATOR_PORT.to_string())
        .env(
            "ORCHESTRATOR_SHELL_ORIGINS",
            "http://tauri.localhost,http://127.0.0.1:5173",
        )
        .set_process_group(true)
        .kill_on_drop(true);
    let (mut events, child) = command
        .spawn()
        .map_err(|error| format!("Não foi possível iniciar o sidecar do orquestrador: {error}"))?;
    *state
        .child
        .lock()
        .map_err(|_| "O estado do orquestrador ficou indisponível.".to_string())? = Some(child);

    tauri::async_runtime::spawn(async move {
        while events.recv().await.is_some() {}
    });

    let deadline = tokio::time::Instant::now() + STARTUP_TIMEOUT;
    loop {
        if timeout(Duration::from_millis(750), orchestrator_is_healthy())
            .await
            .unwrap_or(false)
        {
            return Ok(OrchestratorStatus {
                connected: true,
                spawned_by_app: true,
            });
        }
        if tokio::time::Instant::now() >= deadline {
            break;
        }
        sleep(Duration::from_millis(200)).await;
    }

    if let Ok(mut child_slot) = state.child.lock() {
        if let Some(child) = child_slot.take() {
            let _ = child.kill();
        }
    }
    Err("O sidecar iniciou, mas /health não respondeu em 20 segundos. Tente novamente.".to_string())
}

pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState::default())
        .invoke_handler(tauri::generate_handler![ensure_orchestrator])
        .build(tauri::generate_context!())
        .expect("erro ao iniciar Daimon OS");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<SidecarState>() {
                if let Ok(mut child_slot) = state.child.lock() {
                    if let Some(mut child) = child_slot.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}

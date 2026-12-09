use abyss_server::local_host::{LocalHost, LocalHostStatus, OFFICIAL_SERVER_URL};
use serde::Serialize;
use tauri::Manager;
use serde_json::Value;
use std::{
    sync::{mpsc, Arc},
    time::Duration,
};

struct Bridge {
    client: reqwest::Client,
    directory_url: String,
    local_url: String,
    local_host: Arc<LocalHost>,
}

#[derive(Serialize)]
struct InitialConfig {
    directory_url: String,
    server_url: String,
    local_url: String,
    official_server_url: &'static str,
    version: &'static str,
    mobile: bool,
}

#[derive(Serialize)]
struct ApiResponse {
    status: u16,
    body: Value,
}

#[tauri::command]
fn initial_config(state: tauri::State<'_, Bridge>) -> InitialConfig {
    InitialConfig {
        directory_url: state.directory_url.clone(),
        server_url: state.directory_url.clone(),
        local_url: state.local_url.clone(),
        official_server_url: OFFICIAL_SERVER_URL,
        version: env!("CARGO_PKG_VERSION"),
        mobile: cfg!(mobile),
    }
}

#[tauri::command]
async fn start_local_host(state: tauri::State<'_, Bridge>) -> Result<LocalHostStatus, String> {
    let host = Arc::clone(&state.local_host);
    tauri::async_runtime::spawn_blocking(move || host.start())
        .await
        .map_err(|_| "Не удалось запустить локальный хост".to_owned())?
}

#[tauri::command]
async fn stop_local_host(state: tauri::State<'_, Bridge>) -> Result<LocalHostStatus, String> {
    let host = Arc::clone(&state.local_host);
    tauri::async_runtime::spawn_blocking(move || host.stop())
        .await
        .map_err(|_| "Не удалось остановить локальный хост".to_owned())?
}

#[tauri::command]
async fn local_host_status(state: tauri::State<'_, Bridge>) -> Result<LocalHostStatus, String> {
    let host = Arc::clone(&state.local_host);
    tauri::async_runtime::spawn_blocking(move || host.status())
        .await
        .map_err(|_| "Не удалось получить состояние локального хоста".to_owned())?
}

#[tauri::command]
fn toggle_fullscreen(window: tauri::WebviewWindow) -> Result<bool, String> {
    #[cfg(not(mobile))]
    {
        let fullscreen = !window.is_fullscreen().map_err(|e| e.to_string())?;
        window
            .set_fullscreen(fullscreen)
            .map_err(|e| e.to_string())?;
        Ok(fullscreen)
    }
    #[cfg(mobile)]
    {
        // Android's Activity owns immersive mode and landscape orientation.
        // Desktop window setters are not available in the mobile Tauri API.
        let _ = window;
        Ok(true)
    }
}

#[tauri::command]
fn exit_game(app: tauri::AppHandle) {
    app.exit(0);
}

// Only the packaged interface can invoke this bridge. It supports the game API,
// never arbitrary file URLs, redirects, shell commands, or local file access.
#[tauri::command]
async fn api_request(
    state: tauri::State<'_, Bridge>,
    base: String,
    path: String,
    method: String,
    body: Option<Value>,
    token: Option<String>,
) -> Result<ApiResponse, String> {
    let mut origin = reqwest::Url::parse(&base).map_err(|_| "Некорректный адрес сервера")?;
    if !matches!(origin.scheme(), "http" | "https")
        || origin.host_str().is_none()
        || !origin.username().is_empty()
        || origin.password().is_some()
        || origin.query().is_some()
        || origin.fragment().is_some()
    {
        return Err("Требуется HTTP(S)-адрес сервера без логина и параметров".into());
    }
    if !path.starts_with("/api/")
        || path.contains("..")
        || path.contains('\\')
        || path.contains('#')
    {
        return Err("Разрешены только запросы игрового API".into());
    }
    // Origin path is deliberately ignored: all official API routes live at /api.
    origin.set_path("/");
    let url = origin
        .join(&path)
        .map_err(|_| "Некорректный путь запроса")?;
    let verb = match method.to_ascii_uppercase().as_str() {
        "GET" => reqwest::Method::GET,
        "POST" => reqwest::Method::POST,
        _ => return Err("Метод запроса не поддерживается".into()),
    };
    let mut request = state.client.request(verb, url);
    if let Some(t) = token.filter(|t| !t.is_empty()) {
        if t.len() > 256 {
            return Err("Некорректный сеанс".into());
        }
        request = request.bearer_auth(t);
    }
    if let Some(payload) = body {
        if payload.to_string().len() > 64 * 1024 {
            return Err("Слишком большой запрос".into());
        }
        request = request.json(&payload);
    }
    let mut response = request
        .send()
        .await
        .map_err(|_| "Сервер недоступен. Проверьте подключение и IP-адрес.")?;
    let status = response.status().as_u16();
    if response.content_length().unwrap_or(0) > 8 * 1024 * 1024 {
        return Err("Ответ сервера слишком большой".into());
    }
    let mut data = Vec::new();
    while let Some(chunk) = response
        .chunk()
        .await
        .map_err(|_| "Не удалось получить ответ сервера")?
    {
        if data.len().saturating_add(chunk.len()) > 8 * 1024 * 1024 {
            return Err("Ответ сервера слишком большой".into());
        }
        data.extend_from_slice(&chunk);
    }
    let body = serde_json::from_slice(&data).map_err(|_| "Сервер вернул некорректный JSON")?;
    Ok(ApiResponse { status, body })
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // Practice remains isolated on loopback. LAN hosting is started explicitly
    // by a separate command; remote battles use the selected authoritative VPS.
    let (tx, rx) = mpsc::sync_channel::<Result<String, String>>(1);
    std::thread::spawn(move || {
        let runtime = match tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()
        {
            Ok(rt) => rt,
            Err(e) => {
                let _ = tx.send(Err(e.to_string()));
                return;
            }
        };
        runtime.block_on(async move {
            let listener = match tokio::net::TcpListener::bind("127.0.0.1:0").await {
                Ok(listener) => listener,
                Err(e) => {
                    let _ = tx.send(Err(e.to_string()));
                    return;
                }
            };
            let local_url = format!("http://{}", listener.local_addr().unwrap());
            let mut config = abyss_server::Config::default();
            config.public_url = local_url.clone();
            config.server_name = "Локальная тренировка".into();
            let app = abyss_server::application(config);
            let _ = tx.send(Ok(local_url));
            let _ = axum::serve(listener, app).await;
        });
    });
    let local_url = rx
        .recv_timeout(Duration::from_secs(8))
        .expect("Local server initialization timed out")
        .expect("Could not start the local training server");
    let directory_url = std::env::var("ABYSS_SERVER_URL")
        .ok()
        .or_else(|| option_env!("ABYSS_SERVER_URL").map(str::to_owned))
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| OFFICIAL_SERVER_URL.to_owned());
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(12))
        .redirect(reqwest::redirect::Policy::none())
        .user_agent(concat!("ABYSS-FLEET/", env!("CARGO_PKG_VERSION")))
        .build()
        .expect("HTTP client initialization failed");
    tauri::Builder::default()
        .setup(move |app| {
            let data_dir = app.path().app_data_dir()?;
            std::fs::create_dir_all(&data_dir)?;
            app.manage(Bridge {
                client, directory_url, local_url,
                local_host: Arc::new(LocalHost::with_rating_file(
                    abyss_server::local_host::LAN_PORT, data_dir.join("local-ratings.json"),
                )),
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            initial_config,
            start_local_host,
            stop_local_host,
            local_host_status,
            api_request,
            toggle_fullscreen,
            exit_game
        ])
        .run(tauri::generate_context!())
        .expect("ABYSS FLEET application runtime failed");
}

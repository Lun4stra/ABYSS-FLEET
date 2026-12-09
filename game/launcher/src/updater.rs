//! ABYSS FLEET Windows launcher.
//!
//! Updates the separate game executable from the project's public GitHub
//! Releases. This executable never replaces or executes downloaded scripts.
//! Every downloaded game archive is SHA-256 verified before extraction, and
//! the old installation remains available as a one-version backup.

use reqwest::{Client, Url};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    cmp::Ordering,
    fs::{self, File},
    io::{Read, Write},
    path::{Component, Path, PathBuf},
    process::{Child, Command},
    sync::{atomic::{AtomicBool, Ordering as AtomicOrdering}, Mutex},
    time::Duration,
};
use tauri::{AppHandle, Emitter, Manager, State};

const OWNER: &str = "Lun4stra";
const REPOSITORY: &str = "ABYSS-FLEET";
const API_URL: &str = "https://api.github.com/repos/Lun4stra/ABYSS-FLEET/releases/latest";
const ARCHIVE_NAME: &str = "ABYSS-FLEET-Windows-x64.zip";
const CHECKSUM_NAME: &str = "ABYSS-FLEET-Windows-x64.zip.sha256";
const EXE_NAME: &str = "abyss-fleet.exe";
const MAX_ARCHIVE_BYTES: u64 = 750 * 1024 * 1024;
const MAX_EXTRACT_BYTES: u64 = 1200 * 1024 * 1024;
const MAX_FILES: usize = 10_000;

struct LauncherState {
    busy: AtomicBool,
    running_game: Mutex<Option<Child>>,
}

#[derive(Deserialize)]
struct ReleaseAsset {
    name: String,
    browser_download_url: String,
    #[serde(default)]
    size: u64,
}

#[derive(Deserialize)]
struct GithubRelease {
    tag_name: String,
    html_url: String,
    assets: Vec<ReleaseAsset>,
    #[serde(default)]
    prerelease: bool,
    #[serde(default)]
    draft: bool,
}

#[derive(Serialize, Deserialize)]
struct InstalledVersion {
    version: String,
    sha256: String,
}

#[derive(Serialize)]
struct GameStatus {
    installed: bool,
    version: Option<String>,
    running: bool,
    backup_available: bool,
}

#[derive(Serialize)]
struct UpdateCheck {
    installed_version: Option<String>,
    latest_version: String,
    available: bool,
    release_url: String,
}

#[derive(Serialize, Clone)]
struct UpdateProgress {
    stage: String,
    percent: u8,
    downloaded: u64,
    total: u64,
}

fn report(app: &AppHandle, stage: &str, percent: u8, downloaded: u64, total: u64) {
    let _ = app.emit("launcher-progress", UpdateProgress {
        stage: stage.to_owned(),
        percent,
        downloaded,
        total,
    });
}

fn root_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let data = app.path().app_data_dir().map_err(|e| e.to_string())?;
    Ok(data.join("installed-game"))
}

fn installation_dir(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(root_dir(app)?.join("current"))
}

fn read_installed(root: &Path) -> Option<InstalledVersion> {
    let exe = root.join(EXE_NAME);
    if !exe.is_file() {
        return None;
    }
    let manifest = fs::read(root.join("installation.json")).ok()?;
    let installed: InstalledVersion = serde_json::from_slice(&manifest).ok()?;
    parse_version(&installed.version)?;
    Some(installed)
}

fn parse_version(version: &str) -> Option<(u32, u32, u32)> {
    let raw = version.strip_prefix('v').unwrap_or(version);
    let mut parts = raw.split('.');
    let major = parts.next()?.parse().ok()?;
    let minor = parts.next()?.parse().ok()?;
    let patch = parts.next()?.parse().ok()?;
    if parts.next().is_some() {
        return None;
    }
    Some((major, minor, patch))
}

fn version_is_newer(remote: &str, local: &str) -> Result<bool, String> {
    let r = parse_version(remote).ok_or("Некорректный номер версии релиза")?;
    let l = parse_version(local).ok_or("Некорректная установленная версия")?;
    Ok(r.cmp(&l) == Ordering::Greater)
}

fn client() -> Result<Client, String> {
    Client::builder()
        .user_agent(concat!("ABYSS-FLEET-LAUNCHER/", env!("CARGO_PKG_VERSION")))
        .connect_timeout(Duration::from_secs(12))
        .timeout(Duration::from_secs(15 * 60))
        .build()
        .map_err(|e| e.to_string())
}

async fn latest_release(client: &Client) -> Result<GithubRelease, String> {
    let response = client.get(API_URL)
        .header("Accept", "application/vnd.github+json")
        .send().await.map_err(|e| format!("Не удалось проверить GitHub: {e}"))?;
    if response.status().as_u16() == 404 {
        return Err("На GitHub ещё нет опубликованного релиза игры. Дождитесь публикации версии.".into());
    }
    let response = response.error_for_status()
        .map_err(|e| format!("GitHub недоступен: {e}"))?;
    let release: GithubRelease = response.json().await
        .map_err(|e| format!("Ответ GitHub повреждён: {e}"))?;
    if release.draft || release.prerelease || parse_version(&release.tag_name).is_none() {
        return Err("GitHub вернул неподдерживаемый релиз".into());
    }
    Ok(release)
}

fn find_asset<'a>(release: &'a GithubRelease, name: &str) -> Result<&'a ReleaseAsset, String> {
    let asset = release.assets.iter().find(|asset| asset.name == name)
        .ok_or_else(|| format!("В релизе отсутствует файл {name}"))?;
    let url = Url::parse(&asset.browser_download_url)
        .map_err(|_| "Некорректная ссылка релиза")?;
    let path_prefix = format!("/{OWNER}/{REPOSITORY}/releases/download/");
    if url.scheme() != "https" || url.host_str() != Some("github.com")
        || !url.path().starts_with(&path_prefix)
        || !url.path().ends_with(&format!("/{name}"))
        || url.query().is_some() || url.fragment().is_some()
    {
        return Err("Релиз содержит ссылку вне официального репозитория".into());
    }
    Ok(asset)
}

fn sha256_from_file(path: &Path) -> Result<String, String> {
    let mut input = File::open(path).map_err(|e| e.to_string())?;
    let mut digest = Sha256::new();
    let mut buf = [0u8; 128 * 1024];
    loop {
        let len = input.read(&mut buf).map_err(|e| e.to_string())?;
        if len == 0 { break; }
        digest.update(&buf[..len]);
    }
    Ok(format!("{:x}", digest.finalize()))
}

fn parse_checksum(body: &str) -> Result<String, String> {
    let line = body.lines().find(|line| !line.trim().is_empty())
        .ok_or("Пустой файл контрольной суммы")?;
    let mut parts = line.split_whitespace();
    let hash = parts.next().ok_or("Отсутствует SHA-256")?;
    let file = parts.next().map(|name| name.trim_start_matches('*'));
    if hash.len() != 64 || !hash.bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err("Некорректная контрольная сумма SHA-256".into());
    }
    if let Some(name) = file {
        if name != ARCHIVE_NAME {
            return Err("Контрольная сумма относится к другому архиву".into());
        }
    }
    if parts.next().is_some() {
        return Err("Некорректный формат файла SHA-256".into());
    }
    Ok(hash.to_ascii_lowercase())
}

fn unpack_game(archive_path: &Path, destination: &Path) -> Result<(), String> {
    let input = File::open(archive_path).map_err(|e| e.to_string())?;
    let mut archive = zip::ZipArchive::new(input)
        .map_err(|e| format!("Архив не открывается: {e}"))?;
    if archive.len() > MAX_FILES {
        return Err("В архиве слишком много файлов".into());
    }
    let mut total_uncompressed: u64 = 0;
    for index in 0..archive.len() {
        let mut item = archive.by_index(index).map_err(|e| e.to_string())?;
        if item.name().contains('\\') {
            return Err("Архив содержит недопустимый путь".into());
        }
        if item.unix_mode().map(|mode| mode & 0o170000 == 0o120000).unwrap_or(false) {
            return Err("Архив не должен содержать символические ссылки".into());
        }
        let relative = item.enclosed_name()
            .ok_or("Архив содержит небезопасный путь")?;
        if !relative.components().all(|c| matches!(c, Component::Normal(_) | Component::CurDir)) {
            return Err("Архив содержит недопустимый путь".into());
        }
        let output = destination.join(relative);
        if item.is_dir() {
            fs::create_dir_all(&output).map_err(|e| e.to_string())?;
            continue;
        }
        total_uncompressed = total_uncompressed.checked_add(item.size())
            .ok_or("Недопустимый размер распакованных файлов")?;
        if total_uncompressed > MAX_EXTRACT_BYTES {
            return Err("Распакованные файлы превышают допустимый размер".into());
        }
        if let Some(parent) = output.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let mut file = File::create(&output).map_err(|e| e.to_string())?;
        std::io::copy(&mut item, &mut file).map_err(|e| e.to_string())?;
        file.flush().map_err(|e| e.to_string())?;
    }
    if !destination.join(EXE_NAME).is_file() {
        return Err("В обновлении отсутствует abyss-fleet.exe".into());
    }
    Ok(())
}

fn apply_game_update(root: &Path, version: &str, expected_sha: &str, download: &Path)
    -> Result<(), String>
{
    let actual_sha = sha256_from_file(download)?;
    if !actual_sha.eq_ignore_ascii_case(expected_sha) {
        return Err("Контрольная сумма обновления не совпадает. Файл отклонён.".into());
    }
    let stage = root.join("staging");
    let current = root.join("current");
    let backup = root.join("backup");
    if stage.exists() { fs::remove_dir_all(&stage).map_err(|e| e.to_string())?; }
    fs::create_dir_all(&stage).map_err(|e| e.to_string())?;
    unpack_game(download, &stage)?;
    let installed = InstalledVersion { version: version.into(), sha256: actual_sha };
    let manifest = serde_json::to_vec_pretty(&installed).map_err(|e| e.to_string())?;
    fs::write(stage.join("installation.json"), manifest).map_err(|e| e.to_string())?;

    if backup.exists() { fs::remove_dir_all(&backup).map_err(|e| e.to_string())?; }
    let had_current = current.exists();
    if had_current {
        fs::rename(&current, &backup).map_err(|e| format!("Не удалось сохранить прежнюю версию: {e}"))?;
    }
    if let Err(error) = fs::rename(&stage, &current) {
        if had_current {
            let _ = fs::rename(&backup, &current);
        }
        return Err(format!("Не удалось установить новую версию: {error}"));
    }
    Ok(())
}

fn is_game_running(state: &LauncherState) -> Result<bool, String> {
    let mut child = state.running_game.lock().map_err(|_| "Ошибка состояния лаунчера")?;
    if let Some(process) = child.as_mut() {
        match process.try_wait() {
            Ok(None) => return Ok(true),
            Ok(Some(_)) => { *child = None; }
            Err(e) => return Err(format!("Не удалось проверить игру: {e}")),
        }
    }
    Ok(false)
}

fn status_impl(app: &AppHandle, state: &LauncherState) -> Result<GameStatus, String> {
    let root = root_dir(app)?;
    let installed = read_installed(&root.join("current"));
    Ok(GameStatus {
        installed: installed.is_some(),
        version: installed.map(|i| i.version),
        running: is_game_running(state)?,
        backup_available: read_installed(&root.join("backup")).is_some(),
    })
}

#[tauri::command]
fn game_status(app: AppHandle, state: State<'_, LauncherState>) -> Result<GameStatus, String> {
    status_impl(&app, state.inner())
}

#[tauri::command]
async fn check_for_updates(app: AppHandle) -> Result<UpdateCheck, String> {
    let installed = read_installed(&installation_dir(&app)?);
    let release = latest_release(&client()?).await?;
    // Avoid offering an incomplete publication or arbitrary download URLs.
    let _ = find_asset(&release, ARCHIVE_NAME)?;
    let _ = find_asset(&release, CHECKSUM_NAME)?;
    let newer = match &installed {
        Some(local) => version_is_newer(&release.tag_name, &local.version)?,
        None => true,
    };
    Ok(UpdateCheck {
        installed_version: installed.map(|i| i.version),
        latest_version: release.tag_name,
        available: newer,
        release_url: release.html_url,
    })
}

async fn install_impl(app: &AppHandle) -> Result<(), String> {
    let http = client()?;
    report(app, "Проверяем релиз GitHub", 0, 0, 0);
    let release = latest_release(&http).await?;
    let archive_asset = find_asset(&release, ARCHIVE_NAME)?;
    let sha_asset = find_asset(&release, CHECKSUM_NAME)?;
    if archive_asset.size > MAX_ARCHIVE_BYTES {
        return Err("Размер архива превышает ограничение".into());
    }
    if let Some(current) = read_installed(&installation_dir(app)?) {
        if !version_is_newer(&release.tag_name, &current.version)? {
            return Err("Установлена последняя версия игры".into());
        }
    }
    report(app, "Проверяем контрольную сумму", 4, 0, 0);
    let sha_response = http.get(&sha_asset.browser_download_url).send().await
        .map_err(|e| format!("Не удалось получить SHA-256: {e}"))?
        .error_for_status().map_err(|e| e.to_string())?;
    if sha_response.content_length().unwrap_or(0) > 1024 {
        return Err("Файл контрольной суммы слишком большой".into());
    }
    let sha_bytes = sha_response.bytes().await.map_err(|e| e.to_string())?;
    if sha_bytes.len() > 1024 { return Err("Файл контрольной суммы слишком большой".into()); }
    let expected_sha = parse_checksum(std::str::from_utf8(&sha_bytes)
        .map_err(|_| "Некорректная кодировка SHA-256")?)?;

    let root = root_dir(app)?;
    fs::create_dir_all(&root).map_err(|e| e.to_string())?;
    let download = root.join("download.part");
    let response = http.get(&archive_asset.browser_download_url).send().await
        .map_err(|e| format!("Не удалось скачать обновление: {e}"))?
        .error_for_status().map_err(|e| e.to_string())?;
    let total = response.content_length().unwrap_or(archive_asset.size);
    if total > MAX_ARCHIVE_BYTES {
        return Err("Архив превышает допустимый размер".into());
    }
    let mut bytes_downloaded = 0u64;
    let mut response = response;
    let mut file = tokio::fs::File::create(&download).await.map_err(|e| e.to_string())?;
    while let Some(chunk) = response.chunk().await.map_err(|e| e.to_string())? {
        bytes_downloaded = bytes_downloaded.saturating_add(chunk.len() as u64);
        if bytes_downloaded > MAX_ARCHIVE_BYTES {
            return Err("Загрузка превышает допустимый размер".into());
        }
        use tokio::io::AsyncWriteExt;
        file.write_all(&chunk).await.map_err(|e| e.to_string())?;
        let percent = if total > 0 {
            5 + ((bytes_downloaded.saturating_mul(80) / total).min(80) as u8)
        } else { 5 };
        report(app, "Загрузка игры", percent, bytes_downloaded, total);
    }
    use tokio::io::AsyncWriteExt;
    file.flush().await.map_err(|e| e.to_string())?;
    drop(file);
    if archive_asset.size != 0 && bytes_downloaded != archive_asset.size {
        return Err("Загрузка завершена не полностью".into());
    }
    report(app, "Проверяем SHA-256 и устанавливаем", 88, bytes_downloaded, total);
    let root_copy = root.clone();
    let version = release.tag_name.trim_start_matches('v').to_owned();
    let sha = expected_sha.clone();
    let download_copy = download.clone();
    tauri::async_runtime::spawn_blocking(move || {
        apply_game_update(&root_copy, &version, &sha, &download_copy)
    }).await.map_err(|e| format!("Ошибка установки: {e}"))??;
    let _ = tokio::fs::remove_file(download).await;
    report(app, "Игра обновлена", 100, bytes_downloaded, total);
    Ok(())
}

#[tauri::command]
async fn install_latest(app: AppHandle, state: State<'_, LauncherState>) -> Result<GameStatus, String> {
    if state.busy.swap(true, AtomicOrdering::SeqCst) {
        return Err("Обновление уже выполняется".into());
    }
    let running = match is_game_running(state.inner()) {
        Ok(running) => running,
        Err(error) => {
            state.busy.store(false, AtomicOrdering::SeqCst);
            return Err(error);
        }
    };
    if running {
        state.busy.store(false, AtomicOrdering::SeqCst);
        return Err("Закройте игру перед обновлением".into());
    }
    let result = install_impl(&app).await;
    state.busy.store(false, AtomicOrdering::SeqCst);
    result?;
    status_impl(&app, state.inner())
}

#[tauri::command]
fn launch_game(app: AppHandle, state: State<'_, LauncherState>) -> Result<GameStatus, String> {
    if state.busy.load(AtomicOrdering::SeqCst) {
        return Err("Дождитесь завершения обновления".into());
    }
    let game_dir = installation_dir(&app)?;
    if read_installed(&game_dir).is_none() {
        return Err("Игра ещё не установлена. Нажмите «Установить»".into());
    }
    if is_game_running(state.inner())? {
        return Err("Игра уже запущена".into());
    }
    let executable = game_dir.join(EXE_NAME);
    let process = Command::new(&executable)
        .current_dir(&game_dir)
        .spawn()
        .map_err(|e| format!("Не удалось запустить игру: {e}"))?;
    *state.running_game.lock().map_err(|_| "Ошибка запуска игры")? = Some(process);
    status_impl(&app, state.inner())
}

#[tauri::command]
fn restore_previous(app: AppHandle, state: State<'_, LauncherState>) -> Result<GameStatus, String> {
    if state.busy.swap(true, AtomicOrdering::SeqCst) {
        return Err("Дождитесь завершения обновления".into());
    }
    let result = (|| {
        if is_game_running(state.inner())? {
            return Err("Закройте игру перед восстановлением".into());
        }
        let root = root_dir(&app)?;
        let old = root.join("backup");
        if read_installed(&old).is_none() {
            return Err("Нет предыдущей версии для восстановления".into());
        }
        let current = root.join("current");
        let failed = root.join("replaced");
        if failed.exists() { fs::remove_dir_all(&failed).map_err(|e| e.to_string())?; }
        if current.exists() { fs::rename(&current, &failed).map_err(|e| e.to_string())?; }
        if let Err(e) = fs::rename(&old, &current) {
            if failed.exists() { let _ = fs::rename(&failed, &current); }
            return Err(e.to_string());
        }
        if failed.exists() { let _ = fs::remove_dir_all(&failed); }
        status_impl(&app, state.inner())
    })();
    state.busy.store(false, AtomicOrdering::SeqCst);
    result
}

pub fn run() {
    tauri::Builder::default()
        .manage(LauncherState {
            busy: AtomicBool::new(false),
            running_game: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![
            game_status,
            check_for_updates,
            install_latest,
            launch_game,
            restore_previous,
        ])
        .run(tauri::generate_context!())
        .expect("ABYSS FLEET Launcher failed to start");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn semver_rejects_downgrade_and_prerelease() {
        assert_eq!(parse_version("v0.7.0"), Some((0, 7, 0)));
        assert_eq!(parse_version("0.7.1"), Some((0, 7, 1)));
        assert_eq!(parse_version("0.7.1-rc1"), None);
        assert_eq!(version_is_newer("v0.7.1", "0.7.0").unwrap(), true);
        assert_eq!(version_is_newer("v0.7.0", "0.7.1").unwrap(), false);
    }

    #[test]
    fn sha_file_format_rejects_wrong_filename() {
        let hash = "a".repeat(64);
        assert!(parse_checksum(&format!("{}  {}", hash, ARCHIVE_NAME)).is_ok());
        assert!(parse_checksum(&format!("{}  other.zip", hash)).is_err());
        assert!(parse_checksum("invalid").is_err());
    }
}

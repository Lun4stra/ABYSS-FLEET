//! Native updater for ABYSS FLEET. No embedded browser or runtime dependencies.
//! Install layout matches the previous Tauri launcher so existing games survive.

use reqwest::{blocking::Client, Url};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    cmp::Ordering,
    env,
    fs::{self, File},
    io::{Read, Write},
    path::{Component, Path, PathBuf},
    sync::mpsc::Sender,
    time::Duration,
};

pub const API_URL: &str =
    "https://api.github.com/repos/Lun4stra/ABYSS-FLEET/releases/latest";
const ARCHIVE: &str = "ABYSS-FLEET-Windows-x64.zip";
const CHECKSUM: &str = "ABYSS-FLEET-Windows-x64.zip.sha256";
pub const GAME_EXE: &str = "abyss-fleet.exe";
const MAX_DOWNLOAD: u64 = 750 * 1024 * 1024;
const MAX_UNPACK: u64 = 1200 * 1024 * 1024;
const MAX_FILES: usize = 10_000;

#[derive(Clone, Debug)]
pub enum Event {
    Progress {
        stage: String,
        percent: f32,
        downloaded: u64,
        total: u64,
    },
    Checked {
        latest: String,
        update_available: bool,
    },
    Finished(String),
    Failed(String),
}

#[derive(Clone, Debug)]
pub struct LocalGame {
    pub version: Option<String>,
    pub backup_version: Option<String>,
}

#[derive(Deserialize)]
struct ReleaseAsset {
    name: String,
    browser_download_url: String,
    #[serde(default)]
    size: u64,
}

#[derive(Deserialize)]
struct Release {
    tag_name: String,
    #[serde(default)]
    draft: bool,
    #[serde(default)]
    prerelease: bool,
    assets: Vec<ReleaseAsset>,
}

#[derive(serde::Serialize, Deserialize)]
struct Installed {
    version: String,
    sha256: String,
}

fn emit(tx: &Sender<Event>, stage: &str, percent: f32, downloaded: u64, total: u64) {
    let _ = tx.send(Event::Progress {
        stage: stage.to_string(),
        percent: percent.clamp(0.0, 100.0),
        downloaded,
        total,
    });
}

/// Tauri's app_data_dir for identifier dev.abyssfleet.launcher is
/// %APPDATA%\dev.abyssfleet.launcher. Reuse it to preserve installed games.
fn preference_path() -> Option<PathBuf> {
    env::var_os("APPDATA").map(PathBuf::from)
        .map(|dir| dir.join("dev.abyssfleet.launcher").join("install-location.json"))
}

pub fn select_parent(parent: &Path) -> Result<(), String> {
    let root = parent.join("ABYSS FLEET").join("installed-game");
    if root.exists() && fs::read_dir(&root).map_err(|e| e.to_string())?.next().is_some()
        && installed(&root.join("current")).is_none() {
        return Err("В выбранной папке уже есть файлы. Выберите другую папку.".into());
    }
    fs::create_dir_all(&root).map_err(|e| e.to_string())?;
    let path = preference_path().ok_or("Недоступна папка настроек Windows")?;
    fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
    let temp=path.with_extension(format!("{}.tmp",std::process::id()));
    fs::write(&temp, serde_json::to_vec(&root).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    fs::rename(temp,path).map_err(|e| e.to_string())
}

pub fn install_root() -> PathBuf {
    if let Some(root) = preference_path().and_then(|path| fs::read(path).ok())
        .and_then(|bytes| serde_json::from_slice::<PathBuf>(&bytes).ok()).filter(|p| p.is_absolute()) {
        return root;
    }
    let roaming = env::var_os("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            env::var_os("USERPROFILE").map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from("."))
                .join("AppData").join("Roaming")
        });
    let candidates = [
        roaming.join("dev.abyssfleet.launcher").join("installed-game"),
        roaming.join("ABYSS FLEET Launcher").join("installed-game"),
        roaming.join("com.tauri.dev.abyssfleet.launcher").join("installed-game"),
    ];
    for candidate in &candidates {
        if candidate.join("current").join(GAME_EXE).is_file()
            || candidate.join("backup").join(GAME_EXE).is_file()
        {
            return candidate.clone();
        }
    }
    candidates[0].clone()
}

fn installed(path: &Path) -> Option<Installed> {
    if !path.join(GAME_EXE).is_file() {
        return None;
    }
    let bytes = fs::read(path.join("installation.json")).ok()?;
    let item: Installed = serde_json::from_slice(&bytes).ok()?;
    parse_version(&item.version)?;
    Some(item)
}

pub fn local_game() -> LocalGame {
    let root = install_root();
    LocalGame {
        version: installed(&root.join("current")).map(|x| normalize_version(&x.version)),
        backup_version: installed(&root.join("backup")).map(|x| normalize_version(&x.version)),
    }
}

pub fn game_path() -> Result<PathBuf, String> {
    let root = install_root();
    let folder = root.join("current");
    if installed(&folder).is_none() {
        return Err("Игра ещё не установлена. Нажмите «Установить».".into());
    }
    Ok(folder.join(GAME_EXE))
}

fn normalize_version(v: &str) -> String {
    format!("v{}", v.trim_start_matches('v'))
}

fn parse_version(v: &str) -> Option<(u32, u32, u32)> {
    let mut it = v.trim_start_matches('v').split('.');
    let result = (
        it.next()?.parse().ok()?,
        it.next()?.parse().ok()?,
        it.next()?.parse().ok()?,
    );
    if it.next().is_some() { return None; }
    Some(result)
}

pub fn is_newer(remote: &str, current: &str) -> bool {
    match (parse_version(remote), parse_version(current)) {
        (Some(r), Some(c)) => r.cmp(&c) == Ordering::Greater,
        _ => false,
    }
}

fn http_client() -> Result<Client, String> {
    Client::builder()
        .user_agent(concat!("ABYSS-FLEET-NATIVE-LAUNCHER/", env!("CARGO_PKG_VERSION")))
        .connect_timeout(Duration::from_secs(12))
        .timeout(Duration::from_secs(15 * 60))
        .build().map_err(|e| format!("HTTP: {e}"))
}

fn release(client: &Client) -> Result<Release, String> {
    let resp = client.get(API_URL)
        .header("Accept", "application/vnd.github+json")
        .send().map_err(|e| format!("Нет связи с GitHub: {e}"))?
        .error_for_status().map_err(|e| format!("GitHub: {e}"))?;
    let release: Release = resp.json()
        .map_err(|e| format!("Неверный ответ GitHub: {e}"))?;
    if release.draft || release.prerelease || parse_version(&release.tag_name).is_none() {
        return Err("Последний релиз не поддерживается.".into());
    }
    asset(&release, ARCHIVE)?;
    asset(&release, CHECKSUM)?;
    Ok(release)
}

fn asset<'a>(release: &'a Release, wanted: &str) -> Result<&'a ReleaseAsset, String> {
    let found = release.assets.iter().find(|a| a.name == wanted)
        .ok_or_else(|| format!("В релизе отсутствует {wanted}"))?;
    let parsed = Url::parse(&found.browser_download_url)
        .map_err(|_| format!("Некорректная ссылка: {wanted}"))?;
    let path_start = "/Lun4stra/ABYSS-FLEET/releases/download/";
    if parsed.scheme() != "https"
        || parsed.host_str() != Some("github.com")
        || !parsed.path().starts_with(path_start)
        || !parsed.path().ends_with(&format!("/{wanted}"))
        || parsed.query().is_some()
        || parsed.fragment().is_some()
    {
        return Err("Загрузка вне официального репозитория запрещена.".into());
    }
    Ok(found)
}

pub fn check_for_updates() -> Result<(String, bool), String> {
    let r = release(&http_client()?)?;
    let local = local_game().version;
    let available = local.as_ref()
        .map(|v| is_newer(&r.tag_name, v))
        .unwrap_or(true);
    Ok((normalize_version(&r.tag_name), available))
}

fn expected_sha(text: &str) -> Result<String, String> {
    let line = text.lines().find(|l| !l.trim().is_empty())
        .ok_or("Пустая контрольная сумма.")?;
    let mut fields = line.split_whitespace();
    let sha = fields.next().ok_or("Нет SHA-256.")?;
    let filename = fields.next().map(|s| s.trim_start_matches('*'));
    if sha.len() != 64 || !sha.bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err("Неверный формат SHA-256.".into());
    }
    if filename.is_some_and(|s| s != ARCHIVE) || fields.next().is_some() {
        return Err("Контрольная сумма относится к другому архиву.".into());
    }
    Ok(sha.to_ascii_lowercase())
}

fn file_sha256(path: &Path) -> Result<String, String> {
    let mut file = File::open(path).map_err(|e| e.to_string())?;
    let mut hasher = Sha256::new();
    let mut buffer = [0u8; 128 * 1024];
    loop {
        let n = file.read(&mut buffer).map_err(|e| e.to_string())?;
        if n == 0 { break; }
        hasher.update(&buffer[..n]);
    }
    Ok(format!("{:x}", hasher.finalize()))
}

fn unpack(path: &Path, dest: &Path) -> Result<(), String> {
    let file = File::open(path).map_err(|e| e.to_string())?;
    let mut zip = zip::ZipArchive::new(file)
        .map_err(|e| format!("Повреждён ZIP: {e}"))?;
    if zip.len() > MAX_FILES { return Err("Слишком много файлов в архиве.".into()); }
    let mut all_bytes = 0u64;
    for i in 0..zip.len() {
        let mut member = zip.by_index(i).map_err(|e| e.to_string())?;
        if member.name().contains('\\')
            || member.unix_mode().map(|m| m & 0o170000 == 0o120000).unwrap_or(false)
        {
            return Err("Небезопасный путь или ссылка в архиве.".into());
        }
        let rel = member.enclosed_name()
            .ok_or("Небезопасный путь в архиве.")?.to_path_buf();
        if !rel.components().all(|c| matches!(c, Component::Normal(_) | Component::CurDir)) {
            return Err("Небезопасный путь в архиве.".into());
        }
        let target = dest.join(rel);
        if member.is_dir() {
            fs::create_dir_all(&target).map_err(|e| e.to_string())?;
            continue;
        }
        all_bytes = all_bytes.checked_add(member.size())
            .ok_or("Размер архива некорректен.")?;
        if all_bytes > MAX_UNPACK { return Err("Слишком большой объём файлов.".into()); }
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let mut out = File::create(&target).map_err(|e| e.to_string())?;
        std::io::copy(&mut member, &mut out).map_err(|e| e.to_string())?;
        out.flush().map_err(|e| e.to_string())?;
    }
    if !dest.join(GAME_EXE).is_file() {
        return Err("В архиве отсутствует abyss-fleet.exe.".into());
    }
    Ok(())
}

pub fn install_latest(tx: &Sender<Event>) -> Result<String, String> {
    emit(tx, "Проверка релиза", 2.0, 0, 0);
    let client = http_client()?;
    let r = release(&client)?;
    let installed_ver = local_game().version;
    if installed_ver.as_ref().is_some_and(|v| !is_newer(&r.tag_name, v)) {
        return Err("Эта версия игры уже установлена.".into());
    }
    let archive = asset(&r, ARCHIVE)?;
    let checksum = asset(&r, CHECKSUM)?;
    if archive.size > MAX_DOWNLOAD {
        return Err("Размер обновления превышает ограничение.".into());
    }
    let mut sha_resp = client.get(&checksum.browser_download_url).send()
        .map_err(|e| format!("SHA-256: {e}"))?
        .error_for_status().map_err(|e| e.to_string())?;
    if sha_resp.content_length().unwrap_or(0) > 1024 {
        return Err("Некорректный файл SHA-256.".into());
    }
    let mut sha_buf = Vec::new();
    sha_resp.by_ref().take(1025).read_to_end(&mut sha_buf)
        .map_err(|e| e.to_string())?;
    if sha_buf.len() > 1024 { return Err("Слишком большой SHA-256 файл.".into()); }
    let expected = expected_sha(std::str::from_utf8(&sha_buf)
        .map_err(|_| "Неверная кодировка SHA-256.")?)?;
    emit(tx, "Загрузка игры", 5.0, 0, archive.size);

    let root = install_root();
    fs::create_dir_all(&root).map_err(|e| e.to_string())?;
    let temp_zip = root.join("download.part");
    let mut response = client.get(&archive.browser_download_url).send()
        .map_err(|e| format!("Ошибка загрузки: {e}"))?
        .error_for_status().map_err(|e| e.to_string())?;
    let total = response.content_length().unwrap_or(archive.size);
    if total > MAX_DOWNLOAD { return Err("Архив слишком большой.".into()); }
    let mut file = File::create(&temp_zip).map_err(|e| e.to_string())?;
    let mut count = 0u64;
    let mut last_percent = 0u8;
    let mut buffer = [0u8; 128 * 1024];
    loop {
        let n = response.read(&mut buffer).map_err(|e| format!("Ошибка сети: {e}"))?;
        if n == 0 { break; }
        count += n as u64;
        if count > MAX_DOWNLOAD { return Err("Превышен лимит загрузки.".into()); }
        file.write_all(&buffer[..n]).map_err(|e| e.to_string())?;
        let percent = if total > 0 {
            5 + ((count * 78 / total).min(78) as u8)
        } else { 5 };
        if percent != last_percent {
            last_percent = percent;
            emit(tx, "Загрузка игры", percent as f32, count, total);
        }
    }
    file.flush().map_err(|e| e.to_string())?;
    drop(file);
    if archive.size > 0 && archive.size != count {
        return Err("Загрузка неполная.".into());
    }
    emit(tx, "Проверка SHA-256", 86.0, count, total);
    let actual = file_sha256(&temp_zip)?;
    if actual != expected {
        let _ = fs::remove_file(&temp_zip);
        return Err("SHA-256 не совпадает. Обновление отклонено.".into());
    }
    let stage = root.join("staging");
    let current = root.join("current");
    let backup = root.join("backup");
    if stage.exists() { fs::remove_dir_all(&stage).map_err(|e| e.to_string())?; }
    fs::create_dir_all(&stage).map_err(|e| e.to_string())?;
    emit(tx, "Распаковка и установка", 90.0, count, total);
    unpack(&temp_zip, &stage)?;
    let manifest = Installed {
        version: r.tag_name.trim_start_matches('v').to_string(),
        sha256: expected,
    };
    fs::write(stage.join("installation.json"),
        serde_json::to_vec_pretty(&manifest).map_err(|e| e.to_string())?
    ).map_err(|e| e.to_string())?;
    if backup.exists() { fs::remove_dir_all(&backup).map_err(|e| e.to_string())?; }
    let had_current = current.exists();
    if had_current {
        fs::rename(&current, &backup)
            .map_err(|e| format!("Не удалось сохранить старую игру: {e}"))?;
    }
    if let Err(e) = fs::rename(&stage, &current) {
        if had_current { let _ = fs::rename(&backup, &current); }
        return Err(format!("Не удалось установить новую игру: {e}"));
    }
    let _ = fs::remove_file(&temp_zip);
    emit(tx, "Установка завершена", 100.0, count, total);
    Ok(normalize_version(&r.tag_name))
}

pub fn restore_previous() -> Result<String, String> {
    let root = install_root();
    let old = root.join("backup");
    let version = installed(&old)
        .map(|s| normalize_version(&s.version))
        .ok_or("Резервная копия отсутствует.")?;
    let current = root.join("current");
    let replaced = root.join("replaced");
    if replaced.exists() { fs::remove_dir_all(&replaced).map_err(|e| e.to_string())?; }
    if current.exists() {
        fs::rename(&current, &replaced).map_err(|e| e.to_string())?;
    }
    if let Err(e) = fs::rename(&old, &current) {
        if replaced.exists() { let _ = fs::rename(&replaced, &current); }
        return Err(format!("Ошибка восстановления: {e}"));
    }
    if replaced.exists() { let _ = fs::remove_dir_all(replaced); }
    Ok(version)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn version_format() {
        assert_eq!(parse_version("v0.7.1"), Some((0, 7, 1)));
        assert_eq!(parse_version("v0.7.1-beta"), None);
        assert!(is_newer("v0.7.2", "0.7.1"));
        assert!(!is_newer("v0.7.1", "0.7.2"));
    }
    #[test]
    fn checksum_format() {
        let sha = "a".repeat(64);
        assert_eq!(expected_sha(&format!("{sha}  {ARCHIVE}")).unwrap(), sha);
        assert!(expected_sha(&format!("{sha}  wrong.zip")).is_err());
    }
}

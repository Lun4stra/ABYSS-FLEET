'use strict';

const $ = (id) => document.getElementById(id);
const invoke = window.__TAURI__?.core?.invoke;
const listen = window.__TAURI__?.event?.listen;
const play = $('play-button');
const update = $('update-button');
const check = $('check-button');
const restore = $('restore-button');
const state = { installed: false, running: false, version: null, latest: null, available: false, busy: false, backup: false };

function errorText(message) {
  const box = $('error-text');
  box.hidden = !message;
  box.textContent = message ? String(message) : '';
}
function stage(message) { $('update-stage').textContent = message; }
function setProgress(percent, stageName = null, downloaded = 0, total = 0) {
  const value = Number.isFinite(percent) ? Math.min(100, Math.max(0, percent)) : 0;
  $('progress-fill').style.width = `${value}%`;
  $('progress-percent').textContent = `${value}%`;
  $('progress').setAttribute('aria-valuenow', String(value));
  if (stageName) stage(stageName);
  if (total > 0) $('progress-text').textContent = `${(downloaded / 1048576).toFixed(1)} / ${(total / 1048576).toFixed(1)} МБ`;
  else $('progress-text').textContent = value === 100 ? 'Завершено' : 'Ожидание';
}
function paint() {
  $('installed-version').textContent = state.version ?? 'Не установлена';
  $('latest-version').textContent = state.latest ?? 'Неизвестно';
  play.disabled = state.busy || !state.installed || state.running;
  $('play-label').textContent = state.running ? 'Игра уже запущена' : state.installed ? 'ИГРАТЬ' : 'Игра не установлена';
  update.disabled = state.busy || (state.installed && !state.available);
  update.textContent = !state.installed ? 'Установить' : state.available ? 'Обновить' : 'Актуально';
  check.disabled = state.busy;
  restore.disabled = state.busy || state.running || !state.backup;
  $('action-hint').textContent = state.running ? 'Игра запущена. После закрытия её можно открыть снова.' : !state.installed ? 'После публикации релиза на GitHub можно установить игру одним нажатием.' : state.available ? 'Доступно новое обновление. Установи его перед следующим матчем.' : 'Установленная игра доступна даже без подключения к GitHub.';
}
function setStatus(status) {
  state.installed = Boolean(status.installed);
  state.version = status.version || null;
  state.running = Boolean(status.running);
  state.backup = Boolean(status.backup_available);
  paint();
}
async function loadStatus() {
  const status = await invoke('game_status');
  setStatus(status);
}
async function checkUpdates() {
  if (!invoke || state.busy) return;
  state.busy = true;
  errorText(null);
  paint();
  stage('Проверяем GitHub Releases...');
  try {
    await loadStatus();
    const info = await invoke('check_for_updates');
    state.latest = info.latest_version || null;
    state.available = Boolean(info.available);
    stage(state.available ? 'Найдено новое обновление' : 'Последняя версия уже установлена');
    $('network-status').innerHTML = '<span class="dot"></span> GitHub доступен';
  } catch (error) {
    stage('Проверить обновления не удалось');
    $('network-status').textContent = 'GitHub недоступен';
    errorText(error);
  } finally {
    state.busy = false;
    paint();
  }
}
async function installUpdate() {
  if (!invoke || state.busy) return;
  state.busy = true;
  errorText(null);
  paint();
  setProgress(0, 'Начинаем загрузку...');
  try {
    const status = await invoke('install_latest');
    setStatus(status);
    state.latest = status.version || state.latest;
    state.available = false;
    setProgress(100, 'Игра установлена');
  } catch (error) {
    stage('Установка не завершена');
    errorText(error);
    await loadStatus().catch(() => {});
  } finally {
    state.busy = false;
    paint();
  }
}
async function launch() {
  if (!invoke || state.busy) return;
  errorText(null);
  try {
    const status = await invoke('launch_game');
    setStatus(status);
    stage('Игра запущена');
  } catch (error) { errorText(error); }
}
async function restorePrevious() {
  if (!invoke || state.busy) return;
  errorText(null);
  state.busy = true;
  paint();
  try {
    const status = await invoke('restore_previous');
    setStatus(status);
    stage('Предыдущая версия восстановлена');
    state.latest = null;
    state.available = false;
  } catch (error) { errorText(error); }
  finally { state.busy = false; paint(); }
}
play.addEventListener('click', launch);
update.addEventListener('click', installUpdate);
check.addEventListener('click', checkUpdates);
restore.addEventListener('click', restorePrevious);

(async function init() {
  $('footer-version').textContent = 'LAUNCHER 0.7.2';
  paint();
  if (!invoke || !listen) {
    stage('Для проверки и запуска игры откройте Windows-лаунчер');
    $('network-status').textContent = 'Предпросмотр интерфейса';
    update.disabled = true;
    check.disabled = true;
    return;
  }
  try {
    await listen('launcher-progress', (event) => {
      const p = event.payload || {};
      setProgress(Number(p.percent) || 0, p.stage, Number(p.downloaded) || 0, Number(p.total) || 0);
    });
    await loadStatus();
    await checkUpdates();
    // Refresh process state occasionally without repainting a whole window.
    setInterval(() => loadStatus().catch(() => {}), 2500);
  } catch (error) { errorText(error); }
})();

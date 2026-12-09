//! On-demand LAN hosting used by the packaged Windows and Android clients.
//!
//! The controller is independent of Tauri so its real socket lifecycle can be
//! exercised by the server integration tests. No router/NAT settings are changed.
use crate::{application, Config};
#[path = "network.rs"]
mod network;
pub use network::LocalAddress;
use serde::Serialize;
use std::{
    net::{Ipv4Addr, SocketAddr, TcpListener},
    path::PathBuf,
    sync::{mpsc, Mutex},
    thread::{self, JoinHandle},
    time::Duration,
};
use tokio::sync::oneshot;

pub const LAN_PORT: u16 = 8787;
pub const OFFICIAL_SERVER_URL: &str = "http://51.195.41.181:8787";

#[derive(Clone, Debug, Serialize)]
pub struct LocalHostStatus {
    pub running: bool,
    /// Loopback URL for the player who owns the host process.
    pub url: Option<String>,
    pub port: u16,
    /// Reachable adapter IPv4 addresses with port, for guests to enter or copy.
    /// An empty list means no suitable address could be obtained automatically.
    pub addresses: Vec<String>,
    /// Address records retain interface names, including Radmin / other VPNs.
    pub interfaces: Vec<LocalAddress>,
}

struct RunningHost {
    port: u16,
    stop: oneshot::Sender<()>,
    worker: JoinHandle<()>,
}

pub struct LocalHost {
    port: u16,
    rating_file: Option<PathBuf>,
    // Methods are synchronous, run on Tauri's blocking pool, and never hold this
    // mutex across an await. The worker does not acquire this mutex.
    running: Mutex<Option<RunningHost>>,
}

impl Default for LocalHost {
    fn default() -> Self {
        Self::new(LAN_PORT)
    }
}

impl LocalHost {
    /// The client uses Default (8787). Port 0 is useful for isolated socket tests.
    pub fn new(port: u16) -> Self {
        Self {
            port,
            rating_file: None,
            running: Mutex::new(None),
        }
    }

    pub fn with_rating_file(port: u16, path: PathBuf) -> Self {
        Self { port, rating_file: Some(path), running: Mutex::new(None) }
    }

    pub fn start(&self) -> Result<LocalHostStatus, String> {
        let mut running = self.running.lock().map_err(|_| "Хост недоступен")?;
        reap_finished(&mut running);
        if let Some(host) = running.as_ref() {
            return Ok(status(true, host.port));
        }

        // Reserve the requested port once. A failed bind never falls back to a
        // random port, nor connects the owner to some unrelated local process.
        let listener = TcpListener::bind((Ipv4Addr::UNSPECIFIED, self.port)).map_err(|error| {
            if error.kind() == std::io::ErrorKind::AddrInUse {
                format!("Порт {} уже занят. Закройте другой локальный хост или сервер и повторите запуск.", self.port)
            } else {
                format!("Не удалось открыть локальный хост на порту {}: {error}", self.port)
            }
        })?;
        let port = listener.local_addr().map_err(|e| e.to_string())?.port();
        listener.set_nonblocking(true).map_err(|e| e.to_string())?;
        let initial_status = status(true, port);
        let public_url = initial_status
            .addresses
            .first()
            .map(|address| format!("http://{address}"))
            .unwrap_or_default();
        let (ready_tx, ready_rx) = mpsc::sync_channel::<Result<(), String>>(1);
        let (stop_tx, stop_rx) = oneshot::channel();
        let rating_file = self.rating_file.clone();
        let worker = thread::Builder::new().name("abyss-lan-host".into()).spawn(move || {
            let runtime = match tokio::runtime::Builder::new_multi_thread()
                .worker_threads(2).enable_all().build() {
                Ok(runtime) => runtime,
                Err(error) => { let _ = ready_tx.send(Err(error.to_string())); return; }
            };
            runtime.block_on(async move {
                let listener = match tokio::net::TcpListener::from_std(listener) {
                    Ok(listener) => listener,
                    Err(error) => { let _ = ready_tx.send(Err(error.to_string())); return; }
                };
                let config = Config {
                    bind: SocketAddr::from((Ipv4Addr::UNSPECIFIED, port)),
                    public_url,
                    server_name: "Локальный мультиплеер".into(),
                    region: "LAN".into(),
                    rating_file,
                    ..Config::default()
                };
                let app = application(config);
                let (graceful_tx, graceful_rx) = oneshot::channel::<()>();
                let mut server = tokio::spawn(async move {
                    axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>())
                        .with_graceful_shutdown(async { let _ = graceful_rx.await; })
                        .await
                });
                if ready_tx.send(Ok(())).is_err() {
                    let _ = graceful_tx.send(());
                    server.abort();
                    return;
                }
                tokio::select! {
                    _ = &mut server => {},
                    _ = stop_rx => {
                        let _ = graceful_tx.send(());
                        // Keep an incomplete/idle client request from holding the
                        // listening socket or the native exit command forever.
                        if tokio::time::timeout(Duration::from_secs(1), &mut server).await.is_err() {
                            server.abort();
                            let _ = server.await;
                        }
                    }
                }
            });
            runtime.shutdown_timeout(Duration::from_secs(1));
        }).map_err(|e| format!("Не удалось запустить локальный хост: {e}"))?;

        match ready_rx.recv_timeout(Duration::from_secs(8)) {
            Ok(Ok(())) => {
                *running = Some(RunningHost {
                    port,
                    stop: stop_tx,
                    worker,
                });
                Ok(initial_status)
            }
            result => {
                let _ = stop_tx.send(());
                let _ = worker.join();
                Err(match result {
                    Ok(Err(error)) => format!("Не удалось запустить локальный хост: {error}"),
                    Err(_) => "Локальный хост не ответил при запуске. Попробуйте ещё раз.".into(),
                    Ok(Ok(())) => unreachable!(),
                })
            }
        }
    }

    pub fn stop(&self) -> Result<LocalHostStatus, String> {
        let mut running = self.running.lock().map_err(|_| "Хост недоступен")?;
        if let Some(host) = running.take() {
            let _ = host.stop.send(());
            let _ = host.worker.join();
        }
        Ok(status(false, self.port))
    }

    pub fn status(&self) -> Result<LocalHostStatus, String> {
        let mut running = self.running.lock().map_err(|_| "Хост недоступен")?;
        reap_finished(&mut running);
        Ok(match running.as_ref() {
            Some(host) => status(true, host.port),
            None => status(false, self.port),
        })
    }
}

impl Drop for LocalHost {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}

fn reap_finished(running: &mut Option<RunningHost>) {
    if running
        .as_ref()
        .is_some_and(|host| host.worker.is_finished())
    {
        if let Some(host) = running.take() {
            let _ = host.worker.join();
        }
    }
}

fn status(running: bool, port: u16) -> LocalHostStatus {
    let interfaces = if running { network::discover(port) } else { Vec::new() };
    let mut addresses: Vec<String> = interfaces.iter().map(|a| a.address.clone()).collect();
    addresses.dedup();
    LocalHostStatus {
        running, url: running.then(|| format!("http://127.0.0.1:{port}")),
        port, addresses, interfaces,
    }
}

/// Actual active IPv4 interfaces, including LAN and virtual VPN adapters.
pub fn local_ipv4_addresses() -> Vec<Ipv4Addr> {
    let mut addresses: Vec<Ipv4Addr> = network::discover(LAN_PORT).into_iter()
        .filter_map(|a| a.ip.parse().ok()).collect();
    addresses.sort(); addresses.dedup(); addresses
}

#[cfg(test)]
fn suitable_address(ip: Ipv4Addr) -> bool {
    let first = ip.octets()[0];
    first != 0 && !ip.is_loopback() && first < 224 && ip != Ipv4Addr::BROADCAST
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guest_addresses_exclude_loopback_unspecified_and_multicast() {
        for address in [
            "0.0.0.0",
            "127.0.0.1",
            "127.42.1.1",
            "224.0.0.1",
            "255.255.255.255",
        ] {
            assert!(!suitable_address(address.parse().unwrap()), "{address}");
        }
        for address in [
            "192.168.1.7",
            "10.0.0.2",
            "172.16.0.1",
            "169.254.42.1",
            "51.195.41.181",
        ] {
            assert!(suitable_address(address.parse().unwrap()), "{address}");
        }
    }
}

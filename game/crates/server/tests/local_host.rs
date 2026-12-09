use abyss_server::local_host::{local_ipv4_addresses, LocalHost, OFFICIAL_SERVER_URL};
use serde_json::{json, Value};
use std::{
    io::{Read, Write},
    net::{Ipv4Addr, SocketAddrV4, TcpListener, TcpStream},
    sync::{Arc, Barrier},
    thread,
    time::{Duration, Instant},
};

fn request(port: u16, method: &str, path: &str, token: Option<&str>, body: Value) -> (u16, Value) {
    let mut socket = TcpStream::connect_timeout(
        &SocketAddrV4::new(Ipv4Addr::LOCALHOST, port).into(),
        Duration::from_secs(3),
    )
    .unwrap();
    socket
        .set_read_timeout(Some(Duration::from_secs(3)))
        .unwrap();
    socket
        .set_write_timeout(Some(Duration::from_secs(3)))
        .unwrap();
    let body = if method == "GET" {
        String::new()
    } else {
        body.to_string()
    };
    let token = token
        .map(|token| format!("Authorization: Bearer {token}\r\n"))
        .unwrap_or_default();
    let head = format!("{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n{token}\r\n", body.len());
    socket.write_all(head.as_bytes()).unwrap();
    socket.write_all(body.as_bytes()).unwrap();
    let mut bytes = Vec::new();
    socket.read_to_end(&mut bytes).unwrap();
    let boundary = bytes
        .windows(4)
        .position(|part| part == b"\r\n\r\n")
        .unwrap();
    let headers = std::str::from_utf8(&bytes[..boundary]).unwrap();
    let status = headers.split_whitespace().nth(1).unwrap().parse().unwrap();
    let body = serde_json::from_slice(&bytes[boundary + 4..]).unwrap();
    (status, body)
}

#[test]
fn real_host_serves_health_and_two_independent_private_sessions() {
    let host = LocalHost::new(0);
    assert!(!host.status().unwrap().running);
    let started = host.start().unwrap();
    assert!(started.running);
    assert_eq!(
        started.url,
        Some(format!("http://127.0.0.1:{}", started.port))
    );
    let (code, health) = request(started.port, "GET", "/api/health", None, Value::Null);
    assert_eq!(code, 200);
    assert_eq!(health["engine"], "rust");
    let (code, owner) = request(
        started.port,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"Native LAN", "nickname":"HOST", "mode":"advanced", "bots":0}),
    );
    assert_eq!(code, 200, "{owner}");
    let room = owner["room_id"].as_str().unwrap();
    let (code, guest) = request(
        started.port,
        "POST",
        &format!("/api/rooms/{room}/join"),
        None,
        json!({"nickname":"GUEST"}),
    );
    assert_eq!(code, 200, "{guest}");
    assert_ne!(owner["token"], guest["token"]);
    assert_ne!(owner["player_id"], guest["player_id"]);
    for session in [&owner, &guest] {
        let (code, view) = request(
            started.port,
            "GET",
            &format!("/api/rooms/{room}/state"),
            session["token"].as_str(),
            Value::Null,
        );
        assert_eq!(code, 200);
        assert_eq!(view["you"], session["player_id"]);
        assert_eq!(view["players"].as_array().unwrap().len(), 2);
        for player in view["players"].as_array().unwrap() {
            assert_eq!(
                player["board"]["ships"].as_array().unwrap().len(),
                if player["id"] == session["player_id"] {
                    10
                } else {
                    0
                }
            );
        }
    }
    let (code, _) = request(
        started.port,
        "GET",
        &format!("/api/rooms/{room}/state"),
        None,
        Value::Null,
    );
    assert_eq!(code, 401);
    assert!(!host.stop().unwrap().running);
}

#[test]
fn concurrent_start_requests_share_one_listener_and_one_match_store() {
    let host = Arc::new(LocalHost::new(0));
    let barrier = Arc::new(Barrier::new(8));
    let mut workers = Vec::new();
    for _ in 0..8 {
        let host = Arc::clone(&host);
        let barrier = Arc::clone(&barrier);
        workers.push(thread::spawn(move || {
            barrier.wait();
            host.start().unwrap().port
        }));
    }
    let ports: Vec<_> = workers
        .into_iter()
        .map(|worker| worker.join().unwrap())
        .collect();
    assert!(ports.iter().all(|port| *port == ports[0]));
    let port = ports[0];
    let (code, _) = request(
        port,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"One host", "nickname":"HOST", "mode":"classic", "bots":0}),
    );
    assert_eq!(code, 200);
    assert_eq!(host.start().unwrap().port, port);
    let (code, list) = request(port, "GET", "/api/rooms", None, Value::Null);
    assert_eq!(code, 200);
    assert_eq!(list["rooms"].as_array().unwrap().len(), 1);
}

#[test]
fn occupied_port_is_reported_without_creating_a_different_host() {
    let blocker = TcpListener::bind((Ipv4Addr::UNSPECIFIED, 0)).unwrap();
    let port = blocker.local_addr().unwrap().port();
    let host = LocalHost::new(port);
    let error = host.start().unwrap_err();
    assert!(
        error.contains(&port.to_string()) && error.contains("занят"),
        "{error}"
    );
    assert!(!host.status().unwrap().running);
    assert!(host.status().unwrap().url.is_none());
    drop(blocker);
    assert_eq!(host.start().unwrap().port, port);
}

#[test]
fn explicit_stop_releases_port_and_restart_creates_a_fresh_match_store() {
    let reserved = TcpListener::bind((Ipv4Addr::UNSPECIFIED, 0)).unwrap();
    let port = reserved.local_addr().unwrap().port();
    drop(reserved);
    let host = LocalHost::new(port);
    host.start().unwrap();
    request(
        port,
        "POST",
        "/api/rooms",
        None,
        json!({"name":"Old match", "nickname":"HOST", "mode":"classic", "bots":0}),
    );
    assert!(!host.stop().unwrap().running);
    let rebound = TcpListener::bind((Ipv4Addr::UNSPECIFIED, port)).unwrap();
    drop(rebound);
    assert_eq!(host.start().unwrap().port, port);
    let (code, list) = request(port, "GET", "/api/rooms", None, Value::Null);
    assert_eq!(code, 200);
    assert!(list["rooms"].as_array().unwrap().is_empty());
    assert!(!host.stop().unwrap().running);
    assert!(!host.stop().unwrap().running);
}

#[test]
fn dropping_host_stops_idle_connections_and_releases_listener() {
    let host = LocalHost::new(0);
    let port = host.start().unwrap().port;
    let mut idle = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).unwrap();
    idle.write_all(b"GET /api/health HTTP/1.1\r\nHost: localhost\r\n")
        .unwrap();
    let before = Instant::now();
    drop(host);
    assert!(before.elapsed() < Duration::from_secs(3));
    drop(idle);
    assert!(TcpListener::bind((Ipv4Addr::UNSPECIFIED, port)).is_ok());
}

#[test]
fn discovered_guest_addresses_are_real_unicast_and_official_endpoint_is_fixed() {
    assert_eq!(OFFICIAL_SERVER_URL, "http://51.195.41.181:8787");
    let addresses = local_ipv4_addresses();
    let mut unique = addresses.clone();
    unique.sort();
    unique.dedup();
    assert_eq!(addresses.len(), unique.len());
    for address in addresses {
        assert!(!address.is_loopback() && !address.is_unspecified() && !address.is_multicast());
    }
}

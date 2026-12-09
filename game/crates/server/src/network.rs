//! Read-only enumeration of active IPv4 interfaces, including virtual LANs.
use serde::Serialize;
use std::net::{Ipv4Addr, SocketAddr, UdpSocket};

#[derive(Clone, Debug, Serialize)]
pub struct LocalAddress {
    pub address: String,
    pub ip: String,
    pub adapter: String,
    pub description: String,
    pub kind: String,
}

#[derive(Clone, Debug)]
struct Adapter {
    ip: Ipv4Addr,
    name: String,
    description: String,
    wifi: bool,
}

fn usable(ip: Ipv4Addr) -> bool {
    let first = ip.octets()[0];
    first != 0 && !ip.is_loopback() && first < 224 && ip != Ipv4Addr::BROADCAST
}

fn kind(name: &str, description: &str, wifi: bool) -> &'static str {
    let text = format!("{name} {description}").to_lowercase();
    if text.contains("radmin") { "radmin" }
    else if ["vpn", "wireguard", "zerotier", "tailscale", "hamachi", "tun", "tap"].iter().any(|needle| text.contains(needle)) { "vpn" }
    else if wifi || text.contains("wi-fi") || text.contains("wireless") || name.starts_with("wlan") || name.starts_with("wlp") { "wifi" }
    else { "lan" }
}

pub fn discover(port: u16) -> Vec<LocalAddress> {
    let mut found = platform_adapters();
    found.retain(|a| usable(a.ip));
    if found.is_empty() {
        // UDP connect selects a route locally. No packet is sent to these peers.
        for destination in ["192.168.1.1:9", "10.0.0.1:9", "192.168.43.1:9"] {
            if let Ok(socket) = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)) {
                if socket.connect(destination).is_ok() {
                    if let Ok(SocketAddr::V4(address)) = socket.local_addr() {
                        if usable(*address.ip()) {
                            found.push(Adapter { ip: *address.ip(), name: "Сетевой адаптер".into(), description: "Адрес текущего маршрута".into(), wifi: false });
                        }
                    }
                }
            }
        }
    }
    found.sort_by_key(|a| (a.ip.is_link_local(), kind(&a.name, &a.description, a.wifi) != "radmin", a.name.clone(), a.ip.octets()));
    found.dedup_by(|a, b| a.ip == b.ip && a.name == b.name);
    found.into_iter().map(|a| LocalAddress {
        address: format!("{}:{port}", a.ip), ip: a.ip.to_string(),
        kind: kind(&a.name, &a.description, a.wifi).into(),
        adapter: a.name, description: a.description,
    }).collect()
}

#[cfg(any(target_os = "linux", target_os = "android"))]
fn platform_adapters() -> Vec<Adapter> {
    use std::{ffi::{c_char, c_int, c_uint, c_void, CStr}, ptr};
    #[repr(C)] struct SockAddr { family: u16, data: [u8; 14] }
    #[repr(C)] struct SockAddrIn { family: u16, port: u16, address: [u8; 4], zero: [u8; 8] }
    #[repr(C)] struct IfAddrs {
        next: *mut IfAddrs, name: *mut c_char, flags: c_uint, address: *mut SockAddr,
        netmask: *mut SockAddr, destination: *mut SockAddr, data: *mut c_void,
    }
    unsafe extern "C" { fn getifaddrs(addresses: *mut *mut IfAddrs) -> c_int; fn freeifaddrs(addresses: *mut IfAddrs); }
    let mut result = Vec::new(); let mut head = ptr::null_mut();
    // SAFETY: libc owns the linked list until freeifaddrs; AF_INET and nonnull
    // pointers are checked before reading the matching sockaddr_in layout.
    unsafe {
        if getifaddrs(&mut head) != 0 { return result; }
        let mut current = head;
        while !current.is_null() {
            let entry = &*current;
            if entry.flags & 1 != 0 && entry.flags & 8 == 0 && !entry.address.is_null() && (*entry.address).family == 2 {
                let address = &*(entry.address as *const SockAddrIn);
                let name = if entry.name.is_null() { "Сетевой адаптер".into() } else { CStr::from_ptr(entry.name).to_string_lossy().into_owned() };
                result.push(Adapter { ip: Ipv4Addr::from(address.address), description: name.clone(), wifi: name.starts_with("wlan") || name.starts_with("wlp"), name });
            }
            current = entry.next;
        }
        freeifaddrs(head);
    }
    result
}

#[cfg(windows)]
fn platform_adapters() -> Vec<Adapter> {
    use std::{ffi::c_void, mem, ptr};
    // Prefix layouts match Windows SDK iptypes.h / ws2def.h. Next pointers
    // traverse full OS structures; we read only this stable IPv4 prefix.
    #[repr(C)] struct SocketAddress { pointer: *const u8, length: i32 }
    #[repr(C)] struct Unicast { length: u32, flags: u32, next: *const Unicast, address: SocketAddress }
    #[repr(C)] struct AdapterAddress {
        length: u32, index: u32, next: *const AdapterAddress, adapter_name: *const u8,
        unicast: *const Unicast, anycast: *const c_void, multicast: *const c_void, dns: *const c_void,
        dns_suffix: *const u16, description: *const u16, friendly_name: *const u16,
        physical_address: [u8; 8], physical_length: u32, flags: u32, mtu: u32,
        interface_type: u32, operational_status: u32,
    }
    #[link(name = "iphlpapi")]
    unsafe extern "system" {
        fn GetAdaptersAddresses(family: u32, flags: u32, reserved: *mut c_void, addresses: *mut c_void, size: *mut u32) -> u32;
    }
    fn in_buffer(pointer: *const u8, length: usize, start: usize, end: usize) -> bool {
        let address = pointer as usize; address >= start && address.checked_add(length).is_some_and(|last| last <= end)
    }
    unsafe fn wide(pointer: *const u16, start: usize, end: usize) -> String {
        if pointer.is_null() { return String::new(); }
        let mut words = Vec::new();
        for index in 0..1024 {
            let p = pointer.wrapping_add(index);
            if !in_buffer(p.cast(), 2, start, end) { break; }
            // SAFETY: bounds checked above, OS returns aligned UTF-16 strings.
            let word = unsafe { p.read() }; if word == 0 { break; } words.push(word);
        }
        String::from_utf16_lossy(&words)
    }
    let mut size = 15_000u32;
    for _ in 0..3 {
        if size == 0 || size > 4 * 1024 * 1024 { return Vec::new(); }
        let mut buffer = vec![0u64; (size as usize + 7) / 8];
        let start = buffer.as_ptr() as usize; let end = start + buffer.len() * 8;
        // SAFETY: aligned allocation is large enough; pointers are checked
        // against it before reading. Flags skip unused address categories.
        unsafe {
            let status = GetAdaptersAddresses(2, 2 | 4 | 8, ptr::null_mut(), buffer.as_mut_ptr().cast(), &mut size);
            if status == 111 { continue; }
            if status != 0 { return Vec::new(); }
            let mut result = Vec::new(); let mut current = buffer.as_ptr().cast::<AdapterAddress>(); let mut count = 0;
            while !current.is_null() && count < 4096 {
                if !in_buffer(current.cast(), mem::size_of::<AdapterAddress>(), start, end) { break; }
                let entry = &*current; count += 1;
                if entry.operational_status == 1 {
                    let friendly = wide(entry.friendly_name, start, end); let description = wide(entry.description, start, end);
                    let name = if friendly.is_empty() { description.clone() } else { friendly };
                    let mut address = entry.unicast; let mut address_count = 0;
                    while !address.is_null() && address_count < 4096 {
                        if !in_buffer(address.cast(), mem::size_of::<Unicast>(), start, end) { break; }
                        let unicast = &*address; address_count += 1;
                        if unicast.address.length >= 16 && in_buffer(unicast.address.pointer, 16, start, end) {
                            let bytes = std::slice::from_raw_parts(unicast.address.pointer, 16);
                            if u16::from_ne_bytes([bytes[0], bytes[1]]) == 2 {
                                result.push(Adapter { ip: Ipv4Addr::new(bytes[4], bytes[5], bytes[6], bytes[7]), name: name.clone(), description: description.clone(), wifi: entry.interface_type == 71 });
                            }
                        }
                        address = unicast.next;
                    }
                }
                current = entry.next;
            }
            return result;
        }
    }
    Vec::new()
}

#[cfg(not(any(windows, target_os = "linux", target_os = "android")))]
fn platform_adapters() -> Vec<Adapter> { Vec::new() }

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn radmin_is_identified_by_adapter_not_by_address_range() {
        assert_eq!(kind("Ethernet 3", "Famatech Radmin VPN Ethernet Adapter", false), "radmin");
        assert_eq!(kind("Radmin VPN", "", false), "radmin");
        assert_eq!(kind("Ethernet", "Intel", false), "lan");
        assert_eq!(kind("Wi-Fi", "Intel wireless", true), "wifi");
        assert_eq!(kind("wg0", "WireGuard Tunnel", false), "vpn");
        assert!(usable("26.10.20.30".parse().unwrap()));
        assert!(!usable("127.0.0.1".parse().unwrap()));
    }
    #[test] fn actual_discovery_keeps_host_port_and_adapter_names() {
        for address in discover(8787) {
            let ip: Ipv4Addr = address.ip.parse().unwrap();
            assert!(usable(ip)); assert_eq!(address.address, format!("{ip}:8787"));
            assert!(!address.adapter.is_empty());
        }
    }
}

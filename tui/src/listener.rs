use std::os::unix::fs::MetadataExt;

const TABLE: &str = "/proc/net/tcp";
const LISTENING: &str = "0A";

pub fn owners(table: &str, port: u16) -> Vec<u32> {
    let local = format!("{:08X}:{port:04X}", u32::from_ne_bytes([127, 0, 0, 1]));
    table
        .lines()
        .skip(1)
        .filter_map(|line| {
            let fields: Vec<&str> = line.split_whitespace().collect();
            if fields.get(1) != Some(&local.as_str()) || fields.get(3) != Some(&LISTENING) {
                return None;
            }
            fields.get(7)?.parse().ok()
        })
        .collect()
}

pub fn only(found: &[u32], uid: u32) -> bool {
    !found.is_empty() && found.iter().all(|owner| *owner == uid)
}

pub fn ours(port: u16) -> bool {
    let table = match std::fs::read_to_string(TABLE) {
        Err(error) => return error.kind() == std::io::ErrorKind::NotFound,
        Ok(table) => table,
    };
    std::fs::metadata("/proc/self").is_ok_and(|me| only(&owners(&table, port), me.uid()))
}

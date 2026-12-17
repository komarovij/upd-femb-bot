// -*- coding: utf-8 -*-
//! Клиент пульта: те же ручки, что у веб-версии.
use serde_json::Value;

#[derive(Clone, Default)]
pub struct Status {
    pub healthy: bool,
    pub paused: bool,
    pub alive: Vec<(String, bool)>,
    pub pids: Vec<(String, Option<u64>)>,
    pub last_update_age: Option<i64>,
    pub errors: i64,
    pub host_uptime: i64,
}

#[derive(Clone, Default)]
pub struct Stats {
    pub cpu: f64,
    pub cores: i64,
    pub load: [f64; 3],
    pub ram_used: i64,
    pub ram_total: i64,
    pub ram_pct: f64,
    pub disk_used: f64,
    pub disk_total: f64,
    pub disk_pct: f64,
    pub temp: Option<f64>,
    pub bot_pid: Option<u64>,
    pub bot_rss: f64,
}

#[derive(Clone, Default)]
pub struct Snapshot {
    pub status: Status,
    pub stats: Stats,
    pub log: Vec<String>,
}

fn num(value: &Value, key: &str) -> f64 {
    value.get(key).and_then(Value::as_f64).unwrap_or(0.0)
}

#[derive(Clone, Debug)]
pub struct ChatInfo {
    pub chat_id: i64,
    pub chat_type: String,
}


pub struct Client {
    pub host: String,
    pub token: String,
}

impl Client {
    pub fn new(host: &str, token: &str) -> Self {
        Self {
            host: host.trim().trim_end_matches('/').to_string(),
            token: token.trim().to_string(),
        }
    }

    fn get(&self, path: &str) -> Result<Value, String> {
        let url = format!("{}{}", self.host, path);
        let response = ureq::get(&url)
            .header("X-Control-Token", &self.token)
            .call()
            .map_err(|error| error.to_string())?;
        let mut response = response;
        let body = response
            .body_mut()
            .read_to_string()
            .map_err(|error| error.to_string())?;
        serde_json::from_str(&body).map_err(|error| error.to_string())
    }

    pub fn action(&self, action: &str) -> Result<(), String> {
        let url = format!("{}/api/control/action?action={}", self.host, action);
        ureq::post(&url)
            .header("X-Control-Token", &self.token)
            .send_empty()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }

    fn post_json(&self, path: &str, body: &Value) -> Result<Value, String> {
        let url = format!("{}{}", self.host, path);
        let mut response = ureq::post(&url)
            .header("X-Control-Token", &self.token)
            .header("Content-Type", "application/json")
            .send_json(body.clone())
            .map_err(|error| error.to_string())?;
        let text = response
            .body_mut()
            .read_to_string()
            .map_err(|error| error.to_string())?;
        serde_json::from_str(&text).map_err(|error| error.to_string())
    }

    pub fn chats(&self) -> Result<Vec<ChatInfo>, String> {
        let value = self.get("/api/control/chats")?;
        let chats = value
            .get("chats")
            .and_then(Value::as_array)
            .map(|items| {
                items
                    .iter()
                    .filter_map(|item| {
                        Some(ChatInfo {
                            chat_id: item.get("chat_id")?.as_i64()?,
                            chat_type: item
                                .get("chat_type")
                                .and_then(Value::as_str)
                                .unwrap_or_default()
                                .to_string(),
                        })
                    })
                    .collect()
            })
            .unwrap_or_default();
        Ok(chats)
    }

    pub fn say(&self, chat_id: &str, text: &str) -> Result<String, String> {
        let body = serde_json::json!({ "chat_id": chat_id, "text": text });
        let value = self.post_json("/api/control/say", &body)?;
        if value.get("ok").and_then(Value::as_bool).unwrap_or(false) {
            let message_id = value
                .get("message_id")
                .and_then(Value::as_i64)
                .unwrap_or_default();
            let chat = value
                .get("chat")
                .and_then(Value::as_str)
                .unwrap_or(chat_id);
            Ok(format!("ушло в «{chat}», id {message_id}"))
        } else {
            Err(value
                .get("error")
                .and_then(Value::as_str)
                .unwrap_or("Telegram не ответил")
                .to_string())
        }
    }

    pub fn snapshot(&self) -> Result<Snapshot, String> {
        let status = self.get("/api/control/status")?;
        let stats = self.get("/api/control/stats")?;
        let logs = self.get("/api/control/logs?lines=60").unwrap_or(Value::Null);

        let alive = status
            .get("alive")
            .and_then(Value::as_object)
            .map(|map| {
                map.iter()
                    .map(|(name, value)| (name.clone(), value.as_bool().unwrap_or(false)))
                    .collect()
            })
            .unwrap_or_default();

        let pids = status
            .get("pids")
            .and_then(Value::as_object)
            .map(|map| {
                map.iter()
                    .map(|(name, value)| (name.clone(), value.as_u64()))
                    .collect()
            })
            .unwrap_or_default();

        let log = logs
            .get("lines")
            .and_then(Value::as_array)
            .map(|lines| {
                lines
                    .iter()
                    .map(|line| line.as_str().unwrap_or_default().to_string())
                    .collect()
            })
            .unwrap_or_default();

        Ok(Snapshot {
            status: Status {
                healthy: status
                    .get("healthy")
                    .and_then(Value::as_bool)
                    .unwrap_or(false),
                paused: status.get("paused").and_then(Value::as_bool).unwrap_or(false),
                alive,
                pids,
                last_update_age: status.get("last_update_age").and_then(Value::as_i64),
                errors: status.get("errors_in_tail").and_then(Value::as_i64).unwrap_or(0),
                host_uptime: status.get("host_uptime").and_then(Value::as_i64).unwrap_or(0),
            },
            stats: Stats {
                cpu: num(&stats, "cpu"),
                cores: num(&stats, "cpu_count") as i64,
                load: stats
                    .get("load")
                    .and_then(Value::as_array)
                    .map(|items| {
                        let mut out = [0.0; 3];
                        for (index, item) in items.iter().take(3).enumerate() {
                            out[index] = item.as_f64().unwrap_or(0.0);
                        }
                        out
                    })
                    .unwrap_or([0.0; 3]),
                ram_used: num(&stats, "ram_used_mb") as i64,
                ram_total: num(&stats, "ram_total_mb") as i64,
                ram_pct: num(&stats, "ram_percent"),
                disk_used: num(&stats, "disk_used_gb"),
                disk_total: num(&stats, "disk_total_gb"),
                disk_pct: num(&stats, "disk_percent"),
                temp: stats.get("temperature").and_then(Value::as_f64),
                bot_pid: stats
                    .get("bot")
                    .and_then(|bot| bot.get("pid"))
                    .and_then(Value::as_u64),
                bot_rss: stats
                    .get("bot")
                    .and_then(|bot| bot.get("rss_mb"))
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0),
            },
            log,
        })
    }
}

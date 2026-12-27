use anyhow::Result;
use reqwest::StatusCode;
use serde_json::{json, Value};
use std::{env, time::Duration};
use tokio::time::sleep;

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env())
        .init();
    let api = env::var("COLONY_API_URL").unwrap_or_else(|_| "http://127.0.0.1:8080".into());
    let token = env::var("COLONY_API_TOKEN")?;
    let worker = env::var("COLONY_WORKER_ID").unwrap_or_else(|_| "worker-1".into());
    let roles: Vec<String> = env::var("COLONY_WORKER_ROLES")
        .unwrap_or_else(|_| "digestor,scout".into())
        .split(',')
        .map(|x| x.trim().to_string())
        .filter(|x| !x.is_empty())
        .collect();
    let client = reqwest::Client::new();
    loop {
        let r = client
            .post(format!("{api}/v1/tasks/lease"))
            .bearer_auth(&token)
            .json(&json!({"worker_id":worker,"lease_seconds":300,"roles":roles}))
            .send()
            .await?;
        if r.status() == StatusCode::NO_CONTENT {
            sleep(Duration::from_secs(2)).await;
            continue;
        }
        if !r.status().is_success() {
            tracing::warn!(status=%r.status(),"lease failed");
            sleep(Duration::from_secs(5)).await;
            continue;
        }
        let task: Value = r.json().await?;
        let id = task["id"].as_str().unwrap_or_default();
        let kind = task["kind"].as_str().unwrap_or("unknown");
        tracing::info!(%id,%kind,"leased task");

        // v0.1 is intentionally conservative. Real code execution belongs in rootless container/Wasm adapters.
        let (outcome, result) = match kind {
            "health_probe" => ("completed", json!({"worker":worker,"ok":true})),
            "manual_review" => ("needs_human", json!({"reason":"manual reviewer required"})),
            _ => (
                "needs_human",
                json!({"reason":"no safe executor registered for task kind","kind":kind}),
            ),
        };
        let rr = client
            .post(format!("{api}/v1/tasks/{id}/complete"))
            .bearer_auth(&token)
            .json(&json!({"worker_id":worker,"outcome":outcome,"result":result}))
            .send()
            .await?;
        if !rr.status().is_success() {
            tracing::warn!(status=%rr.status(),"completion failed");
        }
    }
}

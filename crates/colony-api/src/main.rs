use axum::{
    body::{Body, Bytes},
    extract::{Path, Query, State},
    http::{HeaderMap, StatusCode},
    response::{Html, IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use chrono::{Duration, Utc};
use colony_core::hashing::sha256_hex;
use colony_core::statgate::{evaluate, StatGateRequest};
use colony_types::{ClaimInput, ClaimRelationInput, WorkPacket};
use serde::Deserialize;
use serde_json::{json, Value};
use sqlx::{postgres::PgPoolOptions, PgPool, Row};
use std::{env, path::PathBuf, sync::Arc};
use tokio::fs;
use tower_http::{services::ServeDir, trace::TraceLayer};
use uuid::Uuid;

#[derive(Clone)]
struct AppState {
    db: PgPool,
    token: Arc<String>,
    human_token: Arc<String>,
    required_gates: Arc<Vec<String>>,
    artifact_root: Arc<PathBuf>,
}

fn authorized(headers: &HeaderMap, state: &AppState) -> bool {
    let Some(v) = headers.get("authorization").and_then(|v| v.to_str().ok()) else {
        return false;
    };
    v.strip_prefix("Bearer ")
        .map(|x| x == state.token.as_str() || x == state.human_token.as_str())
        .unwrap_or(false)
}

fn human_authorized(headers: &HeaderMap, state: &AppState) -> bool {
    headers
        .get("authorization")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.strip_prefix("Bearer "))
        .map(|v| v == state.human_token.as_str())
        .unwrap_or(false)
}

fn hard_gates_pass(packet: &Value, required: &[String]) -> bool {
    let Some(gates) = packet.get("hard_gates").and_then(Value::as_object) else {
        return false;
    };
    !required.is_empty()
        && required
            .iter()
            .all(|key| gates.get(key).and_then(Value::as_bool) == Some(true))
        && gates.values().all(|v| {
            v.as_bool() == Some(true) || v.get("passed").and_then(Value::as_bool) == Some(true)
        })
}

fn resolution_status_allowed(decision: &str, status: &str) -> bool {
    match decision {
        "approve" => status == "needs_human",
        "reject" | "quarantine" => matches!(status, "pending" | "quarantined" | "needs_human"),
        _ => false,
    }
}

async fn auth_guard(
    headers: &HeaderMap,
    state: &AppState,
) -> Result<(), (StatusCode, Json<Value>)> {
    if authorized(headers, state) {
        Ok(())
    } else {
        Err((
            StatusCode::UNAUTHORIZED,
            Json(json!({"error":"unauthorized"})),
        ))
    }
}

async fn event(
    db: &PgPool,
    stream: &str,
    kind: &str,
    actor: &str,
    payload: Value,
) -> anyhow::Result<Uuid> {
    let id = Uuid::new_v4();
    sqlx::query("INSERT INTO events(id,stream,kind,actor,payload) VALUES($1,$2,$3,$4,$5)")
        .bind(id)
        .bind(stream)
        .bind(kind)
        .bind(actor)
        .bind(payload)
        .execute(db)
        .await?;
    Ok(id)
}

async fn health(State(s): State<AppState>) -> impl IntoResponse {
    let db_ok = sqlx::query_scalar::<_, i64>("SELECT 1::int8")
        .fetch_one(&s.db)
        .await
        .is_ok();
    (
        if db_ok {
            StatusCode::OK
        } else {
            StatusCode::SERVICE_UNAVAILABLE
        },
        Json(json!({"ok": db_ok, "service":"sve-tfw-synergy", "version":"1.2.0"})),
    )
}

async fn index() -> Html<&'static str> {
    Html(
        r#"<!doctype html><html><head><meta charset='utf-8'><title>SVE Colony</title></head><body><h1>SVE Colony</h1><p>Static UI is mounted at <a href='/ui/'>/ui/</a>.</p></body></html>"#,
    )
}

#[derive(Debug, Deserialize)]
struct TextFoodInput {
    name: String,
    media_type: Option<String>,
    origin: Option<String>,
    text: String,
    #[serde(default)]
    tags: Vec<String>,
}

async fn ingest_text(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<TextFoodInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let bytes = inp.text.as_bytes();
    let sha = sha256_hex(bytes);
    let sub = &sha[..2];
    let dir = s.artifact_root.join(sub);
    if let Err(e) = fs::create_dir_all(&dir).await {
        return internal(e).into_response();
    }
    let path = dir.join(&sha);
    if !path.exists() {
        if let Err(e) = fs::write(&path, bytes).await {
            return internal(e).into_response();
        }
    }
    let id = Uuid::new_v4();
    let q = sqlx::query(
        r#"INSERT INTO food_sources(id,name,media_type,origin,artifact_sha,tags,metadata)
        VALUES($1,$2,$3,$4,$5,$6,$7) ON CONFLICT DO NOTHING"#,
    )
    .bind(id)
    .bind(&inp.name)
    .bind(inp.media_type.unwrap_or_else(|| "text/plain".into()))
    .bind(inp.origin.unwrap_or_else(|| "manual".into()))
    .bind(&sha)
    .bind(&inp.tags)
    .bind(json!({"bytes":bytes.len()}))
    .execute(&s.db)
    .await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "food",
        "FOOD_INGESTED",
        "api",
        json!({"food_id":id,"sha256":sha,"name":inp.name}),
    )
    .await;
    (StatusCode::CREATED, Json(json!({"id":id,"sha256":sha}))).into_response()
}

#[derive(Debug, Deserialize)]
struct RegisterFoodInput {
    name: String,
    media_type: String,
    origin: String,
    artifact_sha: String,
    #[serde(default)]
    tags: Vec<String>,
    #[serde(default)]
    metadata: Value,
}

async fn register_food(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<RegisterFoodInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let exists = sqlx::query_scalar::<_, i64>("SELECT count(*) FROM artifacts WHERE sha256=$1")
        .bind(&inp.artifact_sha)
        .fetch_one(&s.db)
        .await;
    match exists {
        Ok(0) => {
            return (
                StatusCode::BAD_REQUEST,
                Json(json!({"error":"unknown artifact_sha"})),
            )
                .into_response()
        }
        Err(e) => return internal(e).into_response(),
        _ => {}
    }
    let id = Uuid::new_v4();
    let q=sqlx::query("INSERT INTO food_sources(id,name,media_type,origin,artifact_sha,tags,metadata) VALUES($1,$2,$3,$4,$5,$6,$7)")
        .bind(id).bind(&inp.name).bind(&inp.media_type).bind(&inp.origin).bind(&inp.artifact_sha).bind(&inp.tags).bind(&inp.metadata).execute(&s.db).await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "food",
        "FOOD_REGISTERED",
        "api",
        json!({"food_id":id,"sha256":inp.artifact_sha,"name":inp.name}),
    )
    .await;
    (StatusCode::CREATED, Json(json!({"id":id}))).into_response()
}

async fn upload_artifact(
    State(s): State<AppState>,
    headers: HeaderMap,
    body: Bytes,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let sha = sha256_hex(&body);
    let dir = s.artifact_root.join(&sha[..2]);
    if let Err(e) = fs::create_dir_all(&dir).await {
        return internal(e).into_response();
    }
    let path = dir.join(&sha);
    if !path.exists() {
        if let Err(e) = fs::write(&path, &body).await {
            return internal(e).into_response();
        }
    }
    let rel = path.to_string_lossy().to_string();
    let q = sqlx::query("INSERT INTO artifacts(sha256,size_bytes,path,metadata) VALUES($1,$2,$3,$4) ON CONFLICT (sha256) DO NOTHING")
        .bind(&sha).bind(body.len() as i64).bind(rel).bind(json!({})).execute(&s.db).await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    (
        StatusCode::CREATED,
        Json(json!({"sha256":sha,"size_bytes":body.len()})),
    )
        .into_response()
}

async fn get_artifact(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(sha): Path<String>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    if sha.len() != 64 || !sha.bytes().all(|b| b.is_ascii_hexdigit()) {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error":"invalid sha256"})),
        )
            .into_response();
    }
    let path = s.artifact_root.join(&sha[..2]).join(&sha);
    match fs::read(path).await {
        Ok(bytes) => Response::builder()
            .status(StatusCode::OK)
            .header("content-type", "application/octet-stream")
            .header("etag", sha)
            .body(Body::from(bytes))
            .unwrap()
            .into_response(),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => (
            StatusCode::NOT_FOUND,
            Json(json!({"error":"artifact not found"})),
        )
            .into_response(),
        Err(e) => internal(e).into_response(),
    }
}

async fn create_claim(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<ClaimInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let id = Uuid::new_v4();
    let ct = serde_json::to_value(&inp.claim_type)
        .unwrap_or(json!("idea"))
        .as_str()
        .unwrap_or("idea")
        .to_string();
    let q=sqlx::query("INSERT INTO claims(id,claim_type,statement,source_refs,tags,metadata) VALUES($1,$2,$3,$4,$5,$6)")
        .bind(id).bind(ct).bind(&inp.statement).bind(&inp.source_refs).bind(&inp.tags).bind(&inp.metadata).execute(&s.db).await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "claims",
        "CLAIM_PROPOSED",
        "api",
        json!({"claim_id":id}),
    )
    .await;
    (StatusCode::CREATED, Json(json!({"id":id}))).into_response()
}

#[derive(Debug, Deserialize)]
struct ClaimQuery {
    tags: Option<String>,
    limit: Option<i64>,
}

fn claim_tags(value: Option<&str>) -> Result<Vec<String>, &'static str> {
    let tags = value
        .unwrap_or("")
        .split(',')
        .filter(|x| !x.is_empty())
        .map(str::to_string)
        .collect::<Vec<_>>();
    if tags.len() > 16 || tags.iter().any(|x| x.len() > 160) {
        return Err("invalid claim tags");
    }
    Ok(tags)
}

async fn list_claims(
    State(s): State<AppState>,
    headers: HeaderMap,
    Query(query): Query<ClaimQuery>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let tags = match claim_tags(query.tags.as_deref()) {
        Ok(tags) => tags,
        Err(error) => return (StatusCode::BAD_REQUEST, Json(json!({"error":error}))).into_response(),
    };
    let limit = query.limit.unwrap_or(100).clamp(1, 200);
    let rows = sqlx::query("SELECT id,claim_type,statement,source_refs,tags,metadata,created_at FROM claims WHERE cardinality($1::text[])=0 OR tags @> $1 ORDER BY created_at DESC LIMIT $2")
        .bind(&tags).bind(limit).fetch_all(&s.db).await;
    match rows {
        Ok(rows) => Json(json!({"claims": rows.into_iter().map(|r| json!({
            "id":r.get::<Uuid,_>("id"), "claim_type":r.get::<String,_>("claim_type"),
            "statement":r.get::<String,_>("statement"), "source_refs":r.get::<Vec<String>,_>("source_refs"),
            "tags":r.get::<Vec<String>,_>("tags"), "metadata":r.get::<Value,_>("metadata"),
            "created_at":r.get::<chrono::DateTime<Utc>,_>("created_at")
        })).collect::<Vec<_>>(), "filter_tags":tags})).into_response(),
        Err(e) => internal(e).into_response(),
    }
}

async fn create_relation(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<ClaimRelationInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let id = Uuid::new_v4();
    let rel = serde_json::to_value(&inp.relation)
        .unwrap_or(json!("SUPPORTS"))
        .as_str()
        .unwrap_or("SUPPORTS")
        .to_string();
    let q=sqlx::query("INSERT INTO claim_relations(id,from_claim,to_claim,relation,rationale) VALUES($1,$2,$3,$4,$5)")
        .bind(id).bind(inp.from_claim).bind(inp.to_claim).bind(rel).bind(inp.rationale).execute(&s.db).await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    (StatusCode::CREATED, Json(json!({"id":id}))).into_response()
}

async fn create_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(mut wp): Json<WorkPacket>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let id = wp.id.unwrap_or_else(Uuid::new_v4);
    wp.id = Some(id);
    let cx = serde_json::to_value(&wp.complexity)
        .unwrap()
        .as_str()
        .unwrap()
        .to_string();
    let risk = serde_json::to_value(&wp.risk)
        .unwrap()
        .as_str()
        .unwrap()
        .to_string();
    if wp
        .max_cost_usd
        .map(|v| !v.is_finite() || v <= 0.0)
        .unwrap_or(false)
    {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error":"max_cost_usd must be finite and positive"})),
        )
            .into_response();
    }
    let q=sqlx::query(r#"INSERT INTO tasks(id,kind,role,objective,status,priority,complexity,risk,payload,max_cost_usd)
        VALUES($1,$2,$3,$4,'pending',$5,$6,$7,$8,$9) ON CONFLICT(id) DO NOTHING"#)
        .bind(id).bind(&wp.kind).bind(&wp.role).bind(&wp.objective).bind(wp.priority).bind(&cx).bind(&risk).bind(&wp.payload).bind(wp.max_cost_usd).execute(&s.db).await;
    let inserted = match q {
        Ok(q) => q.rows_affected() > 0,
        Err(e) => return internal(e).into_response(),
    };
    if !inserted {
        let row=sqlx::query("SELECT kind,role,objective,priority,complexity,risk,payload,max_cost_usd FROM tasks WHERE id=$1").bind(id).fetch_one(&s.db).await;
        let r = match row {
            Ok(r) => r,
            Err(e) => return internal(e).into_response(),
        };
        let same = r.get::<String, _>("kind") == wp.kind
            && r.get::<String, _>("role") == wp.role
            && r.get::<String, _>("objective") == wp.objective
            && r.get::<i32, _>("priority") == wp.priority
            && r.get::<String, _>("complexity") == cx
            && r.get::<String, _>("risk") == risk
            && r.get::<Value, _>("payload") == wp.payload
            && r.get::<Option<f64>, _>("max_cost_usd") == wp.max_cost_usd;
        return (
            if same {
                StatusCode::OK
            } else {
                StatusCode::CONFLICT
            },
            Json(if same {
                json!({"id":id,"replayed":true})
            } else {
                json!({"error":"task idempotency conflict"})
            }),
        )
            .into_response();
    }
    let _ = event(
        &s.db,
        "tasks",
        "TASK_CREATED",
        "api",
        json!({"task_id":id,"role":wp.role}),
    )
    .await;
    (StatusCode::CREATED, Json(json!({"id":id}))).into_response()
}

#[derive(Debug, Deserialize)]
struct LeaseRequest {
    worker_id: String,
    #[serde(default = "default_lease_secs")]
    lease_seconds: i64,
    #[serde(default)]
    roles: Vec<String>,
}
fn default_lease_secs() -> i64 {
    300
}

async fn lease_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<LeaseRequest>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let mut tx = match s.db.begin().await {
        Ok(x) => x,
        Err(e) => return internal(e).into_response(),
    };
    let row=sqlx::query(r#"SELECT id,kind,role,objective,priority,complexity,risk,payload,max_cost_usd,attempts FROM tasks
        WHERE (status='pending' OR (status='leased' AND lease_expires_at < now())) AND payload->>'external_queue' IS NULL AND (cardinality($1::text[]) = 0 OR role = ANY($1::text[]))
        ORDER BY priority DESC, created_at ASC FOR UPDATE SKIP LOCKED LIMIT 1"#)
        .bind(&inp.roles).fetch_optional(&mut *tx).await;
    let row = match row {
        Ok(x) => x,
        Err(e) => return internal(e).into_response(),
    };
    let Some(row) = row else {
        let _ = tx.rollback().await;
        return (StatusCode::NO_CONTENT, Json(json!({}))).into_response();
    };
    let id: Uuid = row.get("id");
    let expires = Utc::now() + Duration::seconds(inp.lease_seconds.clamp(30, 3600));
    if let Err(e)=sqlx::query("UPDATE tasks SET status='leased', leased_by=$2, lease_expires_at=$3, attempts=attempts+1 WHERE id=$1")
        .bind(id).bind(&inp.worker_id).bind(expires).execute(&mut *tx).await { return internal(e).into_response(); }
    if let Err(e) = tx.commit().await {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "tasks",
        "TASK_LEASED",
        &inp.worker_id,
        json!({"task_id":id,"expires_at":expires}),
    )
    .await;
    (StatusCode::OK,Json(json!({
        "id":id,"kind":row.get::<String,_>("kind"),"role":row.get::<String,_>("role"),
        "objective":row.get::<String,_>("objective"),"priority":row.get::<i32,_>("priority"),"complexity":row.get::<String,_>("complexity"),
        "risk":row.get::<String,_>("risk"),"payload":row.get::<Value,_>("payload"),
        "max_cost_usd":row.get::<Option<f64>,_>("max_cost_usd"),"attempts":row.get::<i32,_>("attempts")+1
    }))).into_response()
}

async fn lease_specific_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<LeaseRequest>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let expires = Utc::now() + Duration::seconds(inp.lease_seconds.clamp(30, 3600));
    let row=sqlx::query("UPDATE tasks SET status='leased',leased_by=$2,lease_expires_at=$3,attempts=attempts+1 WHERE id=$1 AND (status='pending' OR (status='leased' AND lease_expires_at<now())) AND (cardinality($4::text[])=0 OR role=ANY($4::text[])) RETURNING id,kind,role,objective,priority,complexity,risk,payload,max_cost_usd,attempts")
        .bind(id).bind(&inp.worker_id).bind(expires).bind(&inp.roles).fetch_optional(&s.db).await;
    match row {
        Ok(Some(r))=>Json(json!({"id":r.get::<Uuid,_>("id"),"kind":r.get::<String,_>("kind"),"role":r.get::<String,_>("role"),"objective":r.get::<String,_>("objective"),"priority":r.get::<i32,_>("priority"),"complexity":r.get::<String,_>("complexity"),"risk":r.get::<String,_>("risk"),"payload":r.get::<Value,_>("payload"),"max_cost_usd":r.get::<Option<f64>,_>("max_cost_usd"),"attempts":r.get::<i32,_>("attempts")})).into_response(),
        Ok(None)=>(StatusCode::CONFLICT,Json(json!({"error":"task unavailable for this lease"}))).into_response(),
        Err(e)=>internal(e).into_response()
    }
}

async fn renew_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<LeaseRequest>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let expires = Utc::now() + Duration::seconds(inp.lease_seconds.clamp(30, 3600));
    match sqlx::query("UPDATE tasks SET lease_expires_at=$3 WHERE id=$1 AND leased_by=$2 AND status='leased' AND lease_expires_at>now()")
        .bind(id).bind(&inp.worker_id).bind(expires).execute(&s.db).await {
        Ok(r) if r.rows_affected()==1=>Json(json!({"ok":true,"expires_at":expires})).into_response(),
        Ok(_)=>(StatusCode::CONFLICT,Json(json!({"error":"lease expired or owned by another worker"}))).into_response(),
        Err(e)=>internal(e).into_response()
    }
}

#[derive(Debug, Deserialize)]
struct CompleteTask {
    worker_id: String,
    outcome: String,
    #[serde(default)]
    result: Value,
}
async fn complete_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<CompleteTask>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let status = match inp.outcome.as_str() {
        "completed" => "completed",
        "quarantine" => "quarantined",
        "needs_human" => "needs_human",
        _ => "quarantined",
    };
    let q=sqlx::query("UPDATE tasks SET status=$2, result=$3, completed_at=now() WHERE id=$1 AND leased_by=$4 AND status='leased' AND lease_expires_at>now()")
        .bind(id).bind(status).bind(&inp.result).bind(&inp.worker_id).execute(&s.db).await;
    match q {
        Ok(r) if r.rows_affected() == 1 => {}
        Ok(_) => {
            return (
                StatusCode::CONFLICT,
                Json(json!({"error":"completion rejected: lease not owned/live"})),
            )
                .into_response()
        }
        Err(e) => return internal(e).into_response(),
    }
    let _ = event(
        &s.db,
        "tasks",
        "TASK_FINISHED",
        &inp.worker_id,
        json!({"task_id":id,"status":status}),
    )
    .await;
    Json(json!({"ok":true,"status":status})).into_response()
}

async fn stat_gate(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<StatGateRequest>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let result = evaluate(&req);
    let _ = event(
        &s.db,
        "gates",
        "STAT_GATE_EVALUATED",
        "api",
        serde_json::to_value(&result).unwrap_or(json!({})),
    )
    .await;
    Json(result).into_response()
}

#[derive(Debug, Deserialize)]
struct CertificateInput {
    subject_kind: String,
    subject_id: String,
    #[serde(default)]
    evidence_refs: Vec<String>,
    #[serde(default)]
    gates: Value,
    issuer: String,
    decision: String,
}
async fn create_certificate(
    State(s): State<AppState>,
    headers: HeaderMap,
    Json(inp): Json<CertificateInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    if inp.decision == "accept"
        && (!human_authorized(&headers, &s)
            || !hard_gates_pass(&json!({"hard_gates":inp.gates}), &s.required_gates))
    {
        return (
            StatusCode::FORBIDDEN,
            Json(json!({"error":"accept certificate requires human token and all hard gates"})),
        )
            .into_response();
    }
    let id = Uuid::new_v4();
    let q=sqlx::query("INSERT INTO certificates(id,subject_kind,subject_id,evidence_refs,gates,issuer,decision) VALUES($1,$2,$3,$4,$5,$6,$7)")
        .bind(id).bind(&inp.subject_kind).bind(&inp.subject_id).bind(&inp.evidence_refs).bind(&inp.gates).bind(&inp.issuer).bind(&inp.decision).execute(&s.db).await;
    if let Err(e) = q {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "certificates",
        "CERTIFICATE_ISSUED",
        &inp.issuer,
        json!({"certificate_id":id,"subject":inp.subject_id,"decision":inp.decision}),
    )
    .await;
    (StatusCode::CREATED, Json(json!({"id":id}))).into_response()
}

async fn get_task(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let row=sqlx::query("SELECT id,kind,role,objective,status,priority,complexity,risk,payload,result,max_cost_usd,leased_by,lease_expires_at,created_at,completed_at FROM tasks WHERE id=$1")
        .bind(id).fetch_optional(&s.db).await;
    match row {
        Ok(Some(r))=>Json(json!({
            "id":r.get::<Uuid,_>("id"),"kind":r.get::<String,_>("kind"),"role":r.get::<String,_>("role"),
            "objective":r.get::<String,_>("objective"),"status":r.get::<String,_>("status"),"priority":r.get::<i32,_>("priority"),
            "complexity":r.get::<String,_>("complexity"),"risk":r.get::<String,_>("risk"),"payload":r.get::<Value,_>("payload"),
            "result":r.get::<Value,_>("result"),"max_cost_usd":r.get::<Option<f64>,_>("max_cost_usd"),"leased_by":r.get::<Option<String>,_>("leased_by"),
            "lease_expires_at":r.get::<Option<chrono::DateTime<Utc>>,_>("lease_expires_at"),"created_at":r.get::<chrono::DateTime<Utc>,_>("created_at"),
            "completed_at":r.get::<Option<chrono::DateTime<Utc>>,_>("completed_at")
        })).into_response(),
        Ok(None)=>(StatusCode::NOT_FOUND,Json(json!({"error":"task not found"}))).into_response(),
        Err(e)=>internal(e).into_response()
    }
}

#[derive(Debug, Deserialize)]
struct DeliberationInput {
    actor: String,
    #[serde(default)]
    reviews: Vec<Value>,
    adjudicator: Value,
    packet: Value,
}
async fn attach_deliberation(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<DeliberationInput>,
) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let mut tx = match s.db.begin().await {
        Ok(x) => x,
        Err(e) => return internal(e).into_response(),
    };
    for review in &inp.reviews {
        let rid = Uuid::new_v4();
        let alias = review
            .get("reviewer_alias")
            .and_then(|x| x.as_str())
            .unwrap_or("unknown");
        let family = review
            .get("provider_family")
            .and_then(|x| x.as_str())
            .unwrap_or("unknown");
        let rec = review
            .get("recommendation")
            .and_then(|x| x.as_str())
            .unwrap_or("needs_more_evidence");
        let conf = review.get("confidence").and_then(|x| x.as_f64());
        if let Err(e)=sqlx::query("INSERT INTO model_reviews(id,task_id,reviewer_alias,provider_family,recommendation,confidence,review) VALUES($1,$2,$3,$4,$5,$6,$7)")
            .bind(rid).bind(id).bind(alias).bind(family).bind(rec).bind(conf).bind(review).execute(&mut *tx).await { return internal(e).into_response(); }
    }
    let aid = Uuid::new_v4();
    let a_alias = inp
        .adjudicator
        .get("alias")
        .and_then(|x| x.as_str())
        .unwrap_or("adjudicator");
    let a_family = inp
        .adjudicator
        .get("provider_family")
        .and_then(|x| x.as_str())
        .unwrap_or("unknown");
    let a_rec = inp
        .adjudicator
        .get("review")
        .and_then(|x| x.get("recommendation"))
        .and_then(|x| x.as_str())
        .unwrap_or("needs_more_evidence");
    if let Err(e)=sqlx::query("INSERT INTO adjudications(id,task_id,adjudicator_alias,provider_family,recommendation,packet) VALUES($1,$2,$3,$4,$5,$6)")
        .bind(aid).bind(id).bind(a_alias).bind(a_family).bind(a_rec).bind(&inp.adjudicator).execute(&mut *tx).await { return internal(e).into_response(); }
    if let Err(e) = sqlx::query(
        "UPDATE tasks SET status='needs_human', result=$2, completed_at=now() WHERE id=$1",
    )
    .bind(id)
    .bind(&inp.packet)
    .execute(&mut *tx)
    .await
    {
        return internal(e).into_response();
    }
    if let Err(e) = tx.commit().await {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "deliberation",
        "CONSORTIUM_PACKET_ATTACHED",
        &inp.actor,
        json!({"task_id":id,"adjudication_id":aid}),
    )
    .await;
    Json(json!({"ok":true,"task_id":id,"status":"needs_human"})).into_response()
}

#[derive(Debug, Deserialize)]
struct HumanResolveInput {
    actor: String,
    decision: String,
    rationale: Option<String>,
}

#[derive(Debug, Deserialize)]
struct EvidenceInput {
    actor: String,
    gates: Value,
    #[serde(default)]
    evidence_refs: Vec<String>,
    rationale: String,
}

async fn attach_evidence(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<EvidenceInput>,
) -> impl IntoResponse {
    if !human_authorized(&headers, &s) {
        return (
            StatusCode::FORBIDDEN,
            Json(json!({"error":"human operator token required"})),
        )
            .into_response();
    }
    if !inp.gates.is_object() || inp.evidence_refs.is_empty() || inp.rationale.trim().is_empty() {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error":"gates, artifact evidence_refs and rationale required"})),
        )
            .into_response();
    }
    for sha in &inp.evidence_refs {
        if sha.len() != 64 || !sha.bytes().all(|b| b.is_ascii_hexdigit()) {
            return (
                StatusCode::BAD_REQUEST,
                Json(json!({"error":"evidence_refs must be stored artifact SHA-256 values"})),
            )
                .into_response();
        }
        let exists = sqlx::query_scalar::<_, i64>("SELECT count(*) FROM artifacts WHERE sha256=$1")
            .bind(sha)
            .fetch_one(&s.db)
            .await;
        match exists {
            Ok(0) => {
                return (
                    StatusCode::BAD_REQUEST,
                    Json(json!({"error":"unknown evidence artifact"})),
                )
                    .into_response()
            }
            Err(e) => return internal(e).into_response(),
            _ => {}
        }
    }
    let patch = json!({"hard_gates":inp.gates,"gate_evidence_refs":inp.evidence_refs,"gate_rationale":inp.rationale});
    match sqlx::query("UPDATE tasks SET result=result || $2,status='needs_human' WHERE id=$1 AND status IN ('needs_human','quarantined')")
        .bind(id).bind(&patch).execute(&s.db).await {
        Ok(r) if r.rows_affected()==1=>{
            let _=event(&s.db,"gates","HUMAN_EVIDENCE_ATTACHED",&inp.actor,json!({"task_id":id,"evidence":patch})).await;
            Json(json!({"ok":true,"task_id":id,"status":"needs_human"})).into_response()
        },
        Ok(_)=>(StatusCode::CONFLICT,Json(json!({"error":"task must await review or be quarantined"}))).into_response(),
        Err(e)=>internal(e).into_response()
    }
}
async fn resolve_decision(
    State(s): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<Uuid>,
    Json(inp): Json<HumanResolveInput>,
) -> impl IntoResponse {
    if !human_authorized(&headers, &s) {
        return (
            StatusCode::FORBIDDEN,
            Json(json!({"error":"human operator token required"})),
        )
            .into_response();
    }
    let (decision, status) = match inp.decision.as_str() {
        "approve" => ("approve", "completed"),
        "quarantine" => ("quarantine", "quarantined"),
        "reject" => ("reject", "cancelled"),
        _ => {
            return (
                StatusCode::BAD_REQUEST,
                Json(json!({"error":"decision must be approve|quarantine|reject"})),
            )
                .into_response()
        }
    };
    let mut tx = match s.db.begin().await {
        Ok(x) => x,
        Err(e) => return internal(e).into_response(),
    };
    let row =
        sqlx::query("SELECT result,status FROM tasks WHERE id=$1 AND status IN ('needs_human','pending','quarantined') FOR UPDATE")
            .bind(id)
            .fetch_optional(&mut *tx)
            .await;
    let packet = match row {
        Ok(Some(r)) => {
            if !resolution_status_allowed(decision, &r.get::<String, _>("status")) {
                return (
                    StatusCode::CONFLICT,
                    Json(json!({"error":"only a returned candidate may be approved"})),
                )
                    .into_response();
            }
            r.get::<Value, _>("result")
        }
        Ok(None) => {
            return (
                StatusCode::CONFLICT,
                Json(json!({"error":"task is not awaiting human decision"})),
            )
                .into_response()
        }
        Err(e) => return internal(e).into_response(),
    };
    if decision == "approve" && !hard_gates_pass(&packet, &s.required_gates) {
        return (
            StatusCode::CONFLICT,
            Json(json!({"error":"cannot approve: required hard gates absent or failed"})),
        )
            .into_response();
    }
    let did = Uuid::new_v4();
    if let Err(e)=sqlx::query("INSERT INTO human_decisions(id,task_id,actor,decision,rationale,packet) VALUES($1,$2,$3,$4,$5,$6)")
        .bind(did).bind(id).bind(&inp.actor).bind(decision).bind(&inp.rationale).bind(&packet).execute(&mut *tx).await{return internal(e).into_response();}
    if let Err(e) = sqlx::query("UPDATE tasks SET status=$2 WHERE id=$1")
        .bind(id)
        .bind(status)
        .execute(&mut *tx)
        .await
    {
        return internal(e).into_response();
    }
    if let Err(e) = tx.commit().await {
        return internal(e).into_response();
    }
    let _ = event(
        &s.db,
        "decisions",
        "HUMAN_DECISION",
        &inp.actor,
        json!({"task_id":id,"decision":decision,"decision_id":did,"rationale":inp.rationale}),
    )
    .await;
    Json(json!({"ok":true,"task_id":id,"decision":decision,"status":status,"decision_id":did}))
        .into_response()
}

async fn list_food(State(s): State<AppState>, headers: HeaderMap) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let rows=sqlx::query("SELECT id,name,media_type,origin,artifact_sha,tags,created_at FROM food_sources ORDER BY created_at DESC LIMIT 100")
        .fetch_all(&s.db).await;
    match rows {
        Ok(rows) => {
            let v:Vec<Value>=rows.into_iter().map(|r|json!({"id":r.get::<Uuid,_>("id"),"name":r.get::<String,_>("name"),"media_type":r.get::<String,_>("media_type"),"origin":r.get::<String,_>("origin"),"sha256":r.get::<String,_>("artifact_sha"),"tags":r.get::<Vec<String>,_>("tags"),"created_at":r.get::<chrono::DateTime<Utc>,_>("created_at")})).collect();
            Json(v).into_response()
        }
        Err(e) => internal(e).into_response(),
    }
}

async fn list_tasks(State(s): State<AppState>, headers: HeaderMap) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let rows=sqlx::query("SELECT id,kind,role,objective,status,priority,complexity,risk,leased_by,lease_expires_at,created_at FROM tasks ORDER BY created_at DESC LIMIT 200")
        .fetch_all(&s.db).await;
    match rows {
        Ok(rows) => {
            let v:Vec<Value>=rows.into_iter().map(|r|json!({"id":r.get::<Uuid,_>("id"),"kind":r.get::<String,_>("kind"),"role":r.get::<String,_>("role"),"objective":r.get::<String,_>("objective"),"status":r.get::<String,_>("status"),"priority":r.get::<i32,_>("priority"),"complexity":r.get::<String,_>("complexity"),"risk":r.get::<String,_>("risk"),"leased_by":r.get::<Option<String>,_>("leased_by"),"lease_expires_at":r.get::<Option<chrono::DateTime<Utc>>,_>("lease_expires_at"),"created_at":r.get::<chrono::DateTime<Utc>,_>("created_at")})).collect();
            Json(v).into_response()
        }
        Err(e) => internal(e).into_response(),
    }
}

async fn list_decisions(State(s): State<AppState>, headers: HeaderMap) -> impl IntoResponse {
    if let Err(e) = auth_guard(&headers, &s).await {
        return e.into_response();
    }
    let rows=sqlx::query("SELECT id,kind,role,objective,status,result,created_at FROM tasks WHERE status='needs_human' ORDER BY created_at ASC")
        .fetch_all(&s.db).await;
    match rows{Ok(rows)=>Json(rows.into_iter().map(|r|json!({"id":r.get::<Uuid,_>("id"),"kind":r.get::<String,_>("kind"),"role":r.get::<String,_>("role"),"objective":r.get::<String,_>("objective"),"result":r.get::<Value,_>("result"),"created_at":r.get::<chrono::DateTime<Utc>,_>("created_at")})).collect::<Vec<_>>()).into_response(),Err(e)=>internal(e).into_response()}
}

fn internal<E: std::fmt::Display>(e: E) -> (StatusCode, Json<Value>) {
    (
        StatusCode::INTERNAL_SERVER_ERROR,
        Json(json!({"error":e.to_string()})),
    )
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env())
        .init();
    let db_url = env::var("DATABASE_URL")?;
    let token = env::var("COLONY_API_TOKEN")?;
    let human_token = env::var("COLONY_HUMAN_TOKEN")?;
    anyhow::ensure!(
        token.len() >= 20 && human_token.len() >= 20 && token != human_token,
        "distinct worker/human tokens >=20 chars required"
    );
    let required_gates = env::var("COLONY_REQUIRED_GATES")
        .unwrap_or_else(|_| {
            "unit_tests,invariant_tests,provenance_complete,independent_reproduction".into()
        })
        .split(',')
        .map(|x| x.trim().to_string())
        .filter(|x| !x.is_empty())
        .collect();
    let bind = env::var("COLONY_BIND").unwrap_or_else(|_| "0.0.0.0:8080".into());
    let artifact_root = PathBuf::from(
        env::var("COLONY_ARTIFACT_ROOT").unwrap_or_else(|_| "./data/artifacts".into()),
    );
    fs::create_dir_all(&artifact_root).await?;
    let db = PgPoolOptions::new()
        .max_connections(20)
        .connect(&db_url)
        .await?;
    sqlx::migrate!("../../db/migrations").run(&db).await?;
    let state = AppState {
        db,
        token: Arc::new(token),
        human_token: Arc::new(human_token),
        required_gates: Arc::new(required_gates),
        artifact_root: Arc::new(artifact_root),
    };
    let ui_root = env::var("COLONY_UI_ROOT").unwrap_or_else(|_| "../../ui".into());
    let app = Router::new()
        .route("/", get(index))
        .route("/healthz", get(health))
        .route("/v1/food/text", post(ingest_text))
        .route("/v1/food/register", post(register_food))
        .route("/v1/artifacts", post(upload_artifact))
        .route("/v1/artifacts/{sha}", get(get_artifact))
        .route("/v1/food", get(list_food))
        .route("/v1/claims", post(create_claim).get(list_claims))
        .route("/v1/claims/relations", post(create_relation))
        .route("/v1/tasks", post(create_task).get(list_tasks))
        .route("/v1/tasks/lease", post(lease_task))
        .route("/v1/tasks/{id}", get(get_task))
        .route("/v1/tasks/{id}/lease", post(lease_specific_task))
        .route("/v1/tasks/{id}/renew", post(renew_task))
        .route("/v1/tasks/{id}/complete", post(complete_task))
        .route("/v1/tasks/{id}/deliberation", post(attach_deliberation))
        .route("/v1/tasks/{id}/evidence", post(attach_evidence))
        .route("/v1/gates/stat", post(stat_gate))
        .route("/v1/certificates", post(create_certificate))
        .route("/v1/decisions", get(list_decisions))
        .route("/v1/decisions/{id}/resolve", post(resolve_decision))
        .nest_service("/ui", ServeDir::new(ui_root))
        .layer(TraceLayer::new_for_http())
        .with_state(state);
    let listener = tokio::net::TcpListener::bind(&bind).await?;
    tracing::info!(%bind,"colony api listening");
    axum::serve(listener, app).await?;
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn human_resolution_cannot_approve_unreturned_or_active_work() {
        for status in ["pending", "leased", "quarantined", "completed", "cancelled"] {
            assert!(!super::resolution_status_allowed("approve", status));
        }
        assert!(super::resolution_status_allowed("approve", "needs_human"));
        assert!(super::resolution_status_allowed("reject", "pending"));
        assert!(super::resolution_status_allowed(
            "quarantine",
            "quarantined"
        ));
        assert!(!super::resolution_status_allowed("reject", "leased"));
    }
    use super::*;
    #[test]
    fn approval_fails_closed_on_missing_or_negative_gates() {
        let required = vec!["unit_tests".to_string(), "invariant_tests".to_string()];
        assert!(!hard_gates_pass(&json!({}), &required));
        assert!(!hard_gates_pass(
            &json!({"hard_gates":{"unit_tests":true}}),
            &required
        ));
        assert!(!hard_gates_pass(
            &json!({"hard_gates":{"unit_tests":true,"invariant_tests":false}}),
            &required
        ));
        assert!(hard_gates_pass(
            &json!({"hard_gates":{"unit_tests":true,"invariant_tests":true}}),
            &required
        ));
        assert!(!hard_gates_pass(
            &json!({"hard_gates":{"unit_tests":true,"invariant_tests":true,"regression":false}}),
            &required
        ));
    }

    #[test]
    fn claim_tag_filter_is_exact_and_bounded() {
        assert_eq!(claim_tags(Some("hive,hive-attempt:x")).unwrap(), vec!["hive", "hive-attempt:x"]);
        assert!(claim_tags(Some(&vec!["x"; 17].join(","))).is_err());
        assert!(claim_tags(Some(&"x".repeat(161))).is_err());
    }
}

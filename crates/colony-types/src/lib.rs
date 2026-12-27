use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use uuid::Uuid;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FoodState {
    Raw,
    Digested,
    Residual,
    Quarantined,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ClaimType {
    Idea,
    Hypothesis,
    Requirement,
    Interface,
    Experiment,
    NegativeResult,
    OpenQuestion,
    Decision,
    Invariant,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum RelationType {
    Duplicates,
    Refines,
    Supersedes,
    Contradicts,
    DependsOn,
    Implements,
    Falsifies,
    Supports,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TaskStatus {
    Pending,
    Leased,
    Completed,
    Quarantined,
    NeedsHuman,
    Cancelled,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Complexity {
    Trivial,
    Low,
    Normal,
    High,
    Extreme,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Risk {
    Low,
    Medium,
    High,
    Critical,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkPacket {
    pub id: Option<Uuid>,
    pub kind: String,
    pub role: String,
    pub objective: String,
    #[serde(default)]
    pub priority: i32,
    #[serde(default)]
    pub sources: Vec<String>,
    #[serde(default)]
    pub allowed_tools: Vec<String>,
    #[serde(default)]
    pub forbidden_tools: Vec<String>,
    pub complexity: Complexity,
    pub risk: Risk,
    #[serde(default)]
    pub acceptance: Vec<String>,
    #[serde(default)]
    pub payload: Value,
    pub max_cost_usd: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EventEnvelope {
    pub id: Uuid,
    pub stream: String,
    pub kind: String,
    pub actor: String,
    pub correlation_id: Option<Uuid>,
    pub causation_id: Option<Uuid>,
    pub payload: Value,
    pub created_at: DateTime<Utc>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ClaimInput {
    pub claim_type: ClaimType,
    pub statement: String,
    #[serde(default)]
    pub source_refs: Vec<String>,
    #[serde(default)]
    pub tags: Vec<String>,
    #[serde(default)]
    pub metadata: Value,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ClaimRelationInput {
    pub from_claim: Uuid,
    pub to_claim: Uuid,
    pub relation: RelationType,
    pub rationale: Option<String>,
}

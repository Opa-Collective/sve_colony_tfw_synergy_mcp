use anyhow::{anyhow, Result};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelSpec {
    pub gateway_model: String,
    pub provider_family: String,
    pub cost_tier: u8,
    #[serde(default)]
    pub roles: Vec<String>,
    #[serde(default)]
    pub strengths: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RouteRule {
    #[serde(default)]
    pub roles: Vec<String>,
    #[serde(default)]
    pub complexity: Vec<String>,
    #[serde(default)]
    pub risk: Vec<String>,
    pub prefer: Vec<String>,
    #[serde(default)]
    pub require_independent_provider_family: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModelConfig {
    pub models: HashMap<String, ModelSpec>,
    #[serde(default)]
    pub routes: Vec<RouteRule>,
}

impl ModelConfig {
    pub fn select(
        &self,
        role: &str,
        complexity: &str,
        risk: &str,
        builder_family: Option<&str>,
    ) -> Result<(&str, &ModelSpec)> {
        for rule in &self.routes {
            let role_ok = rule.roles.is_empty() || rule.roles.iter().any(|x| x == role);
            let cx_ok =
                rule.complexity.is_empty() || rule.complexity.iter().any(|x| x == complexity);
            let risk_ok = rule.risk.is_empty() || rule.risk.iter().any(|x| x == risk);
            if !(role_ok && cx_ok && risk_ok) {
                continue;
            }
            for alias in &rule.prefer {
                if let Some(model) = self.models.get(alias) {
                    if !model.roles.is_empty() && !model.roles.iter().any(|x| x == role) {
                        continue;
                    }
                    if rule.require_independent_provider_family {
                        if let Some(bf) = builder_family {
                            if model.provider_family == bf {
                                continue;
                            }
                        }
                    }
                    return Ok((alias.as_str(), model));
                }
            }
        }
        Err(anyhow!(
            "no model route for role={role} complexity={complexity} risk={risk}"
        ))
    }
}

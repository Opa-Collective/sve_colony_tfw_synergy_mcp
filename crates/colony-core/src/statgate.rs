use rand::{Rng, SeedableRng};
use rand_chacha::ChaCha20Rng;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Direction {
    LowerIsBetter,
    HigherIsBetter,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Scale {
    Absolute,
    Relative,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MetricPolicy {
    pub name: String,
    pub direction: Direction,
    pub scale: Scale,
    pub non_inferiority_margin: f64,
    pub confidence: f64,
    pub min_samples: usize,
    pub bootstrap_iterations: usize,
    #[serde(default)]
    pub paired: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StatGateRequest {
    pub baseline: Vec<f64>,
    pub candidate: Vec<f64>,
    pub policy: MetricPolicy,
    pub seed: Option<u64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum GateStatus {
    Accept,
    Quarantine,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StatGateResult {
    pub metric: String,
    pub status: GateStatus,
    pub observed_degradation: f64,
    pub lower_bound: f64,
    pub upper_bound: f64,
    pub margin: f64,
    pub confidence: f64,
    pub n_baseline: usize,
    pub n_candidate: usize,
    pub reason: String,
}

fn mean(xs: &[f64]) -> f64 {
    xs.iter().sum::<f64>() / xs.len() as f64
}

fn degradation(base: f64, cand: f64, direction: &Direction, scale: &Scale) -> f64 {
    let raw = match direction {
        Direction::LowerIsBetter => cand - base,
        Direction::HigherIsBetter => base - cand,
    };
    match scale {
        Scale::Absolute => raw,
        Scale::Relative => {
            let denom = base.abs().max(1e-12);
            raw / denom
        }
    }
}

fn percentile(mut xs: Vec<f64>, q: f64) -> f64 {
    xs.sort_by(|a, b| a.total_cmp(b));
    if xs.is_empty() {
        return f64::NAN;
    }
    let pos = q.clamp(0.0, 1.0) * ((xs.len() - 1) as f64);
    let lo = pos.floor() as usize;
    let hi = pos.ceil() as usize;
    if lo == hi {
        xs[lo]
    } else {
        let w = pos - lo as f64;
        xs[lo] * (1.0 - w) + xs[hi] * w
    }
}

pub fn evaluate(req: &StatGateRequest) -> StatGateResult {
    let p = &req.policy;
    let n_b = req.baseline.len();
    let n_c = req.candidate.len();
    if n_b < p.min_samples || n_c < p.min_samples || n_b == 0 || n_c == 0 {
        return StatGateResult {
            metric: p.name.clone(),
            status: GateStatus::Quarantine,
            observed_degradation: f64::NAN,
            lower_bound: f64::NAN,
            upper_bound: f64::NAN,
            margin: p.non_inferiority_margin,
            confidence: p.confidence,
            n_baseline: n_b,
            n_candidate: n_c,
            reason: "insufficient_samples".into(),
        };
    }
    if p.paired && n_b != n_c {
        return StatGateResult {
            metric: p.name.clone(),
            status: GateStatus::Quarantine,
            observed_degradation: f64::NAN,
            lower_bound: f64::NAN,
            upper_bound: f64::NAN,
            margin: p.non_inferiority_margin,
            confidence: p.confidence,
            n_baseline: n_b,
            n_candidate: n_c,
            reason: "paired_gate_requires_equal_sample_count".into(),
        };
    }

    let observed = degradation(
        mean(&req.baseline),
        mean(&req.candidate),
        &p.direction,
        &p.scale,
    );
    let mut rng = ChaCha20Rng::seed_from_u64(req.seed.unwrap_or(0x5EED_C011_0A11_u64));
    let iters = p.bootstrap_iterations.max(500);
    let mut ds = Vec::with_capacity(iters);

    if p.paired {
        for _ in 0..iters {
            let mut bs = 0.0;
            let mut cs = 0.0;
            for _ in 0..n_b {
                let i = rng.random_range(0..n_b);
                bs += req.baseline[i];
                cs += req.candidate[i];
            }
            ds.push(degradation(
                bs / n_b as f64,
                cs / n_b as f64,
                &p.direction,
                &p.scale,
            ));
        }
    } else {
        for _ in 0..iters {
            let mut bs = 0.0;
            let mut cs = 0.0;
            for _ in 0..n_b {
                bs += req.baseline[rng.random_range(0..n_b)];
            }
            for _ in 0..n_c {
                cs += req.candidate[rng.random_range(0..n_c)];
            }
            ds.push(degradation(
                bs / n_b as f64,
                cs / n_c as f64,
                &p.direction,
                &p.scale,
            ));
        }
    }

    let alpha = (1.0 - p.confidence).clamp(0.0001, 0.5);
    let lower = percentile(ds.clone(), alpha / 2.0);
    let upper = percentile(ds, 1.0 - alpha); // conservative one-sided upper bound
    let (status, reason) = if upper <= p.non_inferiority_margin {
        (GateStatus::Accept, "non_inferiority_supported")
    } else if lower > p.non_inferiority_margin {
        (GateStatus::Quarantine, "measured_regression")
    } else {
        (GateStatus::Quarantine, "inconclusive_non_inferiority")
    };

    StatGateResult {
        metric: p.name.clone(),
        status,
        observed_degradation: observed,
        lower_bound: lower,
        upper_bound: upper,
        margin: p.non_inferiority_margin,
        confidence: p.confidence,
        n_baseline: n_b,
        n_candidate: n_c,
        reason: reason.into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clearly_faster_candidate_passes() {
        let r = evaluate(&StatGateRequest {
            baseline: vec![
                100.0, 101.0, 99.0, 100.5, 100.2, 99.8, 100.1, 100.3, 99.7, 100.0,
            ],
            candidate: vec![90.0, 91.0, 89.0, 90.5, 90.2, 89.8, 90.1, 90.3, 89.7, 90.0],
            policy: MetricPolicy {
                name: "time".into(),
                direction: Direction::LowerIsBetter,
                scale: Scale::Relative,
                non_inferiority_margin: 0.05,
                confidence: 0.95,
                min_samples: 5,
                bootstrap_iterations: 2000,
                paired: false,
            },
            seed: Some(7),
        });
        assert!(matches!(r.status, GateStatus::Accept));
    }

    #[test]
    fn obvious_regression_quarantines() {
        let r = evaluate(&StatGateRequest {
            baseline: vec![100.0; 12],
            candidate: vec![120.0; 12],
            policy: MetricPolicy {
                name: "time".into(),
                direction: Direction::LowerIsBetter,
                scale: Scale::Relative,
                non_inferiority_margin: 0.05,
                confidence: 0.95,
                min_samples: 5,
                bootstrap_iterations: 1000,
                paired: false,
            },
            seed: Some(7),
        });
        assert!(matches!(r.status, GateStatus::Quarantine));
    }
}

//! SVE-ANT lexicon: integer dictionary statistics per modality that merge exactly across shards and houses.
//! ABI: alloc(i32)->i32, run(ptr,len)->i64 (ptr<<32|len of the JSON output); no imports, no floats.
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

#[no_mangle]
pub extern "C" fn alloc(size: i32) -> i32 {
    let mut buf = Vec::<u8>::with_capacity(size as usize);
    let ptr = buf.as_mut_ptr();
    std::mem::forget(buf);
    ptr as i32
}

#[no_mangle]
pub extern "C" fn run(ptr: i32, len: i32) -> i64 {
    let input: Value = serde_json::from_slice(unsafe { std::slice::from_raw_parts(ptr as *const u8, len as usize) }).expect("input must be JSON");
    let output = match input["op"].as_str() {
        Some("learn") => learn(&input),
        Some("merge") => merge(&input),
        _ => panic!("op must be learn|merge"),
    };
    let out = serde_json::to_vec(&output).unwrap();
    let packed = ((out.as_ptr() as i64) << 32) | out.len() as i64;
    std::mem::forget(out);
    packed
}

#[derive(Clone, PartialEq)]
struct Modality {
    items: i64,
    atoms: BTreeMap<String, i64>,
    gram: Vec<i64>,
    sum: Vec<i64>,
}

#[derive(Clone, PartialEq)]
struct Lexicon {
    dim: usize,
    shards: BTreeSet<String>,
    modalities: BTreeMap<String, Modality>,
}

fn fnv(s: &str) -> u64 {
    s.bytes().fold(0xcbf29ce484222325, |h, b| (h ^ b as u64).wrapping_mul(0x100000001b3))
}

fn text_atoms(s: &str) -> Vec<String> {
    let (mut out, mut cur) = (vec![], String::new());
    for c in s.chars().flat_map(char::to_lowercase).chain([' ']) {
        if c.is_alphanumeric() || c == '\'' || c == '-' {
            cur.push(c)
        } else if !cur.is_empty() {
            out.push(std::mem::take(&mut cur))
        }
    }
    out
}

fn signal_atoms(xs: &[i64], quantum: i64) -> Vec<String> {
    let steps: Vec<i64> = xs.windows(2).map(|w| ((w[1] - w[0]) / quantum).clamp(-3, 3)).collect();
    steps.windows(2).map(|w| format!("{:+}{:+}", w[0], w[1])).collect()
}

impl Modality {
    fn new(dim: usize) -> Self {
        Modality { items: 0, atoms: BTreeMap::new(), gram: vec![0; dim * dim], sum: vec![0; dim] }
    }

    fn add(&mut self, atoms: &[String]) {
        let dim = self.sum.len();
        let mut x = vec![0i64; dim];
        for a in atoms {
            *self.atoms.entry(a.clone()).or_default() += 1;
            let (h, w) = (fnv(a), 20 + a.chars().count().min(20) as i64);
            x[(h % dim as u64) as usize] += if (h >> 8) & 1 == 0 { w } else { -w };
        }
        for i in 0..dim {
            self.sum[i] += x[i];
            for j in 0..dim {
                self.gram[i * dim + j] += x[i] * x[j];
            }
        }
        self.items += 1;
    }

    fn absorb(&mut self, other: &Modality) {
        self.items += other.items;
        for (a, c) in &other.atoms {
            *self.atoms.entry(a.clone()).or_default() += c;
        }
        self.gram.iter_mut().zip(&other.gram).for_each(|(a, b)| *a += b);
        self.sum.iter_mut().zip(&other.sum).for_each(|(a, b)| *a += b);
    }
}

impl Lexicon {
    fn absorb(&mut self, other: &Lexicon) {
        assert_eq!(self.dim, other.dim, "lexicon dims differ");
        self.shards.extend(other.shards.iter().cloned());
        for (name, m) in &other.modalities {
            self.modalities.entry(name.clone()).or_insert_with(|| Modality::new(self.dim)).absorb(m);
        }
    }
}

fn learn(input: &Value) -> Value {
    let dim = input.get("dim").map_or(16, |d| d.as_u64().expect("dim must be an integer")) as usize;
    let quantum = input.get("quantum").map_or(1, |q| q.as_i64().expect("quantum must be an integer"));
    let shard = &input["shard"];
    let (set, part, of) = (shard["set"].as_str().expect("shard.set"), shard["part"].as_u64().expect("shard.part"), shard["of"].as_u64().expect("shard.of"));
    assert!((1..=64).contains(&dim) && quantum > 0 && part < of, "need dim 1..64, quantum > 0, part < of");
    assert!(!set.is_empty() && set.len() <= 64 && set.chars().all(|c| c.is_ascii_alphanumeric() || "_.-".contains(c)), "shard.set must be [A-Za-z0-9_.-]{{1,64}}");
    let mut lex = Lexicon { dim, shards: BTreeSet::from([format!("{set}:{part}/{of}")]), modalities: BTreeMap::new() };
    for (name, items) in input["data"].as_object().expect("data must map modality -> items") {
        let m = lex.modalities.entry(name.clone()).or_insert_with(|| Modality::new(dim));
        for (_, item) in items.as_array().expect("modality items must be a list").iter().enumerate().filter(|(i, _)| *i as u64 % of == part) {
            m.add(&match item {
                Value::String(s) => text_atoms(s),
                Value::Array(xs) => signal_atoms(&xs.iter().map(|x| x.as_i64().expect("signal samples must be integers")).collect::<Vec<_>>(), quantum),
                _ => panic!("item must be text or an integer list"),
            });
        }
    }
    report(&lex, json!({}))
}

fn parse(v: &Value) -> Lexicon {
    assert_eq!(v["kind"], "sve-lexicon/1", "gathered value is not an sve-lexicon/1");
    let dim = v["dim"].as_u64().expect("dim") as usize;
    let ints = |x: &Value| x.as_array().expect("integer list").iter().map(|n| n.as_i64().expect("integer")).collect::<Vec<i64>>();
    let modalities = v["modalities"].as_object().expect("modalities").iter().map(|(name, m)| {
        let m = Modality { items: m["items"].as_i64().expect("items"), gram: ints(&m["gram"]), sum: ints(&m["sum"]),
                           atoms: m["atoms"].as_object().expect("atoms").iter().map(|(a, c)| (a.clone(), c.as_i64().expect("atom count"))).collect() };
        assert!(m.gram.len() == dim * dim && m.sum.len() == dim, "gram/sum shape differs from dim");
        (name.clone(), m)
    }).collect();
    Lexicon { dim, modalities, shards: v["shards"].as_array().expect("shards").iter().map(|s| s.as_str().expect("shard label").to_string()).collect() }
}

/// Replicas must be identical; each complete partition of a shard set is merged, and all partitions of one set
/// (e.g. /1 witness and /2 sons) must agree exactly. Sets are then added to the optional base dictionary.
fn merge(input: &Value) -> Value {
    let gathered: Vec<Lexicon> = input["gathered"].as_array().expect("gathered must be a list").iter().map(parse).collect();
    let mut dict = input.get("base").filter(|b| !b.is_null()).map(parse);
    let (mut conflicts, mut replicas) = (vec![], 0);
    let mut unique: BTreeMap<String, Lexicon> = BTreeMap::new();
    for lex in gathered {
        assert_eq!(lex.shards.len(), 1, "gathered lexicons must be single learn shards; pass merged dictionaries as base");
        let label = lex.shards.iter().next().unwrap().clone();
        match unique.get(&label) {
            Some(seen) if *seen == lex => replicas += 1,
            Some(_) => conflicts.push(format!("replicas of {label} disagree")),
            None => { unique.insert(label, lex); }
        }
    }
    let mut groups: BTreeMap<(String, u64), BTreeMap<u64, Lexicon>> = BTreeMap::new();
    for (label, lex) in unique {
        let (set, frac) = label.rsplit_once(':').unwrap();
        let (part, of) = frac.split_once('/').unwrap();
        groups.entry((set.to_string(), of.parse().unwrap())).or_default().insert(part.parse().unwrap(), lex);
    }
    let (mut sets, mut partitions): (BTreeMap<String, Lexicon>, BTreeMap<String, BTreeMap<String, String>>) = (BTreeMap::new(), BTreeMap::new());
    for ((set, of), parts) in groups {
        let missing: Vec<u64> = (0..of).filter(|p| !parts.contains_key(p)).collect();
        let status = partitions.entry(set.clone()).or_default();
        if !missing.is_empty() {
            status.insert(format!("/{of}"), format!("missing parts {missing:?}"));
            conflicts.push(format!("{set}: partition /{of} misses parts {missing:?}"));
            continue;
        }
        let mut merged = parts[&0].clone();
        parts.values().skip(1).for_each(|p| merged.absorb(p));
        match sets.get(&set) {
            Some(prev) if prev.modalities == merged.modalities => { status.insert(format!("/{of}"), "complete, agrees with reference".into()); }
            Some(_) => { status.insert(format!("/{of}"), "complete, DISAGREES with reference".into()); conflicts.push(format!("{set}: partition /{of} disagrees")); }
            None => { status.insert(format!("/{of}"), "complete, reference".into()); sets.insert(set, merged); }
        }
    }
    for (set, lex) in sets {
        let base = dict.get_or_insert_with(|| Lexicon { dim: lex.dim, shards: BTreeSet::new(), modalities: BTreeMap::new() });
        if base.shards.iter().any(|s| s.starts_with(&format!("{set}:"))) {
            conflicts.push(format!("{set}: already learned in base"));
            continue;
        }
        base.absorb(&lex);
    }
    let dict = dict.expect("merge needs gathered lexicons or a base");
    report(&dict, json!({"replicas_identical": replicas, "partitions": partitions, "agree": conflicts.is_empty(), "conflicts": conflicts}))
}

fn report(lex: &Lexicon, checks: Value) -> Value {
    let (mut modalities, mut passport, mut lines) = (serde_json::Map::new(), serde_json::Map::new(), vec![]);
    for (name, m) in &lex.modalities {
        let trace: i128 = (0..lex.dim).map(|i| m.gram[i * lex.dim + i] as i128).sum();
        let frob2: i128 = m.gram.iter().map(|g| (*g as i128) * (*g as i128)).sum();
        let participation = if frob2 > 0 { (trace * trace * 1000 / frob2) as i64 } else { 0 };
        let mut top: Vec<(&String, &i64)> = m.atoms.iter().collect();
        top.sort_by(|a, b| b.1.cmp(a.1).then(a.0.cmp(b.0)));
        let top: Vec<String> = top.iter().take(5).map(|(a, c)| format!("{a}x{c}")).collect();
        lines.push(format!("{name}: {} items, {} atoms, eff.rank {}.{:03}, top {}", m.items, m.atoms.len(), participation / 1000, participation % 1000, top.join(" ")));
        modalities.insert(name.clone(), json!({"items": m.items, "atoms": m.atoms, "gram": m.gram, "sum": m.sum}));
        // E_wedge = ((tr G)^2 - ||G||_F^2) / 2 = e2(lambda): total bivector energy of the Gram (Phase Algebra passport).
        passport.insert(name.clone(), json!({"trace": trace.to_string(), "frob2": frob2.to_string(), "wedge_energy": ((trace * trace - frob2) / 2).to_string(), "participation_milli": participation}));
    }
    let shards: Vec<&String> = lex.shards.iter().collect();
    let verdict = match checks.get("agree") {
        Some(agree) => format!("agree={agree}; replicas_identical={}; partitions {}; conflicts {}; ", checks["replicas_identical"], checks["partitions"], checks["conflicts"]),
        None => String::new(),
    };
    let mut summary = format!("{verdict}shards {}; {}", shards.iter().map(|s| s.as_str()).collect::<Vec<_>>().join(","), lines.join("; "));
    summary.truncate(summary.char_indices().nth(600).map_or(summary.len(), |(i, _)| i));
    json!({"kind": "sve-lexicon/1", "dim": lex.dim, "shards": shards, "modalities": modalities, "passport": passport, "checks": checks, "summary": summary})
}

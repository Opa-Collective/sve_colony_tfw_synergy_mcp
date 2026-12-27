# Food Intelligence — v0.3

## Thesis
The colony should use LLMs to read food, but an LLM summary must never become the new source of truth. The original artifact is immutable evidence; extraction, chunking, embeddings, summaries, claims, and task proposals are derived layers with reversible provenance.

## Five-layer memory
1. **Original layer** — PDF/code/archive/dialogue bytes, SHA-256 addressed.
2. **Text layer** — page/member/file-preserving extraction and chunks.
3. **Retrieval layer** — exact hashes + PostgreSQL lexical search + Qdrant vectors.
4. **Interpretation layer** — local Reader/Critic/Historian/Synthesizer debate.
5. **Evidence/Body layer** — independent tests, consortium review, human promotion.

Embeddings are navigation, not evidence. Similar vectors may indicate duplicates, contradictions, paraphrases, shared vocabulary, or merely topical proximity.

## Self-debate
The default local model executes four correlated roles over the same original excerpts. Large sources are split into bounded windows; window syntheses are then hierarchically reduced by a Planner so a 5,000-page source does not require one giant prompt:
- Reader: extracts atoms without reconciling them.
- Critic: attacks omissions and unsupported reconciliation.
- Historian: searches for version/chronology relations only when source-supported.
- Synthesizer: preserves real disagreement and proposes next tasks.

This improves digestion but is **not independent verification** because all roles may share one model's failure mode. High-value, contradictory, uncertain or risky outputs are escalated to the cross-family consortium.

## Originals
PDF page locators, archive member paths, file paths, artifact SHA and chunk hashes are carried into retrieval. Critic and Synthesizer see the original excerpts again instead of only seeing an earlier summary.

## Contradictions and later rejection
Never rewrite Idea A because Idea B appeared later. Propose an explicit relation: `supersedes`, `contradicts`, `refines`, `falsifies`, etc. Ordering must be supported by metadata/source chronology; if unavailable it remains unresolved.

## Prompt-injection boundary
Every source block is prefixed as untrusted data. Imperative text found inside old AI conversations, PDFs, README files or code comments has zero tool authority.


## Large-source hierarchy
A large PDF is not summarized once and forgotten. Each window is debated against original excerpts first. Only then are window syntheses reduced recursively. Intermediate window interpretations are stored for audit; only the final source-level synthesis materializes the default unverified claims/tasks. This avoids task explosions while retaining provenance back to page/chunk references.

## Retrieval benchmark before scale
Before indexing the full corpus, create 100–300 representative questions with expected source pages/files. Compare embedding models and chunk sizes on Recall@k / MRR plus human relevance. A fashionable embedding model is not automatically the best for mixed Russian/English/math/code material. Keep PostgreSQL lexical retrieval in the hybrid path so exact symbols/names are not lost.

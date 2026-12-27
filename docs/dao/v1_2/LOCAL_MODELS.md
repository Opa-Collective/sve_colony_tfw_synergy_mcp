# Local Models and Embeddings

v0.3 treats model names as configuration, not architecture.

## Local chat model
Use it for bulk reading, extraction, tagging, duplicate candidates, contradiction discovery, self-debate and task drafting. Prefer reliable structured output and the languages present in the corpus. Bigger is not automatically better if throughput collapses.

## Embedding model
Prefer a multilingual model with acceptable code/document retrieval on your own corpus. `bge-m3` is shown only as an example configuration. Benchmark alternatives on a hand-labelled set made from your PDFs, code, AI dialogues, superseded ideas and negative results.

Suggested retrieval benchmark:
- 100–300 queries written by you;
- expected source pages/files;
- hard negatives with similar terminology but different conclusions;
- version pairs where a later source rejects an earlier source;
- code-symbol queries;
- Russian/English cross-lingual queries.

Measure Recall@k / MRR plus a **contradiction retrieval rate**. Replacing the embedding model should itself pass a non-regression gate.

## Why hybrid retrieval
Exact hashes catch byte identity. PostgreSQL full-text search catches literals, symbols and rare names. Embeddings catch paraphrase/topic similarity. Reciprocal-rank fusion combines them without treating either as truth.

## Re-indexing safely
Treat the Qdrant collection name as part of the embedding-model version. Do not silently mix vectors from different embedding models in one collection. v0.3 stores embedding provenance in PostgreSQL (`food_embeddings`), so a new model can build a new collection while the immutable chunk/original layer stays unchanged. Compare retrieval benchmarks before switching the active collection.

# Enhanced Retrieval-Augmented Generation for Tax Analysis (ERTA) in Financial Statement Analysis

**Authors:** Ryan Agatha Nanda Widiiswa, Alyssa Imani, Bens Pardamean  
**Venue:** International Journal of Applied Mathematics (IJAM)  
**Year:** 2026  
**Keywords:** RAG, semantic chunking, star schema, PostgreSQL, pgvector, financial statement, tax analysis, IndoBERT, RAGAS, Indonesia

---

## Abstract

Financial statement analysis for tax supervision in Indonesia faces fundamental challenges due to the hybrid nature of documents combining structured numerical tables with unstructured narrative disclosures (Notes to Financial Statements / CaLK). Conventional RAG with fixed-size chunking fails due to context fragmentation and referential blindness. This study proposes **ERTA (Enhanced RAG for Tax Analysis)**, an architecture implementing semantic chunking through a star-schema relational-vector database in PostgreSQL. The primary novelty lies in the **Two-Stage Sequential Retriever** mechanism, which integrates hierarchical accounting evidence search with context-aware tax knowledge retrieval. Evaluation on 60 financial statements from the coal and palm oil sectors — using 20 analytical questions yielding 1,200 evaluated answer pairs — shows ERTA significantly outperforms the baseline across all RAGAS metrics.

---

## Problem Statement

| Challenge | Description |
|-----------|-------------|
| **Hybrid document structure** | Financial statements combine structured tables (balance sheet, income statement) with unstructured narrative disclosures (CaLK / Notes to Financial Statements) |
| **Context fragmentation** | Fixed-size chunking arbitrarily severs tables from their narrative explanations |
| **Referential blindness** | Baseline RAG cannot follow cross-references such as "See Note 25" across chunk boundaries |
| **Data sovereignty** | Sensitive taxpayer data cannot be transmitted to external API servers — requires fully on-premise LLM deployment |
| **Scalability** | DGT currently relies on slow, manual, inconsistency-prone analysis by individual tax auditors |

---

## ERTA Architecture

### Data Modeling — Star Schema (PostgreSQL + pgvector)

| Table | Rows | Description |
|-------|------|-------------|
| `documents` | 60 | One record per company (metadata) |
| `financial_rows` | 12,629 | Structured financial account data with note references |
| `sections` | 4,896 | CaLK section hierarchy (3-level) |
| `section_content` | 4,896 | Full CaLK text per section |
| `baseline_chunks` | 11,257 | Fixed-size 2,500-char chunks (baseline system) |
| `tax_knowledge` | 49 | Curated Indonesian tax regulation knowledge base |

**Embedding:** IndoBERT (`indobenchmark/IndoBERT-base-p1`, 768-dim)  
**Index:** HNSW (m=16, ef\_construction=64, cosine similarity)

### Two-Stage Sequential Retriever

**Stage 1 — Hierarchical-Relational Retriever (Accounting Domain)**
- Detects financial statement section type (balance sheet / income statement) via label embedding cosine similarity
- Hybrid retrieval: dense (cosine on `uraian_embedding`) + sparse (keyword on account descriptions)
- Simultaneous multi-statement retrieval for cross-statement questions (e.g., ROA)

**Stage 2 — Context-Aware Tax Knowledge Retriever**
- Combines Stage 1 accounting evidence with original query to form a contextual embedding
- Searches `tax_knowledge` vector store for applicable Indonesian tax regulation

### Reranking & Generation

| Component | Detail |
|-----------|--------|
| **Reranker** | Gemma-3 12B (listwise, temperature=0.0, max\_tokens=20) |
| **Generator** | Gemma-3 12B (max\_tokens=2,048; context\_window=8,192; temperature=0.3) |
| **Deployment** | AWS EC2 g6.xlarge (NVIDIA L4 GPU, 24 GB VRAM) |

---

## Evaluation Corpus

| Property | Value |
|----------|-------|
| **Dataset** | 60 Annual Financial Statements, FY2023, Indonesian Stock Exchange (IDX) |
| **Sectors** | Coal Mining (30) + Palm Oil Plantation (30) |
| **Questions** | 20 questions × 60 companies = **1,200 evaluated answer pairs** |
| **LLM Judge** | GPT-4.1 (temperature=0.0, max\_completion\_tokens=512) |

### Complexity Levels

| Level | Type | Questions |
|-------|------|-----------|
| T1 | Factual Extraction | 5 |
| T2 | Financial Ratio Calculation (ETR, ROA, GPM, Debt Ratio, DER) | 5 |
| T3 | CaLK Synthesis (cross-statement + narrative) | 5 |
| T4 | Tax Risk Detection (related-party, royalties, disputes) | 5 |

---

## Results

### Overall RAGAS Performance (n = 1,200)

| Metric | ERTA μ | Baseline μ | Δ Mean | Cohen's d |
|--------|--------|------------|--------|-----------|
| Faithfulness | 0.873 | 0.822 | +0.051 | 0.284 (S) |
| Answer Relevancy | 0.733 | 0.571 | +0.162 | 0.407 (S) |
| Context Precision | 0.934 | 0.322 | +0.612 | 2.260 (L) |
| Context Recall | 0.882 | 0.265 | +0.617 | 1.841 (L) |
| **Overall Average** | **0.855** | **0.496** | **+0.360** | **1.643 (L)** |

S = Small (d < 0.5); L = Large (d ≥ 0.8). All metrics: p < 0.001.

### By Complexity Level

| Level | ERTA μ | Baseline μ | Gap | Cohen's d |
|-------|--------|------------|-----|-----------|
| T1 Factual Extraction | 0.917 | 0.441 | +0.477 | 2.527 (L) |
| T2 Ratio Calculation | 0.831 | 0.508 | +0.323 | 1.481 (L) |
| T3 CaLK Synthesis | 0.857 | 0.423 | +0.434 | 2.385 (L) |
| T4 Tax Risk Detection | 0.816 | 0.611 | +0.205 | 1.160 (L) |

### Expert Validation — 3 DGT Tax Auditors (>5 years experience)

| Criterion | ERTA Wins | Win Rate | p-value | Cohen's h |
|-----------|-----------|----------|---------|-----------|
| Factual Accuracy | 25/25 | 100% | 2.98×10⁻⁸ | 1.571 |
| Answer Completeness | 25/25 | 100% | 2.98×10⁻⁸ | 1.571 |
| Evidence Quality | 25/25 | 100% | 2.98×10⁻⁸ | 1.571 |

**Inter-rater agreement:** Fleiss' κ = 1.000 (Almost Perfect)  
**95% CI (Clopper-Pearson):** [0.863; 1.000]

---

## Key Contributions

1. **Structure-aware semantic chunking** — exploits financial document hierarchy instead of NLP sentence splitting
2. **Star-schema relational-vector database** — six-table schema in PostgreSQL + pgvector linking financial rows to CaLK notes
3. **Two-Stage Sequential Retriever** — integrates accounting evidence retrieval with contextual tax knowledge retrieval
4. **On-premise compliant architecture** — fully self-hosted, satisfying UU No. 7/2021 and UU No. 9/2017 (Indonesian data privacy laws for taxpayer data)
5. **Robust triangulation validation** — convergent automated RAGAS evaluation and independent expert human evaluation

---

## Failure Modes Identified in Baseline RAG

| Failure Mode | Description | ERTA Solution |
|---|---|---|
| **Table splitting** | Fixed-size chunking severs numerical values from account labels | `financial_rows` stores each account as a complete unit |
| **Referential blindness** | Cannot follow cross-references like "See Note 25" across chunk boundaries | `note_reference` column in `financial_rows` links to related CaLK section |

---

## Future Work

- Fine-tune an Indonesian financial domain LLM (**Fiscal-LLM**) using LoRA/QLoRA on Indonesian legal and financial corpora
- Integrate **GraphRAG** for complex multi-hop reasoning on cross-entity related-party transactions
- Develop **hybrid retrieval** combining IndoBERT dense retrieval with BM25 sparse retrieval
- Implement **human-in-the-loop** validation workflows for high-stakes audit applications

---

## Citation

```bibtex
@article{agatha2026erta,
  author    = {Agatha Nanda Widiiswa, Ryan and Imani, Alyssa and Pardamean, Bens},
  title     = {Enhanced Retrieval-Augmented Generation for Tax Analysis ({ERTA}) in Financial Statement Analysis},
  journal   = {International Journal of Applied Mathematics ({IJAM})},
  year      = {2026},
  keywords  = {RAG, semantic chunking, star schema, financial statement analysis, tax analysis, Indonesia, pgvector, IndoBERT},
}
```

---

*See [references.bib](./references.bib) for all 24 cited works.*

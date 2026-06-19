# SLR — Enhanced RAG for Tax Analysis (ERTA)

A curated collection of reference materials supporting the Systematic Literature Review (SLR) for research on **Enhanced Retrieval-Augmented Generation (RAG) applied to financial statement analysis in Indonesian tax supervision**.

---

## About This Repository

This repository organises the academic references, paper summaries, and BibTeX citations used in the development and validation of **ERTA (Enhanced RAG for Tax Analysis)** — a novel RAG architecture that implements semantic chunking through a star-schema relational-vector database in PostgreSQL.

Each folder corresponds to a specific published study included in the SLR. Every folder contains:
- `README.md` — paper summary, key contributions, and relevance to ERTA
- `references.bib` — BibTeX-formatted citations for all sources cited in that paper

---

## Dataset

Structured data extracted from 60 annual financial statements (FY2023) from the Indonesia Stock Exchange (IDX):

| File | Rows | Description |
|------|------|-------------|
| [`dataset/documents.csv`](./dataset/documents.csv) | 60 | Company metadata (ticker, sector) |
| [`dataset/financial_rows.csv`](./dataset/financial_rows.csv) | 8,752 | Balance Sheet & Income Statement line items |
| [`dataset/sections.csv`](./dataset/sections.csv) | 4,896 | CaLK (Notes to Financial Statements) section index |
| [`dataset/section_content.csv`](./dataset/section_content.csv) | 4,896 | Full text content per CaLK section |
| [`dataset/knowledge_base_pajak_sawit_batubara.xlsx`](./dataset/knowledge_base_pajak_sawit_batubara.xlsx) | 49 | Indonesian tax regulation knowledge base |

**Sectors:** 30 Coal Mining + 30 Palm Oil — see [`dataset/README.md`](./dataset/README.md) for full schema and company list.

---

## Paper Index

| Folder | Title | Venue | Year |
|--------|-------|-------|------|
| [2026_ERTA_Tax_Analysis_Indonesia](./2026_ERTA_Tax_Analysis_Indonesia/) | Enhanced Retrieval-Augmented Generation for Tax Analysis (ERTA) in Financial Statement Analysis | IJAM | 2026 |

---

## Research Focus

| Theme | Description |
|-------|-------------|
| **Domain** | Financial statement analysis for Indonesian tax supervision (DGT) |
| **Architecture** | Retrieval-Augmented Generation (RAG) with semantic chunking |
| **Database** | Star schema PostgreSQL + pgvector |
| **Evaluation** | RAGAS framework (Faithfulness, Answer Relevancy, Context Precision, Context Recall) |
| **Corpus** | 60 annual financial statements — Coal Mining & Palm Oil sectors (IDX, FY2023) |
| **LLM** | Gemma-3 12B (self-hosted, NVIDIA L4 GPU) |
| **Embedding** | IndoBERT (indobenchmark/IndoBERT-base-p1, 768-dim) |

---

## Key Findings

- ERTA significantly outperforms fixed-size chunking baseline across all RAGAS metrics (p < 0.001, n = 1,200 answer pairs)
- Largest gains in **Context Precision** (+0.612; Cohen's d = 2.260) and **Context Recall** (+0.617; d = 1.841)
- Expert validation by 3 DGT Tax Auditors: **100% ERTA superiority** across 75 evaluations (Fleiss' κ = 1.000)
- Fully on-premise design complies with Indonesian data privacy law (UU No. 7/2021 & UU No. 9/2017)

---

## Author

**Ryan Agatha Nanda Widiiswa**  
Master's Student — BINUS Graduate Program  

Co-authors: Alyssa Imani, Bens Pardamean

---

## Disclaimer

All materials are shared for academic and research purposes only. Full copyright of each cited paper remains with its respective authors and publishers.

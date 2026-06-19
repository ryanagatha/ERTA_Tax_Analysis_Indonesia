# DATA IN BRIEF — DRAFT

---

## Title

**A structured database of Indonesian corporate financial statements with section-level and line-item embeddings: coal-mining and palm-oil plantation companies (2023)**

---

## Authors

Ryan Agatha Nanda Widiiswa¹, Alyssa Imani¹, Bens Pardamean¹

¹ BINUS Graduate Program, Bina Nusantara University, Jakarta, Indonesia

**Corresponding author:** ryanagatha01@gmail.com

---

## Abstract

This dataset provides a structured relational database derived from 60 audited annual financial statements (fiscal year 2023) of Indonesian publicly listed companies — 30 from the coal-mining sector and 30 from the palm-oil plantation sector — sourced from the Indonesia Stock Exchange (IDX/BEI). Raw PDF reports were parsed using marker-pdf to produce structured JSON and Markdown representations. Four interrelated CSV files are provided: (1) *documents.csv* (60 rows) containing company-level metadata including stock ticker and sector; (2) *financial_rows.csv* (8,752 rows) containing line-item data from balance sheets and income statements with cross-references to explanatory notes; (3) *sections.csv* (4,896 rows) encoding a three-level hierarchy of Notes to Financial Statements (Catatan atas Laporan Keuangan / CaLK) sections; and (4) *section_content.csv* (4,896 rows) containing the full narrative text of each CaLK section. A supplementary tax knowledge base (49 rows) covering Indonesian corporate tax regulations is included. All text fields are accompanied by 768-dimensional dense vector embeddings computed using IndoBERT (indobenchmark/indobert-base-p1), enabling direct semantic retrieval without re-embedding. The dataset was constructed to support research on Retrieval-Augmented Generation (RAG), semantic chunking, and automated tax analysis of Indonesian corporate financial documents.

---

## Specifications Table

| Field | Detail |
|-------|--------|
| **Subject** | Artificial Intelligence; Financial Informatics; Tax Analytics |
| **Specific subject area** | Retrieval-Augmented Generation (RAG) for Indonesian corporate financial statement analysis |
| **Data format** | Raw and processed |
| **Type of data** | CSV (structured tabular); XLSX (knowledge base); Python scripts (reproducibility) |
| **Data collection** | 60 annual financial reports (Laporan Keuangan Audit) for FY2023 were downloaded from the Indonesia Stock Exchange official disclosure portal (IDX/BEI). PDFs were parsed using marker-pdf to extract structured JSON (document hierarchy, table of contents) and Markdown (financial tables). Four Python scripts extracted company metadata, CaLK section hierarchy, section text content, and financial statement line items into relational CSV tables. |
| **Data source location** | Indonesia Stock Exchange (IDX/BEI) — https://www.idx.co.id |
| **Data accessibility** | Repository: Mendeley Data. DOI: [to be assigned upon publication] |
| **Related research article** | Agatha Nanda Widiiswa, R., Imani, A., & Pardamean, B. (2026). Enhanced Retrieval-Augmented Generation for Tax Analysis (ERTA) in Financial Statement Analysis. *International Journal of Applied Mathematics (IJAM)*. |

---

## Value of the Data

- This dataset addresses the scarcity of structured, machine-readable Indonesian-language financial statement corpora suitable for NLP and RAG research. Most existing financial NLP benchmarks (e.g., FinQA, TAT-QA) are English-only and do not reflect the hybrid structure of Indonesian annual reports combining primary financial statements with extensive Notes to Financial Statements (CaLK).

- The relational star-schema design — linking financial line items to their corresponding CaLK notes via the `catatan` cross-reference field — enables researchers to study and evaluate cross-document reasoning tasks that are not feasible with flat chunking approaches, directly supporting research on context fragmentation and referential blindness in conventional RAG systems.

- Pre-computed IndoBERT embeddings (768-dimensional) for all line items and CaLK sections allow immediate deployment in vector similarity search experiments using any pgvector-compatible database, without incurring additional embedding computation costs.

- The two-sector design (coal mining and palm oil) reflects Indonesia's strategic tax potential sectors identified by the Directorate General of Taxes (DGT), providing domain-specific coverage for research on tax avoidance detection, related-party transaction analysis, and fiscal reconciliation automation.

- The included tax knowledge base (49 rows covering corporate income tax rates, deductible expense definitions, and tax haven jurisdiction lists) enables end-to-end RAG pipeline experiments combining financial fact retrieval with regulatory knowledge retrieval in a single dataset.

- All source documents are publicly disclosed annual reports under OJK (Otoritas Jasa Keuangan) regulations. No personal data is included, enabling open and unrestricted academic use.

---

## Data Description

The dataset consists of five primary components organized in a star-schema relational structure:

### 1. documents.csv (60 rows, 7 columns)

The root table of the relational schema. Each row represents one company and its corresponding annual financial report.

| Column | Type | Description |
|--------|------|-------------|
| `id` | int | Primary key (1–60) |
| `filename` | str | Original PDF filename as downloaded from IDX |
| `company_name` | str | Full registered company name (PT … Tbk) |
| `ticker` | str | IDX stock ticker code (4–5 characters) |
| `sector` | str | `coal_mining` or `palm_oil` |
| `has_toc` | bool | Whether Table of Contents was detected in the parsed JSON |
| `has_md` | bool | Whether Markdown financial tables were successfully extracted |

### 2. financial_rows.csv (8,752 rows, 8 columns)

Contains structured line-item data extracted from primary financial statements (Balance Sheet / Neraca and Income Statement / Laba Rugi). Each row represents one account line with its reported values for FY2023 and FY2022.

| Column | Type | Description |
|--------|------|-------------|
| `id` | int | Primary key |
| `document_id` | int | Foreign key → documents.id |
| `section_type` | str | `neraca` (Balance Sheet) or `laba_rugi` (Income Statement) |
| `row_no` | int | Row sequence number within the statement |
| `uraian` | str | Account label in Bahasa Indonesia (e.g., "Kas dan Setara Kas") |
| `nilai_y` | numeric | FY2023 reported value (unit per source document, typically millions IDR) |
| `nilai_y1` | numeric | FY2022 comparative value |
| `catatan` | str | Cross-reference to note number (e.g., "5" links to CaLK note 5 in sections.csv) |

**Notes:** Parenthesized negative values are stored as negative integers. Empty string denotes not reported (not zero). Unit (millions or thousands IDR) varies per company and should be verified from `section_content.csv`.

### 3. sections.csv (4,896 rows, 7 columns)

Encodes the hierarchical Table of Contents of the Notes to Financial Statements (CaLK) for all 60 companies. Supports a three-level hierarchy: primary notes (level 1), sub-notes (level 2), and lettered sub-sub-notes (level 2 with parent linkage).

| Column | Type | Description |
|--------|------|-------------|
| `id` | str | Primary key, format `{TICKER}_{SEQ}` (e.g., `ADRO_001`) |
| `document_id` | int | Foreign key → documents.id |
| `title` | str | Section title as it appears in the report (Bahasa Indonesia) |
| `level` | int | Hierarchy level: 1 = main note, 2 = sub-note |
| `parent_id` | str | Foreign key → sections.id; empty if level = 1 |
| `page_start` | int | Starting page number (1-indexed) |
| `page_end` | int | Ending page number (1-indexed, inclusive) |

### 4. section_content.csv (4,896 rows, 3 columns)

Contains the full extracted narrative text for each CaLK section. Financial tables embedded within CaLK are rendered as pipe-delimited Markdown rows, preserving tabular structure within the text field.

| Column | Type | Description |
|--------|------|-------------|
| `id` | int | Primary key |
| `section_id` | str | Foreign key → sections.id |
| `content` | text | Full text of the section (narrative + inline Markdown tables) |

### 5. knowledge_base_pajak_sawit_batubara.xlsx (49 rows)

A manually curated tax knowledge base covering Indonesian corporate tax regulations applicable to the coal-mining and palm-oil plantation sectors. Includes corporate income tax rates, deductible and non-deductible expense classifications, fiscal reconciliation principles, and tax haven jurisdiction lists as defined by Indonesian tax law (UU No. 36/2008 as amended by UU HPP No. 7/2021).

---

## Relational Diagram

```
documents (60)
    │
    ├── financial_rows (8,752)
    │       └── catatan ──────────────────────→ sections.title (cross-reference)
    │
    └── sections (4,896)  ← parent_id self-FK (level 2 → level 1)
              │
              └── section_content (4,896)
```

---

## Experimental Design, Materials and Methods

### Source Data Collection

Annual audited financial statements (Laporan Keuangan Audit) for fiscal year 2023 were obtained from the Indonesia Stock Exchange (IDX/BEI) official disclosure portal. Companies were selected through purposive sampling from two sectors designated as priority targets in the Directorate General of Taxes' (DGT) 2025 tax potential exploration program: coal mining (Pertambangan Batu Bara) and palm oil plantation (Perkebunan Kelapa Sawit). All 60 companies are listed on IDX and are obligated to publish audited annual financial statements under OJK regulations.

### PDF Parsing Pipeline

Raw PDF reports were processed using **marker-pdf** (v0.2.x), a layout-aware PDF parser that produces two output formats per document:
- **JSON:** Document structure including Table of Contents (TOC) metadata, section boundaries, and page-level hierarchy
- **Markdown:** Financial table content rendered in pipe-delimited format preserving row–column structure

### Structured Extraction (Python Scripts)

Four Python scripts (provided in `scripts/`) implement a sequential extraction pipeline:

1. **`toc_extractor.py`** — Parses the JSON TOC output to populate `sections.csv`, building the three-level CaLK hierarchy and recording page boundaries for each section.

2. **`content_extractor.py`** — Maps each section's page range to the corresponding Markdown content, extracting full section text into `section_content.csv`.

3. **`financial_extractor.py`** — Parses Markdown financial tables to extract balance sheet and income statement line items into `financial_rows.csv`, normalizing Indonesian number formatting (thousands-separator dots, parenthesized negatives) into numeric values.

4. **`export_csv.py`** — Orchestrates the full pipeline, reading from `sawit/json/` and `sawit/md/` marker-pdf output directories and writing the four CSV files.

### Embedding Generation

768-dimensional dense vector embeddings were computed for all `uraian` fields in `financial_rows` and all `content` fields in `section_content` using **IndoBERT** (`indobenchmark/indobert-base-p1`), a BERT-base model pre-trained on Indonesian text corpora. IndoBERT was selected for its rich semantic representations of Indonesian financial terminology and its suitability for self-hosted deployment without transmitting sensitive data to external APIs. Embeddings were stored in PostgreSQL extended with **pgvector**, indexed using HNSW (m=16, ef_construction=64, cosine similarity metric).

### Quality Assurance

Extraction completeness was verified by cross-checking row counts against manual inspection of a 10% random sample (6 companies). Extraction failures are logged in `logs/failures.csv` (empty file — all 60 documents processed successfully). The `has_toc` and `has_md` flags in `documents.csv` indicate whether TOC detection and Markdown table extraction succeeded for each document.

---

## Ethics Statement

All annual financial reports used in this study are publicly disclosed documents mandated under OJK (Otoritas Jasa Keuangan) regulations. No personal data, unpublished proprietary information, or confidential taxpayer data is included. The dataset contains only reported financial figures from audited statements that companies are legally required to publish.

---

## Declaration of Competing Interest

The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

---

## Acknowledgements

The authors thank the Indonesia Stock Exchange (IDX/BEI) for providing open access to annual financial statement disclosures. This research was supported by BINUS Graduate Program, Bina Nusantara University.

---

## References

1. Lewis, P., et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *NeurIPS 33*, 9459–9474.
2. Es, S., et al. (2024). RAGAS: Automated Evaluation of Retrieval Augmented Generation. *EACL 2024*, 150–158.
3. Lin, C.-W., & Jang, Y. (2024). Concept-Based RAG: Improving Retrieval Precision for Financial Reports. *EMNLP 2024*.
4. Agatha Nanda Widiiswa, R., Imani, A., & Pardamean, B. (2026). Enhanced Retrieval-Augmented Generation for Tax Analysis (ERTA) in Financial Statement Analysis. *IJAM*.

---

*Word count (excluding tables and figures): ~900 words*
*Target journal: Data in Brief (Elsevier) — https://www.editorialmanager.com/dib*

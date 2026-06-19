# A structured database of Indonesian corporate financial statements with section-level and line-item embeddings: coal-mining and palm-oil plantation companies (2023)

## Overview

This dataset contains structured tabular data extracted from 60 annual financial reports (FY2023)
of Indonesian publicly-listed companies — 30 coal mining and 30 palm oil companies listed on the
Indonesia Stock Exchange (IDX/BEI). All reports are in PDF format (Bahasa Indonesia / bilingual).

The dataset was created to support research on Retrieval-Augmented Generation (RAG) and semantic
retrieval for Indonesian corporate tax compliance analysis.

---

## Files

| File | Rows | Description |
|---|---|---|
| `documents.csv` | 60 | One row per company/PDF |
| `sections.csv` | 4,896 | Table of contents entries (Notes to Financial Statements) |
| `section_content.csv` | 4,896 | Full text content per section |
| `financial_rows.csv` | 8,752 | Line-item rows from Balance Sheet and Income Statement |
| `logs/failures.csv` | — | Documents with extraction issues (empty = all succeeded) |
| `scripts/` | — | Reproducibility scripts (Python) |

---

## Table Schemas

### documents.csv

| Column | Type | Description |
|---|---|---|
| id | int | Primary key (1–60) |
| filename | str | Original PDF filename |
| company_name | str | Company name (PT … Tbk) |
| ticker | str | IDX stock code (4–5 characters) |
| sector | str | `coal_mining` or `palm_oil` |
| has_toc | bool | Whether Table of Contents was detected in the JSON |
| has_md | bool | Whether Markdown tables were successfully extracted |

### sections.csv

| Column | Type | Description |
|---|---|---|
| id | str | Primary key, format `{TICKER}_{SEQ}` (e.g. `ADRO_001`) |
| document_id | int | Foreign key → documents.id |
| title | str | Section title from Notes to Financial Statements (CaLK) |
| level | int | `1` = main note (e.g. "1. Umum"), `2` = sub-note (e.g. "a. Dasar penyusunan") |
| parent_id | str | FK → sections.id; empty if level = 1 |
| page_start | int | Starting page (1-indexed) |
| page_end | int | Ending page (1-indexed, inclusive) |

### section_content.csv

| Column | Type | Description |
|---|---|---|
| id | int | Primary key |
| section_id | str | Foreign key → sections.id |
| content | text | Full text of the section (narrative + inline numbers); tables rendered as pipe-delimited rows |

### financial_rows.csv

| Column | Type | Description |
|---|---|---|
| id | int | Primary key |
| document_id | int | Foreign key → documents.id |
| section_type | str | `neraca` (Balance Sheet) or `laba_rugi` (Income Statement) |
| row_no | int | Row sequence within the statement |
| uraian | str | Account label (e.g. "Kas dan Setara Kas") |
| nilai_y | numeric | Current year value (FY2023); empty if not reported |
| nilai_y1 | numeric | Prior year value (FY2022); empty if not reported |
| catatan | str | Cross-reference to note number (e.g. "5" → see sections where title starts "5.") |

**Notes on `nilai_y` / `nilai_y1`:**
- Unit follows the source document (typically millions IDR, some in thousands IDR — verify per company).
- Parenthesized values `(1.234)` are stored as negative integers: `-1234`.
- Separator dots (Indonesian thousands) and commas (decimals) are removed.
- Empty string = not reported / not applicable (not zero).

---

## Relational Diagram

```
documents (60)
  │
  ├─── sections (4,896)          ── parent_id self-FK (level 2 → level 1)
  │         │
  │         └─── section_content (4,896)
  │
  └─── financial_rows (8,752)
```

---

## Source Data

- **PDF source:** Annual reports (Laporan Tahunan / Laporan Keuangan Audit) FY2023
- **Parser:** [marker-pdf](https://github.com/VikParuchuri/marker) — PDF → JSON + Markdown
- **Sectors:** 30 coal mining + 30 palm oil companies listed on IDX

### Coal Mining Companies (30)

| Ticker | Company |
|---|---|
| ABMM | PT ABM Investama Tbk |
| ADRO | PT Adaro Energy Indonesia Tbk |
| ARII | PT Atlas Resources Tbk |
| BSSR | PT Baramulti Suksessarana Tbk |
| BUMI | PT Bumi Resources Tbk |
| BYAN | PT Bayan Resources Tbk |
| CNKO | PT Exploitasi Energi Indonesia Tbk |
| COAL | PT Black Diamond Resources Tbk |
| CUAN | PT Petrindo Jaya Kreasi Tbk |
| DEWA | PT Darma Henwa Tbk |
| DOID | PT Delta Dunia Makmur Tbk |
| DSSA | PT Dian Swastatika Sentosa Tbk |
| GEMS | PT Golden Energy Mines Tbk |
| GTBO | PT Garda Tujuh Buana Tbk |
| HRUM | PT Harum Energy Tbk |
| IATA | PT MNC Energy Investments Tbk |
| INDY | PT Indika Energy Tbk |
| ITMG | PT Indo Tambangraya Megah Tbk |
| ITMA | PT Sumber Energi Andalan Tbk |
| KKGI | PT Resource Alam Indonesia Tbk |
| MBAP | PT Mitrabara Adiperdana Tbk |
| MYOH | PT Samindo Resources Tbk |
| PKPK | PT Perdana Karya Perkasa Tbk |
| PTBA | PT Bukit Asam Tbk |
| PTIS | PT Indo Straits Tbk |
| RMKE | PT RMK Energy Tbk |
| SGER | PT Sumber Global Energy Tbk |
| SMMT | PT Golden Eagle Energy Tbk |
| TOBA | PT TBS Energi Utama Tbk |
| UNTR | PT United Tractors Tbk |

### Palm Oil Companies (30)

| Ticker | Company |
|---|---|
| AALI | PT Astra Agro Lestari Tbk |
| ANDI | PT Andira Agro Tbk |
| ANJT | PT Austindo Nusantara Jaya Tbk |
| BWPT | PT Eagle High Plantations Tbk |
| CBUT | PT Citra Borneo Utama Tbk |
| CEKA | PT Wilmar Cahaya Indonesia Tbk |
| CSRA | PT Cisadane Sawit Raya Tbk |
| DPNS | PT Duta Pertiwi Nusantara Tbk |
| DSNG | PT Dharma Satya Nusantara Tbk |
| FAPA | PT FAP Agri Tbk |
| GZCO | PT Gozco Plantations Tbk |
| JARR | PT Jhonlin Agro Raya Tbk |
| JAWA | PT Jaya Agra Wattie Tbk |
| LSIP | PT PP London Sumatra Indonesia Tbk |
| MGRO | PT Mahkota Group Tbk |
| MKTR | PT Methobi Karyatama Raya Tbk |
| NSSS | PT Nusantara Sawit Sejahtera Tbk |
| PALM | PT Provident Investasi Bersama Tbk |
| PGUN | PT Pradiksi Gunatama Tbk |
| PNGO | PT Pinago Utama Tbk |
| PSGO | PT Palma Serasih Tbk |
| PTPS | PT Pulau Subur Tbk |
| SGRO | PT Sampoerna Agro Tbk |
| SIMP | PT Salim Ivomas Pratama Tbk |
| SSMS | PT Sawit Sumbermas Sarana Tbk |
| STAA | PT Sumber Tani Agung Resources Tbk |
| TAPG | PT Triputra Agro Persada Tbk |
| TBLA | PT Tunas Baru Lampung Tbk |
| TLDN | PT Teladan Prima Agro Tbk |
| UNSP | PT Bakrie Sumatera Plantations Tbk |

---

## Reproducibility

Requirements: Python ≥ 3.10, `marker-pdf`, `pandas`, `tqdm`

```bash
# 1. Parse PDFs (if starting from raw PDFs)
#    marker <pdf_dir> --output_dir interim/ --output_format json
#    (already done — interim JSON/MD files are the input to step 2)

# 2. Export CSVs from parsed data
cd <project_root>
python scripts/export_csv.py
```

The script reads from `sawit/json/` and `sawit/md/` (marker-pdf output) and writes
the 4 CSV files to `output/`. No internet connection or external API is required.

---

## Legal & Privacy

Annual reports are publicly disclosed documents per OJK (Otoritas Jasa Keuangan) regulations.
No personal data is included. Tax figures are reported values from audited financial statements.

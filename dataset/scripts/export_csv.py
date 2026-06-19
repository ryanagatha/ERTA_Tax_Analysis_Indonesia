"""
export_csv.py
=============
Ekspor 4 CSV relasional (documents, sections, section_content, financial_rows)
dari dataset project ERTA yang sudah ada.

Menggunakan ulang extractor yang sudah ada di pdf-viewer/backend/:
  - toc_extractor.build_toc()
  - content_extractor.get_page_range_content()
  - financial_extractor.get_financial_rows() + get_financial_rows_from_json()

TIDAK membuat embedding, TIDAK menyentuh PostgreSQL.

Run:
    cd /Users/macbook/Documents/apps_tesis
    python export_csv.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

# ── Patch sys.path agar bisa import extractor yang ada ──────────────────────
BACKEND = Path(__file__).parent / "pdf-viewer" / "backend"
sys.path.insert(0, str(BACKEND))

from toc_extractor import build_toc                                      # noqa: E402
from content_extractor import get_page_range_content                     # noqa: E402
from financial_extractor import (                                         # noqa: E402
    get_financial_rows,
    get_financial_rows_from_json,
    md_path_from_pdf_name,
    json_path_from_pdf_name,
)

# ── Paths ────────────────────────────────────────────────────────────────────
ROOT     = Path(__file__).parent
PDF_DIR  = ROOT / "sawit" / "pdf"
JSON_DIR = ROOT / "sawit" / "json"
MD_DIR   = ROOT / "sawit" / "md"
OUT_DIR  = ROOT / "output"
LOG_DIR  = ROOT / "logs"

OUT_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

# ── Ticker & sector metadata ─────────────────────────────────────────────────

# Ticker manual untuk file tanpa pola "(TICK)" dalam nama
TICKER_OVERRIDE: dict[str, str] = {
    "LK Audit PT Andira Agro Tbk 2023": "ANDI",
}

SECTOR_MAP: dict[str, str] = {
    # ── Palm oil (30) ────────────────────────────────────────────────────────
    "AALI": "palm_oil",  # Astra Agro Lestari
    "ANDI": "palm_oil",  # Andira Agro
    "ANJT": "palm_oil",  # Austindo Nusantara Jaya
    "BWPT": "palm_oil",  # Eagle High Plantations
    "CBUT": "palm_oil",  # Citra Borneo Utama
    "CEKA": "palm_oil",  # Wilmar Cahaya Indonesia
    "CSRA": "palm_oil",  # Cisadane Sawit Raya
    "DPNS": "palm_oil",  # Duta Pertiwi Nusantara
    "DSNG": "palm_oil",  # Dharma Satya Nusantara
    "FAPA": "palm_oil",  # FAP Agri
    "GZCO": "palm_oil",  # Gozco Plantations
    "JARR": "palm_oil",  # Jhonlin Agro Raya
    "JAWA": "palm_oil",  # Jaya Agra Wattie
    "LSIP": "palm_oil",  # PP London Sumatra
    "MGRO": "palm_oil",  # Mahkota Group
    "MKTR": "palm_oil",  # Methobi Karyatama Raya
    "NSSS": "palm_oil",  # Nusantara Sawit Sejahtera
    "PALM": "palm_oil",  # Provident Investasi Bersama
    "PGUN": "palm_oil",  # Pradiksi Gunatama
    "PNGO": "palm_oil",  # Pinago Utama
    "PSGO": "palm_oil",  # Palma Serasih
    "PTPS": "palm_oil",  # Pulau Subur
    "SGRO": "palm_oil",  # Sampoerna Agro
    "SIMP": "palm_oil",  # Salim Ivomas Pratama
    "SSMS": "palm_oil",  # Sawit Sumbermas Sarana
    "STAA": "palm_oil",  # Sumber Tani Agung Resources
    "TAPG": "palm_oil",  # Triputra Agro Persada
    "TBLA": "palm_oil",  # Tunas Baru Lampung
    "TLDN": "palm_oil",  # Teladan Prima Agro
    "UNSP": "palm_oil",  # Bakrie Sumatera Plantations
    # ── Coal mining (30) ────────────────────────────────────────────────────
    "ABMM": "coal_mining",  # ABM Investama
    "ADRO": "coal_mining",  # Adaro Energy Indonesia
    "ARII": "coal_mining",  # Atlas Resources
    "BSSR": "coal_mining",  # Baramulti Suksessarana
    "BUMI": "coal_mining",  # Bumi Resources
    "BYAN": "coal_mining",  # Bayan Resources
    "CNKO": "coal_mining",  # Exploitasi Energi Indonesia
    "COAL": "coal_mining",  # Black Diamond Resources
    "CUAN": "coal_mining",  # Petrindo Jaya Kreasi
    "DEWA": "coal_mining",  # Darma Henwa
    "DOID": "coal_mining",  # Delta Dunia Makmur
    "DSSA": "coal_mining",  # Dian Swastatika Sentosa
    "GEMS": "coal_mining",  # Golden Energy Mines
    "GTBO": "coal_mining",  # Garda Tujuh Buana
    "HRUM": "coal_mining",  # Harum Energy
    "IATA": "coal_mining",  # MNC Energy Investments
    "INDY": "coal_mining",  # Indika Energy
    "ITMG": "coal_mining",  # Indo Tambangraya Megah
    "ITMA": "coal_mining",  # Sumber Energi Andalan
    "KKGI": "coal_mining",  # Resource Alam Indonesia
    "MBAP": "coal_mining",  # Mitrabara Adiperdana
    "MYOH": "coal_mining",  # Samindo Resources
    "PKPK": "coal_mining",  # Perdana Karya Perkasa
    "PTBA": "coal_mining",  # Bukit Asam
    "PTIS": "coal_mining",  # Indo Straits
    "RMKE": "coal_mining",  # RMK Energy
    "SGER": "coal_mining",  # Sumber Global Energy
    "SMMT": "coal_mining",  # Golden Eagle Energy
    "TOBA": "coal_mining",  # TBS Energi Utama
    "UNTR": "coal_mining",  # United Tractors
}

# Sections yang masuk financial_rows (sesuai spesifikasi Mendeley)
FINANCIAL_SECTIONS = ["neraca", "laba_rugi"]

# L0 financial headers yang di-exclude dari sections (sama dgn ingest.py)
L0_EXCLUDE_KEYWORDS = [
    "posisi keuangan", "neraca", "laba rugi", "laba/rugi",
    "arus kas", "perubahan ekuitas", "perubahan modal",
    "auditor", "surat pernyataan", "direksi",
    "statement of financial", "income statement",
    "cash flow", "changes in equity",
]


# ── Helpers ──────────────────────────────────────────────────────────────────

def extract_ticker(stem: str) -> str:
    if stem in TICKER_OVERRIDE:
        return TICKER_OVERRIDE[stem]
    m = re.search(r"\(([A-Z]{2,6})\)", stem)
    return m.group(1) if m else ""


def extract_company_name(stem: str) -> str:
    name = re.sub(r'\s*\([A-Z]{2,6}\)\s*$', '', stem).strip()
    name = re.sub(r'^LK Audit\s+', '', name).strip()
    name = re.sub(r'\s+\d{4}$', '', name).strip()
    return name


def get_json_path(pdf_filename: str) -> Path | None:
    p = JSON_DIR / (pdf_filename + ".json")
    return p if p.exists() else None


def get_total_pages(json_path: Path) -> int:
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    return len([c for c in data.get("children", []) if c.get("block_type") == "Page"])


def compute_page_ends(entries: list[dict], total_pages: int) -> list[dict]:
    enriched = []
    for i, entry in enumerate(entries):
        page_end = total_pages
        for j in range(i + 1, len(entries)):
            if entries[j]["level"] <= entry["level"]:
                page_end = entries[j]["page"] - 1
                break
        enriched.append({**entry, "page_end": max(entry["page"], page_end)})
    return enriched


def is_l0_excluded(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in L0_EXCLUDE_KEYWORDS)


def _has_complete_neraca(rows: list[dict]) -> bool:
    for r in rows:
        u = r.get("uraian", "").lower()
        if ("total" in u or "jumlah" in u) and ("aset" in u or "liabilitas" in u):
            return True
    return False


def _has_complete_laba_rugi(rows: list[dict]) -> bool:
    for r in rows:
        u = r.get("uraian", "").lower()
        if "penjualan" in u or "pendapatan" in u or "revenue" in u:
            return True
    return False


# ── Tahap 2: documents.csv ───────────────────────────────────────────────────

def build_documents() -> tuple[list[dict], dict[str, int]]:
    pdf_files = sorted(PDF_DIR.glob("*.pdf"), key=lambda f: f.name)
    rows = []
    failures = []

    for i, f in enumerate(pdf_files, start=1):
        ticker = extract_ticker(f.stem)
        sector = SECTOR_MAP.get(ticker, "")
        if not sector:
            failures.append({"filename": f.name, "issue": f"ticker '{ticker}' tidak ada di SECTOR_MAP"})

        json_path = JSON_DIR / (f.name + ".json")
        md_path   = MD_DIR / (f.stem + ".md")

        rows.append({
            "id":           i,
            "filename":     f.name,
            "company_name": extract_company_name(f.stem),
            "ticker":       ticker,
            "sector":       sector,
            "has_toc":      json_path.exists(),
            "has_md":       md_path.exists(),
        })

    doc_id_map = {r["filename"]: r["id"] for r in rows}
    return rows, doc_id_map, failures


# ── Tahap 3: sections.csv ────────────────────────────────────────────────────

def build_sections(doc_rows: list[dict]) -> tuple[list[dict], list[dict]]:
    all_sections = []
    failures = []

    for doc in doc_rows:
        json_path = get_json_path(doc["filename"])
        if not json_path:
            failures.append({"filename": doc["filename"], "issue": "JSON tidak ditemukan — TOC skip"})
            continue

        try:
            total_pages = get_total_pages(json_path)
            toc = build_toc(json_path)
        except Exception as e:
            failures.append({"filename": doc["filename"], "issue": f"build_toc error: {e}"})
            continue

        ticker = doc["ticker"] or re.sub(r'[^A-Z]', '', doc["company_name"].upper())[:4]
        filtered = [e for e in toc if e["level"] in (1, 2) and not is_l0_excluded(e["title"])]
        enriched = compute_page_ends(filtered, total_pages)

        current_l1_id = None
        for seq, entry in enumerate(enriched, start=1):
            sid       = f"{ticker}_{seq:03d}"
            parent_id = current_l1_id if entry["level"] == 2 else ""
            all_sections.append({
                "id":          sid,
                "document_id": doc["id"],
                "title":       entry["title"],
                "level":       entry["level"],
                "parent_id":   parent_id,
                "page_start":  entry["page"],
                "page_end":    entry["page_end"],
            })
            if entry["level"] == 1:
                current_l1_id = sid

        if not enriched:
            failures.append({"filename": doc["filename"], "issue": "TOC kosong setelah filter L1/L2"})

    return all_sections, failures


# ── Tahap 4: section_content.csv ─────────────────────────────────────────────

def build_section_content(sec_rows: list[dict], doc_by_id: dict[int, dict]) -> tuple[list[dict], list[dict]]:
    all_content = []
    failures = []
    cid = 0

    for sec in sec_rows:
        doc       = doc_by_id[sec["document_id"]]
        json_path = get_json_path(doc["filename"])
        if not json_path:
            continue

        try:
            text = get_page_range_content(json_path, sec["page_start"], sec["page_end"])
        except Exception as e:
            failures.append({
                "section_id": sec["id"],
                "filename":   doc["filename"],
                "issue":      f"content extract error: {e}",
            })
            text = ""

        cid += 1
        all_content.append({
            "id":         cid,
            "section_id": sec["id"],
            "content":    text.strip(),
        })

        if not text.strip() and sec["level"] == 1:
            failures.append({
                "section_id": sec["id"],
                "filename":   doc["filename"],
                "issue":      f"content kosong untuk section level-1 '{sec['title']}'",
            })

    return all_content, failures


# ── Tahap 5: financial_rows.csv ──────────────────────────────────────────────

def build_financial_rows(doc_rows: list[dict]) -> tuple[list[dict], list[dict]]:
    all_rows = []
    failures = []
    fid = 0

    for doc in doc_rows:
        md_path   = md_path_from_pdf_name(doc["filename"])
        json_path = json_path_from_pdf_name(doc["filename"])

        for section_type in FINANCIAL_SECTIONS:
            rows = get_financial_rows(md_path, section_type) if md_path.exists() else []

            # Fallback ke JSON bila neraca/laba_rugi tidak lengkap
            needs_fallback = not rows
            if not needs_fallback and section_type == "neraca":
                needs_fallback = not _has_complete_neraca(rows)
            if not needs_fallback and section_type == "laba_rugi":
                needs_fallback = not _has_complete_laba_rugi(rows)

            if needs_fallback and json_path.exists():
                json_rows = get_financial_rows_from_json(json_path, section_type)
                if json_rows:
                    rows = json_rows
                    print(f"    [{doc['ticker']:<6}] {section_type}: fallback ke JSON ({len(json_rows)} baris)")

            if not rows:
                failures.append({
                    "filename":     doc["filename"],
                    "section_type": section_type,
                    "issue":        "tidak ada baris finansial — MD & JSON fallback kosong",
                })
                continue

            for row in rows:
                fid += 1
                all_rows.append({
                    "id":           fid,
                    "document_id":  doc["id"],
                    "section_type": section_type,
                    "row_no":       row["no"],
                    "uraian":       row["uraian"],
                    "nilai_y":      row["nilai_y1"],   # rename: nilai_y1 → nilai_y (2023)
                    "nilai_y1":     row["nilai_y1_1"], # rename: nilai_y1_1 → nilai_y1 (2022)
                    "catatan":      row["catatan"],
                })

    return all_rows, failures


# ── CSV writer helper ─────────────────────────────────────────────────────────

def write_csv(path: Path, rows: list[dict], fieldnames: list[str]):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  Tulis {path.name}: {len(rows)} baris")


# ── Validasi ─────────────────────────────────────────────────────────────────

def validate(docs, sections, content, fin_rows):
    print("\n" + "=" * 60)
    print("VALIDASI")
    print("=" * 60)
    errors = []

    # documents
    tickers = [d["ticker"] for d in docs]
    sectors = [d["sector"] for d in docs]
    n_coal = sectors.count("coal_mining")
    n_palm = sectors.count("palm_oil")
    n_missing_sector = sectors.count("")
    print(f"  documents       : {len(docs)} baris | coal={n_coal} palm={n_palm} missing={n_missing_sector}")
    if len(docs) != 60:
        errors.append(f"documents: expected 60, got {len(docs)}")
    if n_coal != 30 or n_palm != 30:
        errors.append(f"sector distribution: coal={n_coal} palm={n_palm} (expected 30/30)")
    if len(set(tickers)) != len(tickers):
        from collections import Counter
        dupes = [t for t, c in Counter(tickers).items() if c > 1]
        errors.append(f"ticker duplikat: {dupes}")

    # sections
    doc_ids  = {d["id"] for d in docs}
    sec_ids  = {s["id"] for s in sections}
    bad_doc  = [s["id"] for s in sections if s["document_id"] not in doc_ids]
    bad_par  = [s["id"] for s in sections if s["parent_id"] and s["parent_id"] not in sec_ids]
    bad_lv   = [s["id"] for s in sections if s["level"] not in (1, 2)]
    bad_page = [s["id"] for s in sections if s["page_end"] < s["page_start"]]
    print(f"  sections        : {len(sections)} baris | bad_doc={len(bad_doc)} bad_parent={len(bad_par)} bad_level={len(bad_lv)} bad_page={len(bad_page)}")
    if bad_doc:   errors.append(f"sections orphan document_id: {bad_doc[:5]}")
    if bad_par:   errors.append(f"sections invalid parent_id: {bad_par[:5]}")
    if bad_lv:    errors.append(f"sections invalid level: {bad_lv[:5]}")
    if bad_page:  errors.append(f"sections page_end < page_start: {bad_page[:5]}")

    # section_content
    bad_sec     = [c["section_id"] for c in content if c["section_id"] not in sec_ids]
    empty_l1    = [c for c in content if not c["content"].strip()]
    print(f"  section_content : {len(content)} baris | bad_section_id={len(bad_sec)} empty_content={len(empty_l1)}")
    if bad_sec: errors.append(f"section_content orphan section_id: {bad_sec[:5]}")

    # financial_rows
    valid_types = {"neraca", "laba_rugi"}
    bad_fdoc    = [r["id"] for r in fin_rows if r["document_id"] not in doc_ids]
    bad_ftype   = [r["id"] for r in fin_rows if r["section_type"] not in valid_types]
    empty_ur    = [r["id"] for r in fin_rows if not r["uraian"].strip()]
    print(f"  financial_rows  : {len(fin_rows)} baris | bad_doc={len(bad_fdoc)} bad_type={len(bad_ftype)} empty_uraian={len(empty_ur)}")
    if bad_fdoc:  errors.append(f"financial_rows orphan document_id: {bad_fdoc[:5]}")
    if bad_ftype: errors.append(f"financial_rows invalid section_type: {bad_ftype[:5]}")
    if empty_ur:  errors.append(f"financial_rows uraian kosong: {empty_ur[:5]}")

    # Distribusi per sektor
    from collections import Counter
    sec_by_doc  = {s["document_id"]: 0 for s in sections}
    for s in sections:
        sec_by_doc[s["document_id"]] = sec_by_doc.get(s["document_id"], 0) + 1
    sector_of   = {d["id"]: d["sector"] for d in docs}
    coal_secs   = sum(v for k, v in sec_by_doc.items() if sector_of.get(k) == "coal_mining")
    palm_secs   = sum(v for k, v in sec_by_doc.items() if sector_of.get(k) == "palm_oil")
    coal_fin    = sum(1 for r in fin_rows if sector_of.get(r["document_id"]) == "coal_mining")
    palm_fin    = sum(1 for r in fin_rows if sector_of.get(r["document_id"]) == "palm_oil")
    print(f"\n  sections per sektor   : coal={coal_secs}  palm={palm_secs}")
    print(f"  financial_rows sektor : coal={coal_fin}  palm={palm_fin}")

    print()
    if errors:
        print("  GAGAL:")
        for e in errors:
            print(f"    ✗ {e}")
    else:
        print("  SEMUA CEK LULUS ✓")
    print("=" * 60)
    return errors


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    all_failures: list[dict] = []

    # 1. documents
    print("\n[1/4] documents.csv ...")
    doc_rows, doc_id_map, f = build_documents()
    all_failures.extend([{**x, "tahap": "documents"} for x in f])
    write_csv(OUT_DIR / "documents.csv", doc_rows, [
        "id", "filename", "company_name", "ticker", "sector", "has_toc", "has_md",
    ])
    doc_by_id = {d["id"]: d for d in doc_rows}

    # 2. sections
    print("\n[2/4] sections.csv ...")
    sec_rows, f = build_sections(doc_rows)
    all_failures.extend([{**x, "tahap": "sections"} for x in f])
    write_csv(OUT_DIR / "sections.csv", sec_rows, [
        "id", "document_id", "title", "level", "parent_id", "page_start", "page_end",
    ])

    # 3. section_content
    print("\n[3/4] section_content.csv ...")
    content_rows, f = build_section_content(sec_rows, doc_by_id)
    all_failures.extend([{**x, "tahap": "section_content"} for x in f])
    write_csv(OUT_DIR / "section_content.csv", content_rows, [
        "id", "section_id", "content",
    ])

    # 4. financial_rows
    print("\n[4/4] financial_rows.csv ...")
    fin_rows, f = build_financial_rows(doc_rows)
    all_failures.extend([{**x, "tahap": "financial_rows"} for x in f])
    write_csv(OUT_DIR / "financial_rows.csv", fin_rows, [
        "id", "document_id", "section_type", "row_no", "uraian", "nilai_y", "nilai_y1", "catatan",
    ])

    # 5. failures log
    if all_failures:
        write_csv(LOG_DIR / "failures.csv", all_failures,
                  ["tahap"] + [k for k in all_failures[0] if k != "tahap"])
        print(f"\n  {len(all_failures)} failure(s) dicatat di logs/failures.csv")
    else:
        print("\n  Tidak ada failure.")

    # 6. validasi
    errors = validate(doc_rows, sec_rows, content_rows, fin_rows)
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()

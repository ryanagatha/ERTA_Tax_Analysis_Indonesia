"""
financial_extractor.py
======================
Ekstrak tabel laporan keuangan dari file .md (output marker-pdf)
menjadi list of dict untuk ditampilkan di frontend.

Dipanggil oleh main.py:
    GET /api/financials/{filename}?section=neraca

Section values: neraca | laba_rugi | arus_kas | perubahan_ekuitas
"""

from __future__ import annotations

import re
import json
from pathlib import Path
from html.parser import HTMLParser

MD_DIR   = Path("/Users/macbook/Documents/apps_tesis/sawit/md")
JSON_DIR = Path("/Users/macbook/Documents/apps_tesis/sawit/json")

# ── Keyword deteksi section ─────────────────────────────────────────────────

SECTION_KEYWORDS: dict[str, list[str]] = {
    "neraca": [
        "POSISI KEUANGAN", "POSISIKEUANGAN", "LAPORAN POSISI",
        "LAPORANPOSISI", "NERACA KONSOLIDASI",
        "STATEMENT OF FINANCIAL POSITION", "STATEMENTS OF FINANCIAL POSITION",
    ],
    "laba_rugi": [
        "LABA RUGI", "LABA/RUGI", "LAPORAN LABA", "LAPORANLABARUGI",
        "PROFIT OR LOSS", "INCOME STATEMENT", "COMPREHENSIVE INCOME",
        "COMPREHENSIVEINCOME",
    ],
    "arus_kas": [
        "ARUS KAS", "ARUSKASKONSOLIDASIAN", "LAPORANARUSKASKONSOLIDASIAN",
        "CASH FLOW", "STATEMENTS OF CASH", "LAPORAN ARUS",
    ],
    "perubahan_ekuitas": [
        "PERUBAHAN EKUITAS", "PERUBAHANEKUITAS", "CHANGES IN EQUITY",
        "STATEMENTS OF CHANGES", "PERUBAHAN MODAL", "DEFISIENSI MODAL",
    ],
}

SECTION_TITLE: dict[str, str] = {
    "neraca":              "Laporan Posisi Keuangan",
    "laba_rugi":           "Laporan Laba Rugi",
    "arus_kas":            "Laporan Arus Kas",
    "perubahan_ekuitas":   "Laporan Perubahan Ekuitas",
}

# Tahun kolom header yang dikenali
YEAR_HEADERS = {"2023", "2022", "2021", "2020"}


# ── Helpers ─────────────────────────────────────────────────────────────────

def _is_separator(line: str) -> bool:
    return bool(re.match(r"^\s*\|[-| :]+\|\s*$", line))


def _split_row(line: str) -> list[str]:
    parts = line.strip().split("|")
    parts = [p.strip() for p in parts]
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return parts


def _is_header_row(cells: list[str]) -> bool:
    """
    Header row tabel keuangan:
    - Minimal 3 kolom
    - Cell pertama (uraian) pendek/kosong (< 50 karakter)
    - Setidaknya satu cell non-pertama berisi tahun (20XX) atau kata catatan/note
    """
    if len(cells) < 3:
        return False
    # Cell pertama harus pendek (kolom uraian header biasanya kosong)
    if len(cells[0].strip()) > 50:
        return False
    # Cek cell ke-2 dst
    for c in cells[1:]:
        cl = c.strip().lower()
        if re.search(r'\b20(2[0-4])\b', cl):
            return True
        if re.match(r'^catatan[\s/]*notes?$', cl) or cl in ("note", "notes", "catatan"):
            return True
    return False


def _clean_numeric(text: str) -> str:
    """
    Parse satu nilai numerik dari cell tabel keuangan.
    Menangani:
    - Nilai negatif dalam kurung: "(1.234.567)" → -1234567
    - Merged cells (dua angka dalam satu cell): "18.923 75.137" → 18923
    - Kurung tak lengkap akibat merge: "8.753) 7.104" → -8753
    """
    text = text.strip()
    if not text or text == "-":
        return ""

    # Ekstrak semua token angka (termasuk yang dalam kurung)
    # Pattern: "(angka)" ATAU "angka" (dengan titik/koma sebagai separator ribuan)
    tokens = re.findall(r'\([\d.,]+\s*\)|[\d.,]+', text)
    if not tokens:
        return ""

    # Ambil token pertama saja (jika ada merge, abaikan sisanya)
    raw = tokens[0].strip()

    # Cek negatif: kurung lengkap "(X)" atau sisa kurung buka di depan teks asli
    negative = raw.startswith("(") and ")" in raw
    if not negative and text.startswith("("):
        # Kurung buka ada di teks asli tapi tidak terbaca di token (e.g. "8.753) 7.104")
        negative = True

    inner = re.sub(r'[() ]', '', raw).replace(",", "")
    try:
        val = float(inner)
        result = int(-val) if negative else int(val)
        return str(result) if val == int(val) else str(-val if negative else val)
    except ValueError:
        return raw


def _token_to_str(raw: str, orig_starts_with_paren: bool = False) -> str:
    """Konversi satu token numerik mentah ke string bersih."""
    negative = raw.startswith("(") and ")" in raw
    if not negative and orig_starts_with_paren:
        negative = True
    inner = re.sub(r'[() ]', '', raw).replace(",", "")
    try:
        val = float(inner)
        result = int(-val) if negative else int(val)
        return str(result) if val == int(val) else str(-val if negative else val)
    except ValueError:
        return raw


def _get_numeric_tokens(text: str) -> list[str]:
    """Kembalikan semua token numerik dari cell (mentah, sebelum parsing)."""
    text = text.strip()
    if not text or text == "-":
        return []
    return re.findall(r'\([\d.,]+\s*\)|[\d.,]+', text)


def _try_split_uraian(uraian: str) -> list[str] | None:
    """
    Coba pisah uraian yang ter-merge OCR menjadi 2 nama akun.
    Return [part1, part2] jika berhasil, None jika tidak.

    Pattern yang ditangani:
    1. "...31 Desember 2022 NamaAkun" — split setelah referensi tahun
    2. "Pihak X Pihak Y" — dua frasa "Pihak ..." berurutan
    3. "AkunA(CatatanN) AkunB" — split setelah kurung tutup diikuti kata kapital
    """
    # Pattern 1: setelah referensi tahun "... 20XX [dan 20XX] NamaAkun"
    m = re.match(
        r'^(.+?\b20\d{2}(?:\s+dan\s+20\d{2})?)\s+([A-Z][^\d]{1,80})$',
        uraian
    )
    if m:
        p1, p2 = m.group(1).strip(), m.group(2).strip()
        if p2 and len(p2) < len(p1):
            return [p1, p2]

    # Pattern 2: "Pihak X Pihak Y" (frasa pendek ganda)
    m = re.match(r'^(Pihak \w+(?:\s+\w+)?)\s+(Pihak \w+(?:\s+\w+)?)$', uraian, re.IGNORECASE)
    if m:
        return [m.group(1).strip(), m.group(2).strip()]

    # Pattern 3: setelah kurung tutup pertama, kata kapital memulai akun baru
    m = re.match(r'^(.+?\([^)]+\))\s+([A-Z].+)$', uraian)
    if m:
        p1, p2 = m.group(1).strip(), m.group(2).strip()
        # Pastikan p2 bukan sekedar kelanjutan kalimat (harus cukup panjang atau kata benda)
        if p2 and len(p2) >= 4:
            return [p1, p2]

    return None


def _detect_section(lines: list[str], table_idx: int) -> str | None:
    """
    Scan BACKWARD dari posisi tabel — heading terdekat yang mengandung keyword section = section aktif.
    Aturan penerimaan baris:
    1. Baris ## heading (semua konten dianggap judul)
    2. Baris pendek (< 160 karakter, bukan baris tabel) — bisa title case atau ALL-CAPS
    3. Baris ALL-CAPS (60 char pertama ≥ 80% uppercase)
    Baris prosa panjang (biasanya dari CALK) diabaikan.
    """
    window = lines[max(0, table_idx - 30): table_idx]
    for line in reversed(window):
        s = line.strip()
        if not s:
            continue
        # Baris tabel: skip (bukan heading)
        if s.startswith("|"):
            continue
        upper_ns = s.upper().replace(" ", "")
        # Cek apakah baris ini mengandung keyword section
        matched_section = None
        for section, keywords in SECTION_KEYWORDS.items():
            for kw in keywords:
                if kw.replace(" ", "") in upper_ns:
                    matched_section = section
                    break
            if matched_section:
                break
        if not matched_section:
            continue
        # Baris ini mengandung keyword — validasi apakah ini heading (bukan prosa)
        if s.startswith("#"):
            return matched_section          # ## heading → pasti judul
        if len(s) < 160:
            return matched_section          # Baris pendek → kemungkinan judul section
        # Baris panjang → kemungkinan prosa CALK, periksa rasio kapital
        prefix = s[:60]
        alpha = [c for c in prefix if c.isalpha()]
        if alpha:
            upper_ratio = sum(1 for c in alpha if c.isupper()) / len(alpha)
            if upper_ratio >= 0.80:
                return matched_section      # ALL-CAPS di 60 char pertama → judul
    return None


def _guess_columns(header_cells: list[str]) -> tuple[int, int, int]:
    """
    Deteksi posisi kolom y1 (tahun berjalan), catatan, dan y1_1 (tahun lalu)
    berdasarkan konten header — robust terhadap variasi urutan kolom antar perusahaan.
    Return: (idx_y1, idx_catatan, idx_y1_1)
    """
    lower = [c.lower() for c in header_cells]

    # Cari kolom catatan
    idx_cat = next(
        (i for i, c in enumerate(lower) if "catatan" in c or "note" in c), -1
    )

    # Cari kolom tahun dengan regex (misal "2023", "31 Des 2023", "December 2023")
    year_cols: list[tuple[int, int]] = []  # (idx, year)
    for i, c in enumerate(lower):
        found = re.findall(r'\b(20\d{2})\b', c)
        if found:
            year_cols.append((i, int(found[0])))

    if len(year_cols) >= 2:
        # Ambil dua tahun unik terbesar — lebih besar = tahun berjalan (y1)
        year_cols_unique = sorted(
            {y: i for i, y in reversed(year_cols)}.items(),
            reverse=True,
        )
        if len(year_cols_unique) >= 2:
            idx_y1   = year_cols_unique[0][1]
            idx_y1_1 = year_cols_unique[1][1]
            return idx_y1, idx_cat, idx_y1_1
        # Hanya satu tahun unik — pakai posisi berurutan
        idx_y1 = year_cols[0][0]
        idx_y1_1 = year_cols[1][0] if len(year_cols) > 1 else idx_y1 + 1
        return idx_y1, idx_cat, idx_y1_1

    # Fallback: andaikan urutan posisional
    if idx_cat == -1:
        return 1, -1, 2
    elif idx_cat == 1:
        return 2, 1, 3   # catatan di kolom 1, tahun di 2 dan 3
    else:
        return 1, idx_cat, idx_cat + 1


# ── Fungsi utama ─────────────────────────────────────────────────────────────

def get_financial_rows(md_path: Path, section: str) -> list[dict]:
    """
    Baca file .md, ekstrak tabel untuk `section` yang diminta.
    Return list of:
        {no, uraian, nilai_y1, nilai_y1_1, catatan}
    """
    if not md_path.exists():
        return []

    with open(md_path, encoding="utf-8") as f:
        lines = [l.rstrip("\n") for l in f.readlines()]

    rows: list[dict] = []
    i = 0
    no = 1

    while i < len(lines):
        line = lines[i]

        if not line.strip().startswith("|"):
            i += 1
            continue
        if _is_separator(line):
            i += 1
            continue

        cells = _split_row(line)
        if not cells:
            i += 1
            continue

        if _is_header_row(cells):
            detected = _detect_section(lines, i)
            if detected != section:
                i += 1
                continue

            col_y1, col_cat, col_y1_1 = _guess_columns(cells)
            i += 1
            if i < len(lines) and _is_separator(lines[i]):
                i += 1

            while i < len(lines):
                data_line = lines[i]
                if not data_line.strip().startswith("|"):
                    break
                if _is_separator(data_line):
                    i += 1
                    continue

                data_cells = _split_row(data_line)
                if not data_cells or _is_header_row(data_cells):
                    i += 1
                    continue

                uraian = data_cells[0].strip()
                if not uraian:
                    i += 1
                    continue

                # Bersihkan uraian dari prefix tanggal yang ter-merge dari header
                # e.g. "31 Desember 2022 Aset Lancar" → "Aset Lancar"
                uraian = re.sub(
                    r'^(31\s+Des(?:ember)?\s+20\d{2}|December\s+31,?\s+20\d{2})\s*',
                    '', uraian, flags=re.IGNORECASE
                ).strip()
                if not uraian:
                    i += 1
                    continue

                raw_y1   = data_cells[col_y1]   if col_y1   < len(data_cells) else ""
                raw_y1_1 = data_cells[col_y1_1] if col_y1_1 < len(data_cells) else ""
                catatan  = data_cells[col_cat].strip() if col_cat != -1 and col_cat < len(data_cells) else ""

                if catatan and not re.match(r'^[\d\w,\. ]+$', catatan):
                    catatan = ""

                # Cek apakah ada 2 token numerik — kemungkinan hasil merge 2 baris
                tokens_y1   = _get_numeric_tokens(raw_y1)
                tokens_y1_1 = _get_numeric_tokens(raw_y1_1)
                split_parts = None
                if len(tokens_y1) >= 2:
                    split_parts = _try_split_uraian(uraian)

                if split_parts and len(split_parts) == 2:
                    # Pisahkan menjadi 2 baris: akun pertama pakai token[0], akun kedua token[1]
                    p1, p2 = split_parts
                    val2_y1   = _token_to_str(tokens_y1[1],   False) if len(tokens_y1)   > 1 else ""
                    val2_y1_1 = _token_to_str(tokens_y1_1[1], False) if len(tokens_y1_1) > 1 else ""
                    rows.append({
                        "no":         no,
                        "uraian":     p1,
                        "nilai_y1":   _token_to_str(tokens_y1[0],   raw_y1.strip().startswith("(")),
                        "nilai_y1_1": _token_to_str(tokens_y1_1[0], raw_y1_1.strip().startswith("(")) if tokens_y1_1 else "",
                        "catatan":    catatan,
                    })
                    no += 1
                    rows.append({
                        "no":         no,
                        "uraian":     p2,
                        "nilai_y1":   val2_y1,
                        "nilai_y1_1": val2_y1_1,
                        "catatan":    "",
                    })
                    no += 1
                else:
                    rows.append({
                        "no":         no,
                        "uraian":     uraian,
                        "nilai_y1":   _clean_numeric(raw_y1),
                        "nilai_y1_1": _clean_numeric(raw_y1_1),
                        "catatan":    catatan,
                    })
                    no += 1
                i += 1
            # Lanjut cari tabel lanjutan (neraca/laba rugi bisa tersebar di beberapa halaman)

        i += 1

    return rows


def get_section_from_toc_title(title: str) -> str | None:
    """Map judul TOC → nama section untuk ekstraksi finansial."""
    t = title.lower()
    if "posisi keuangan" in t or "neraca" in t:
        return "neraca"
    if "laba" in t and "rugi" in t:
        return "laba_rugi"
    if "arus kas" in t:
        return "arus_kas"
    if "perubahan ekuitas" in t or "perubahan modal" in t:
        return "perubahan_ekuitas"
    return None


# ── JSON fallback extractor ──────────────────────────────────────────────────

class _TableHTMLParser(HTMLParser):
    """Parse HTML tabel dari JSON marker-pdf → list of list of str."""
    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag in ("tr",):
            self._cur_row = []
        elif tag in ("td", "th"):
            self._cur_cell = []
            self._in_cell = True
        elif tag == "br" and self._in_cell:
            self._cur_cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._in_cell = False
            self._cur_row.append(" ".join(self._cur_cell).strip())
        elif tag == "tr":
            if self._cur_row:
                self.rows.append(self._cur_row)

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell.append(data)


def _html_table_to_rows(html: str) -> list[list[str]]:
    p = _TableHTMLParser()
    p.feed(html)
    return p.rows


_CONTENT_KEYWORDS: dict[str, list[str]] = {
    "neraca": [
        "ASET LANCAR", "ASETLANCAR", "CURRENT ASSETS", "CURRENTASSETS",
        "TOTAL ASET", "TOTALASET", "JUMLAH ASET", "JUMLAHASET",
        "TOTAL LIABILITAS DAN EKUITAS", "TOTALLIABILITASDANEKUITAS",
    ],
    "laba_rugi": [
        "PENJUALAN BERSIH", "PENJUALANBERSIH", "PENDAPATAN USAHA",
        "PENDAPATANUSAHA", "BEBAN POKOK", "BEBANPOKOK",
        "REVENUE", "NET SALES", "NETSALES",
    ],
    "arus_kas": [
        "ARUS KAS DARI", "ARUSKASDAR", "CASH FLOWS FROM",
        "AKTIVITAS OPERASI", "AKTIVITASOPERASI", "OPERATING ACTIVITIES",
    ],
    "perubahan_ekuitas": [
        "SALDO AWAL", "SALDOAWAL", "BEGINNING BALANCE",
        "DIVIDEN", "KOMPONEN EKUITAS", "KOMPONENEKUITAS",
    ],
}


def _section_from_html(html: str) -> str | None:
    """
    Deteksi section dari HTML tabel menggunakan scoring:
    - Hitung jumlah keyword yang cocok per section (SECTION_KEYWORDS + _CONTENT_KEYWORDS)
    - Section dengan score tertinggi menang
    Menghindari false-positive dari kolom bilingual (e.g. "Comprehensive Income" di
    tabel neraca karena judul laba rugi muncul sebagai nama kolom bahasa Inggris).
    """
    upper = html.upper().replace(" ", "")
    scores: dict[str, int] = {s: 0 for s in SECTION_KEYWORDS}

    for section, keywords in SECTION_KEYWORDS.items():
        for kw in keywords:
            if kw.replace(" ", "") in upper:
                scores[section] += 2  # bobot lebih tinggi untuk judul resmi

    for section, keywords in _CONTENT_KEYWORDS.items():
        for kw in keywords:
            if kw.replace(" ", "") in upper:
                scores[section] += 1

    best = max(scores, key=lambda s: scores[s])
    return best if scores[best] > 0 else None


def _rows_from_html_table(html: str, section: str) -> list[dict]:
    """Parse satu HTML tabel marker-pdf menjadi list of dict finansial."""
    raw_rows = _html_table_to_rows(html)
    if not raw_rows:
        return []

    # Cari header row (baris yang punya tahun di cell non-pertama)
    header_idx = None
    col_y1 = col_y1_1 = col_cat = -1
    for i, row in enumerate(raw_rows):
        if _is_header_row(row):
            header_idx = i
            col_y1, col_cat, col_y1_1 = _guess_columns(row)
            break

    if header_idx is None:
        return []

    rows: list[dict] = []
    no = 1
    for row in raw_rows[header_idx + 1:]:
        if not row:
            continue
        uraian = row[0].strip()
        # Bersihkan tanggal yang ter-merge
        uraian = re.sub(
            r'^(31\s+Des(?:ember)?\s+20\d{2}|December\s+31,?\s+20\d{2})\s*',
            '', uraian, flags=re.IGNORECASE
        ).strip()
        if not uraian:
            continue
        # Skip baris yang isinya cuma bahasa Inggris (kolom mirroring)
        if len(row) > 1 and not any(row[1:]):
            continue

        raw_y1   = row[col_y1]   if col_y1 != -1   and col_y1   < len(row) else ""
        raw_y1_1 = row[col_y1_1] if col_y1_1 != -1 and col_y1_1 < len(row) else ""
        catatan  = row[col_cat].strip() if col_cat != -1 and col_cat < len(row) else ""
        if catatan and not re.match(r'^[\d\w,\. ]+$', catatan):
            catatan = ""

        tokens_y1 = _get_numeric_tokens(raw_y1)
        split_parts = _try_split_uraian(uraian) if len(tokens_y1) >= 2 else None

        if split_parts and len(split_parts) == 2:
            tokens_y1_1 = _get_numeric_tokens(raw_y1_1)
            p1, p2 = split_parts
            rows.append({"no": no, "uraian": p1,
                         "nilai_y1":   _token_to_str(tokens_y1[0],   raw_y1.startswith("(")),
                         "nilai_y1_1": _token_to_str(tokens_y1_1[0], raw_y1_1.startswith("(")) if tokens_y1_1 else "",
                         "catatan": catatan})
            no += 1
            rows.append({"no": no, "uraian": p2,
                         "nilai_y1":   _token_to_str(tokens_y1[1],   False) if len(tokens_y1) > 1 else "",
                         "nilai_y1_1": _token_to_str(_get_numeric_tokens(raw_y1_1)[1], False) if len(_get_numeric_tokens(raw_y1_1)) > 1 else "",
                         "catatan": ""})
            no += 1
        else:
            rows.append({"no": no, "uraian": uraian,
                         "nilai_y1":   _clean_numeric(raw_y1),
                         "nilai_y1_1": _clean_numeric(raw_y1_1),
                         "catatan": catatan})
            no += 1

    return rows


def get_financial_rows_from_json(json_path: Path, section: str) -> list[dict]:
    """
    Fallback: ekstrak baris finansial langsung dari JSON marker-pdf.
    Dipakai saat MD tidak menghasilkan data lengkap.
    """
    if not json_path.exists():
        return []

    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    pages = data.get("children", [])
    rows: list[dict] = []
    no_offset = 1

    for page in pages:
        for block in page.get("children", []):
            if block.get("block_type") != "Table":
                continue
            html = block.get("html", "")
            if not html:
                continue
            detected = _section_from_html(html)
            if detected != section:
                continue
            page_rows = _rows_from_html_table(html, section)
            if page_rows:
                # Renumber no secara berurutan
                for r in page_rows:
                    r["no"] = no_offset
                    no_offset += 1
                rows.extend(page_rows)

    return rows


def json_path_from_pdf_name(pdf_filename: str) -> Path:
    """
    Dari nama file PDF, kembalikan path file .json yang sesuai.
    Mendukung dua konvensi penamaan:
      - {stem}.pdf.json  (marker-pdf default)
      - {stem}.json
    """
    stem = Path(pdf_filename).stem  # "PT Foo Tbk (TICK)" (tanpa .pdf)
    candidate1 = JSON_DIR / f"{stem}.pdf.json"
    if candidate1.exists():
        return candidate1
    return JSON_DIR / f"{stem}.json"


def md_path_from_pdf_name(pdf_filename: str) -> Path:
    """Dari nama file PDF, kembalikan path file .md yang sesuai."""
    stem = Path(pdf_filename).stem
    return MD_DIR / f"{stem}.md"

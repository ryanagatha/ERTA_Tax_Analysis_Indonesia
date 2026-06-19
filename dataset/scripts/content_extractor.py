"""
content_extractor.py
====================
Modul ekstraksi konten teks per halaman dari file JSON hasil parsing dokumen
laporan keuangan menggunakan marker-pdf / docling.

Pendekatan berbeda dengan toc_extractor.py:
  - toc_extractor.py   → membaca `metadata.table_of_contents` (struktur hierarki)
  - content_extractor.py → membaca `children` (blok konten per halaman)

Setiap dokumen JSON memiliki pohon blok bertingkat:
  JSON root
  └── children: [Page, Page, ...]
      └── children: [SectionHeader, Text, ListGroup, ...]
          └── children: [ListItem, ...]

Fungsi utama: `get_page_range_content(json_path, from_page, to_page)`
  - from_page, to_page: nomor halaman 1-indexed (sama dengan page di TOC)
  - Mengembalikan string teks bersih multi-halaman

Referensi tesis: Bab 3 – Modul Persiapan & Pemodelan Data Relasional-Vektor.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path


# ── Konstanta ──────────────────────────────────────────────────────────────

# Block type yang diabaikan (header/footer berulang, bukan isi bermakna)
_SKIP_BLOCK_TYPES = {"PageHeader", "PageFooter", "Image"}

# Tag HTML yang menghasilkan prefix heading dalam output
_HEADING_TAGS = {"h1", "h2", "h3", "h4"}


# ── Parser HTML internal ────────────────────────────────────────────────────

class _TextParser(HTMLParser):
    """
    Parser HTML minimal: ekstrak teks, ubah heading jadi prefix ##,
    abaikan tag <i> bilingual (teks terjemahan Inggris).

    Strategi bilingual: marker-pdf menempatkan terjemahan Inggris dalam
    tag <i>...</i> secara konsisten. Dengan skip_italic=True, hanya teks
    Indonesia (dalam <b> atau teks biasa) yang diambil.
    """

    def __init__(self, skip_italic: bool = True):
        super().__init__()
        self.skip_italic = skip_italic
        self._depth_italic = 0
        self._depth_heading = 0
        self._is_heading = False
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs):
        if tag == "i":
            self._depth_italic += 1
        elif tag in _HEADING_TAGS:
            self._depth_heading += 1
            self._is_heading = True

    def handle_endtag(self, tag: str):
        if tag == "i":
            self._depth_italic = max(0, self._depth_italic - 1)
        elif tag in _HEADING_TAGS:
            self._depth_heading = max(0, self._depth_heading - 1)
            if self._depth_heading == 0:
                self._is_heading = False

    def handle_data(self, data: str):
        if self.skip_italic and self._depth_italic > 0:
            return
        text = data.strip()
        if text:
            self.parts.append(text)

    def get_text(self) -> str:
        return " ".join(self.parts)


class _TableParser(HTMLParser):
    """
    Parser khusus untuk elemen <table> dari blok Table docling.
    Menghasilkan list of rows, setiap row adalah list of cell strings.
    Sel kosong tetap dipertahankan untuk menjaga alignment kolom.
    """

    def __init__(self):
        super().__init__()
        self._rows:    list[list[str]] = []
        self._current: list[str]       = []
        self._cell:    list[str]       = []
        self._in_cell  = False
        self._depth_i  = 0             # depth tag <i> (terjemahan Inggris)

    def handle_starttag(self, tag: str, attrs):
        if tag in ("tr",):
            self._current = []
        elif tag in ("td", "th"):
            self._cell   = []
            self._in_cell = True
        elif tag == "i":
            self._depth_i += 1

    def handle_endtag(self, tag: str):
        if tag in ("td", "th"):
            text = re.sub(r"\s+", " ", " ".join(self._cell)).strip()
            self._current.append(text)
            self._in_cell = False
        elif tag == "tr":
            if self._current:
                self._rows.append(self._current)
        elif tag == "i":
            self._depth_i = max(0, self._depth_i - 1)

    def handle_data(self, data: str):
        if self._in_cell and self._depth_i == 0:
            self._cell.append(data)

    def get_rows(self) -> list[list[str]]:
        return self._rows


def _parse_table_html(html: str) -> list[list[str]]:
    """Parse HTML tabel menjadi list of rows (list of cell texts)."""
    parser = _TableParser()
    parser.feed(html)
    rows = parser.get_rows()
    # Hapus baris yang semua selnya kosong
    return [r for r in rows if any(c.strip() for c in r)]


# ── Fungsi Pembantu ────────────────────────────────────────────────────────

def _html_to_text(html: str, skip_italic: bool = True) -> str:
    """Ubah HTML blok menjadi teks bersih satu baris."""
    if not html or "<content-ref" in html:
        return ""
    parser = _TextParser(skip_italic=skip_italic)
    parser.feed(html)
    text = parser.get_text()
    # Normalisasi whitespace
    return re.sub(r"\s+", " ", text).strip()


def _extract_block_text(block: dict, skip_italic: bool = True) -> list[str]:
    """
    Ekstrak semua teks dari satu blok dan sub-bloknya secara rekursif.
    Mengembalikan list baris teks (satu entri per blok bermakna).
    """
    block_type = block.get("block_type", "")
    lines: list[str] = []

    # Lewati header/footer dan gambar
    if block_type in _SKIP_BLOCK_TYPES:
        return []

    html = block.get("html", "") or ""

    if block_type == "SectionHeader":
        text = _html_to_text(html, skip_italic=skip_italic)
        if text:
            lines.append(f"### {text}")

    elif block_type in {"Text", "ListItem", "Caption", "Footnote"}:
        text = _html_to_text(html, skip_italic=skip_italic)
        if text:
            lines.append(text)

    elif block_type == "Table":
        # Parse HTML tabel secara per-baris agar struktur kolom terjaga.
        # Format output: setiap baris sebagai "cell1 | cell2 | ..."
        # Seluruh baris dalam satu tabel digabung dengan "\n" (bukan "\n\n")
        # sehingga frontend bisa mengenali mereka sebagai satu blok tabel.
        rows = _parse_table_html(html)
        if rows:
            row_lines = [" | ".join(r) for r in rows]
            lines.append("TABLE\n" + "\n".join(row_lines))
        return lines   # jangan rekursi ke children TableCell

    # Rekursi ke sub-blok (ListGroup, ListItem ber-anak, dsb.)
    # Pengecualian: Table sudah di-return lebih awal
    for child in block.get("children", []) or []:
        lines.extend(_extract_block_text(child, skip_italic=skip_italic))

    return lines


def _build_page_index(json_path: Path) -> dict[int, list[dict]]:
    """
    Bangun pemetaan page_idx (0-indexed) → list blok konten dari JSON.
    Dipanggil sekali; hasilnya dapat di-cache di level aplikasi.
    """
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    page_index: dict[int, list[dict]] = {}
    for child in data.get("children", []) or []:
        if child.get("block_type") != "Page":
            continue
        m = re.match(r"/page/(\d+)/", child.get("id", ""))
        if not m:
            continue
        page_idx = int(m.group(1))
        page_index[page_idx] = child.get("children", []) or []

    return page_index


# ── Fungsi Utama ───────────────────────────────────────────────────────────

def get_page_range_content(
    json_path: Path,
    from_page: int,
    to_page: int,
    skip_italic: bool = True,
) -> str:
    """
    Ekstrak teks dari rentang halaman dokumen JSON laporan keuangan.

    Parameter
    ---------
    json_path  : Path ke file JSON (hasil marker-pdf / docling)
    from_page  : Nomor halaman awal, 1-indexed (sama dengan `page` di TOC)
    to_page    : Nomor halaman akhir, 1-indexed (inklusif)
    skip_italic: Jika True, abaikan teks dalam tag <i> (terjemahan Inggris)

    Kembalikan
    ----------
    str: Teks bersih gabungan seluruh halaman dalam rentang, dipisahkan
         oleh baris kosong antar-paragraf.

    Catatan
    -------
    page_id dalam JSON bersifat 0-indexed, sedangkan parameter from_page
    dan to_page mengikuti konvensi 1-indexed yang sama dengan TOC.
    Konversi: page_idx = page_number - 1
    """
    page_index = _build_page_index(json_path)

    all_lines: list[str] = []

    for page_1indexed in range(from_page, to_page + 1):
        page_idx = page_1indexed - 1          # konversi ke 0-indexed
        blocks   = page_index.get(page_idx, [])

        page_lines: list[str] = []
        for block in blocks:
            extracted = _extract_block_text(block, skip_italic=skip_italic)
            page_lines.extend(extracted)

        if page_lines:
            all_lines.append("\n\n".join(page_lines))

    return "\n\n---\n\n".join(all_lines)  # pemisah antar-halaman


# ── CLI sederhana untuk debugging / presentasi ─────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("Usage: python content_extractor.py <json_path> <from_page> <to_page>")
        sys.exit(1)

    path      = Path(sys.argv[1])
    from_pg   = int(sys.argv[2])
    to_pg     = int(sys.argv[3])

    content = get_page_range_content(path, from_pg, to_pg)

    print(f"\nKonten Halaman {from_pg}–{to_pg} — {path.stem}")
    print("─" * 72)
    print(content[:3000])
    if len(content) > 3000:
        print(f"\n... ({len(content)} karakter total)")

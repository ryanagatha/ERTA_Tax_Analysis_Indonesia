"""
toc_extractor.py
================
Modul ekstraksi Daftar Isi (Table of Contents) granular dari file JSON hasil
parsing dokumen laporan keuangan menggunakan marker-pdf / docling.

Menghasilkan tiga level hierarki:
  Level 0  — Bagian utama laporan keuangan (Laporan Posisi Keuangan, dll.)
  Level 1  — Catatan atas Laporan Keuangan bernomor  (1. Umum, 2. Kebijakan…)
  Level 2  — Subbab berhurup di dalam catatan         (a. Dasar penyusunan…)

Aturan deduplication:
  - Level 0: satu entri per kelompok semantik (mis. "Laporan Auditor" dan
    "Independent Auditor's Report" dianggap satu kelompok → hanya yang pertama
    yang disertakan).
  - Level 1: setiap nomor catatan hanya muncul SATU kali pada halaman
    pertamanya. Entri "(lanjutan)" diabaikan jika nomornya sudah tercatat.
    `current_note` hanya diperbarui saat catatan baru ditambahkan; entri
    lanjutan tidak mengubah konteks induk.
  - Level 2: dilacak per (nomor_catatan_induk, huruf). Bilingual otomatis
    tersaring karena bahasa Indonesia muncul lebih dahulu di JSON.

Referensi tesis: Bab 3 – Modul Persiapan & Pemodelan Data Relasional-Vektor.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path


class _SimpleTextParser(HTMLParser):
    """Ekstrak semua teks dari HTML, opsional skip tag <i>."""
    def __init__(self, skip_italic: bool = False):
        super().__init__()
        self.skip_italic = skip_italic
        self._depth_i = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "i":
            self._depth_i += 1

    def handle_endtag(self, tag):
        if tag == "i":
            self._depth_i = max(0, self._depth_i - 1)

    def handle_data(self, data):
        if self.skip_italic and self._depth_i > 0:
            return
        t = data.strip()
        if t:
            self.parts.append(t)

    def get_text(self) -> str:
        return " ".join(self.parts)


# ── Konstanta ──────────────────────────────────────────────────────────────

_NOISE_RE = re.compile(
    r"^("
    r"catatan atas laporan keuangan"
    r"|lampiran\s+\d+/\d+"
    r"|\d+\s+(desember|december)\s+\d+"
    r"|expressed in millions"
    r"|dinyatakan dalam jutaan"
    r"|schedule$"
    r"|\(expressed in\)"
    r"|for the years? ended"
    r"|untuk tahun yang berakhir"
    r"|notes to the consolidated"
    r")",
    re.IGNORECASE,
)

# Kata kunci → canonical group untuk level-0.
# Dua keyword yang dipetakan ke group yang sama hanya menghasilkan SATU entri.
# Sertakan versi bahasa Indonesia DAN Inggris agar fallback scan children juga bekerja.
_MAIN_SECTION_MAP: dict[str, str] = {
    # ── Bahasa Indonesia ─────────────────────────────────────────────────
    "laporan posisi keuangan":           "posisi_keuangan",
    "laporan laba rugi":                 "laba_rugi",
    "laporan penghasilan komprehensif":  "laba_rugi",
    "laporan perubahan ekuitas":         "ekuitas",
    "laporan arus kas":                  "arus_kas",
    "laporan auditor":                   "auditor",
    "surat pernyataan":                  "surat_pernyataan",
    # ── Bahasa Inggris ───────────────────────────────────────────────────
    "statement of financial position":   "posisi_keuangan",
    "statements of financial position":  "posisi_keuangan",
    "consolidated statement of financial position": "posisi_keuangan",
    "statement of profit or loss":       "laba_rugi",
    "statements of profit or loss":      "laba_rugi",
    "profit or loss and other comprehensive": "laba_rugi",
    "statements of income":              "laba_rugi",
    "income statement":                  "laba_rugi",
    "laporan perubahan ekuita":          "ekuitas",  # OCR garbling (AALI: "EKUITA" → "EKUITAS")
    "defisiensi modal":                  "ekuitas",  # UNSP: perusahaan dengan ekuitas negatif
    "ekuitas yang dapat":                "ekuitas",  # TBLA: header tabel perubahan ekuitas
    "statement of changes in equity":    "ekuitas",
    "statements of changes in equity":   "ekuitas",
    "statements of changes in":          "ekuitas",  # AALI: OCR "FOULTY" ganti "EQUITY"
    "statement of cash flows":           "arus_kas",
    "statements of cash flows":          "arus_kas",
    "cash flow statement":               "arus_kas",
    "independent auditor":               "auditor",
    "director's statement":              "surat_pernyataan",
    "directors' statement":              "surat_pernyataan",
}

# 4 canonical group laporan keuangan inti yang harus selalu ada.
_CORE_GROUPS: frozenset[str] = frozenset(
    {"posisi_keuangan", "laba_rugi", "ekuitas", "arus_kas"}
)

# Jumlah karakter maksimum untuk satu entri TOC (entries melebihi ini adalah
# tabel / data yang bocor ke metadata, bukan judul bermakna).
_MAX_TITLE_LEN = 160


# ── Fungsi Pembantu ────────────────────────────────────────────────────────

def _normalize(raw: str) -> str:
    """Normalisasi whitespace: hapus newline, gabungkan spasi berlebih."""
    return re.sub(r"\s+", " ", raw.replace("\n", " ")).strip()


def _find_common_titles(entries: list[dict], total_pages: int,
                        threshold: float = 0.25) -> set[str]:
    """
    Temukan judul yang muncul di lebih dari `threshold` proporsi halaman.
    Judul-judul ini adalah header/footer berulang yang dianggap noise.
    """
    title_pages: dict[str, set] = defaultdict(set)
    for e in entries:
        title_pages[e["title"]].add(e["pid"])
    return {
        t for t, pages in title_pages.items()
        if len(pages) / max(total_pages, 1) > threshold
    }


def _is_noise(title: str, common: set[str]) -> bool:
    """True jika entri adalah noise yang harus diabaikan."""
    if title in common or len(title) < 4 or len(title) > _MAX_TITLE_LEN:
        return True
    return bool(_NOISE_RE.match(title.lower()))


def _main_section_group(title: str) -> str | None:
    """
    Kembalikan canonical group untuk entri level-0, atau None jika bukan
    bagian utama laporan keuangan.
    Dicek pada title ASLI (panjang berapapun) karena beberapa perusahaan
    menggabungkan nama perusahaan + judul section dalam satu string.
    """
    t = title.lower()
    for kw, group in _MAIN_SECTION_MAP.items():
        if kw in t:
            return group
    return None


def _extract_section_title(title: str) -> str:
    """
    Ekstrak bagian judul section yang bermakna dari string panjang yang
    mengandung nama perusahaan sebagai prefix.

    Prioritas: keyword bahasa Indonesia dicek lebih dahulu agar teks bilingual
    tidak menghasilkan "Statement OF" akibat keyword Inggris yang lebih panjang
    menang dalam pengurutan.

    Contoh:
      "PT FAP AGRI Tbk DAN ENTITAS ANAK LAPORAN LABA RUGI DAN PENGHASILAN
       KOMPREHENSIF LAIN KONSOLIDASIAN Untuk tahun-tahun yang berakhir..."
      → "Laporan Laba Rugi Dan Penghasilan Komprehensif Lain Konsolidasian"
    """
    t_lower = title.lower()

    # Keyword Indonesia (tidak ada huruf kapital di awal) — dicek LEBIH DAHULU
    # agar menang atas keyword Inggris yang mungkin lebih panjang.
    id_keywords = [kw for kw in _MAIN_SECTION_MAP if kw[0].islower()]
    en_keywords = [kw for kw in _MAIN_SECTION_MAP if kw[0].isupper() or not kw[0].isalpha()]

    def _try_keywords(kw_list):
        for kw in sorted(kw_list, key=len, reverse=True):
            idx = t_lower.find(kw)
            if idx >= 0:
                extracted = title[idx:]
                # Potong suffix tanggal / periode / satuan
                extracted = re.split(
                    r"\s+(?:tanggal|untuk tahun|untuk periode|per tanggal"
                    r"|\d{2}\s+desember|\d{4}\s+dan|\(disajikan|\(dinyatakan"
                    r"|untuk tahun-tahun)",
                    extracted, maxsplit=1, flags=re.IGNORECASE
                )[0]
                cleaned = _clean_l0_title(extracted.strip())
                # Tolak hanya jika hasil sangat pendek (≤ 2 kata) — artinya
                # keyword match tapi tidak menghasilkan judul bermakna.
                if len(cleaned.split()) >= 2:
                    return cleaned
        return None

    result = _try_keywords(id_keywords) or _try_keywords(en_keywords)
    if result:
        return result
    return _clean_l0_title(title)


def _clean_note_title(title: str) -> tuple[str, bool]:
    """
    Bersihkan judul dari:
    - "(lanjutan)" / "(continued)"
    - Duplikasi bilingual: "4. KAS DAN SETARA KAS 4. CASH AND CASH EQUIVALENTS"
      → "4. KAS DAN SETARA KAS"

    Mengembalikan (judul_bersih, is_continuation).
    """
    is_cont = bool(
        re.search(r"\(lanjutan\)|\(continued\)", title, re.IGNORECASE)
    )
    t = re.sub(r"\s*\(lanjutan\)|\s*\(continued\)", "",
               title, flags=re.IGNORECASE).strip()

    # Hapus teks Inggris setelah nomor catatan yang diulang
    # "4. PIUTANG USAHA 4. TRADE RECEIVABLES" → "4. PIUTANG USAHA"
    t = re.sub(r"\s+\d+\.\s+[A-Z].*$", "", t).strip()

    # Hapus teks Inggris setelah subbab yang diulang
    # "a. Dasar penyusunan a. Basis of preparation" → "a. Dasar penyusunan"
    t = re.sub(r"\s+[a-z]\.\s+[A-Z].*$", "", t).strip()

    # Hapus fragmen setelah " / "
    t = re.split(r"\s+/\s+", t)[0].strip()

    return t, is_cont


# Konjungsi/preposisi Indonesia yang harus tetap huruf kecil kecuali di awal
_ID_LOWERCASE = {
    'dan', 'atau', 'yang', 'di', 'ke', 'dari', 'untuk', 'dengan',
    'pada', 'atas', 'per', 'oleh', 'atas', 'dalam', 'tentang', 'sebagai',
}

# ── Pola untuk menghapus blok terjemahan Inggris yang disisipkan di tengah ──
# Pola ini menarget BLOK Inggris secara spesifik (bukan "sampai akhir string")
# sehingga teks Indonesia setelah blok tersebut tetap terjaga.

# 1. "Consolidated Statements of [...]" — terjemahan lengkap
_EN_CONSOL_STMT_RE = re.compile(
    r"\s+consolidated\s+statements?\s+of\b[^A-Z\u00C0-\u024F\n]*",
    re.IGNORECASE,
)
# 2. "Statements of [...]"
_EN_STMT_RE = re.compile(
    r"\s+statements?\s+of\b[^A-Z\u00C0-\u024F\n]*",
    re.IGNORECASE,
)
# 3. "And Its/The Subsidiaries [...]"
_EN_SUBS_RE = re.compile(
    r"\s+and\s+(?:its\s+)?subsidiaries?\b[^\n]*",
    re.IGNORECASE,
)
# 4. Fragmen Inggris di AKHIR string (trailing only, tidak greedy ke tengah)
_EN_TRAILING_RE = re.compile(
    r"\s+(?:consolidated|statements?|of\s+financial|financial\s+position"
    r"|cash\s+flows?|changes\s+in\s+equity|profit\s+or\s+loss"
    r"|other\s+comprehensive|for\s+the\s+year|ended\s+\d+)\b.*$",
    re.IGNORECASE,
)

# Trailing noise di akhir judul
_TRAILING_NOISE_RE = re.compile(
    r"\s*(?:adalah\s+sebagai\s+berikut|tahun\s+yang\s+berakhir\b|"
    r"per\b|pada\b|tanggal\b)[^\w]*$",
    re.IGNORECASE,
)
# Trailing konjungsi/preposisi Indonesia yang tertinggal setelah strip Inggris
_TRAILING_CONJ_RE = re.compile(
    r"\s+(?:dan|atau|yang|di|ke|dari|untuk|dengan|pada|atas|per|oleh|dalam)\s*$",
    re.IGNORECASE,
)


def _title_case_id(title: str) -> str:
    """
    Title case untuk judul Indonesia:
    - Huruf kapital semua (>3 huruf) → Title Case
    - Konjungsi/preposisi Indonesia → huruf kecil (kecuali kata pertama)
    - Kata pendek ≤3 huruf → dibiarkan
    - Kata berawalan digit/tanda baca (mis. "26.BEBAN") → capitalize bagian alfa-nya
    """
    words = title.split()
    result = []
    for i, w in enumerate(words):
        lower = w.lower()
        if i > 0 and lower in _ID_LOWERCASE:
            result.append(lower)
        elif w.isupper() and len(w) >= 3:
            if w[0].isalpha():
                result.append(w.capitalize())
            else:
                # Digit/tanda baca di depan (mis. "26.BEBAN") — capitalize setiap run huruf kapital
                result.append(re.sub(r'[A-Z]{2,}', lambda m: m.group().capitalize(), w))
        else:
            result.append(w)
    return " ".join(result)


def _clean_l0_title(title: str) -> str:
    """
    Bersihkan judul laporan utama (level 0) dari:
    1. Fragmen bahasa Inggris yang tercampur (bilingual interleaving)
    2. Trailing noise: "Per", "Pada", "adalah sebagai berikut", ":"
    3. Konjungsi all-caps: "DAN" → "dan", "ATAU" → "atau"

    Contoh:
      "Laporan Arus KAS Konsolidasian Statements OF Cash Flows"
      → "Laporan Arus Kas Konsolidasian"

      "Laporan Perubahan Ekuitas Statements OF Changes IN Equity"
      → "Laporan Perubahan Ekuitas"

      "laporan posisi keuangan adalah sebagai berikut:"
      → "Laporan Posisi Keuangan"
    """
    t = title.strip()

    # 1. Hapus blok "Consolidated Statements of [...]" — ganti dengan spasi agar
    #    kata Indonesia sebelum dan sesudahnya tidak bergabung tanpa spasi.
    t = _EN_CONSOL_STMT_RE.sub(" ", t)

    # 2. Hapus blok "Statements of [...]"
    t = _EN_STMT_RE.sub(" ", t)

    # 3. Hapus blok "And (Its) Subsidiaries [...]"
    t = _EN_SUBS_RE.sub(" ", t)

    # 4. Hapus fragmen Inggris yang tersisa di akhir string
    t = _EN_TRAILING_RE.sub("", t)

    # 5. Hapus trailing noise Indonesia ("adalah sebagai berikut", "per", "pada", dll.)
    t = _TRAILING_NOISE_RE.sub("", t)

    # 6. Hapus konjungsi/preposisi Indonesia yang tertinggal di akhir
    t = _TRAILING_CONJ_RE.sub("", t)

    # 7. Normalisasi spasi ganda akibat penghapusan di atas, lalu hapus tanda baca
    t = re.sub(r"\s+", " ", t).strip().rstrip(":.,;-– ").strip()

    # 8. Title case dengan aturan konjungsi Indonesia
    t = _title_case_id(t)

    # 9. Pastikan huruf pertama kapital
    if t:
        t = t[0].upper() + t[1:]

    return t


# ── Fungsi Utama ───────────────────────────────────────────────────────────

def build_toc(json_path: Path) -> list[dict]:
    """
    Bangun daftar isi granular tiga-level dari JSON laporan keuangan.

    Algoritma
    ---------
    1. Baca `metadata.table_of_contents` dari JSON.
    2. Normalisasi semua judul (strip newline, whitespace).
    3. Identifikasi noise:
       a. Judul yang muncul pada >25% halaman (header/footer berulang).
       b. Pola: tanggal, "Lampiran X/Y", "Notes to the Consolidated", dll.
       c. Judul terlalu panjang (>160 karakter) — data tabel yang bocor.
    4. Iterasi semua entri berurutan (urutan dalam JSON = urutan halaman):
       a. Level 0 → cocok dengan _MAIN_SECTION_MAP. Dedup per canonical group
          sehingga versi bahasa Inggris tidak ditambahkan dua kali.
       b. Level 1 → pola `^\\d+\\.`. Dedup per nomor catatan.
                    `current_note` HANYA diperbarui saat entri baru ditambahkan
                    (bukan saat entri lanjutan dilewati).
       c. Level 2 → pola `^[a-z]\\.`. Dedup per (nomor_catatan_induk, huruf).
    5. Kembalikan list terurut berdasarkan halaman.

    Parameter
    ---------
    json_path : Path

    Kembalikan
    ----------
    list[dict]: [{"page": int, "title": str, "level": 0|1|2}, …]
    """
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    raw_toc: list[dict] = (
        data.get("metadata", {}).get("table_of_contents", []) or []
    )

    # ── Langkah 1 & 2: Normalisasi ────────────────────────────────────────
    entries: list[dict] = []
    for item in raw_toc:
        pid   = item.get("page_id")
        title = _normalize(item.get("title") or "")
        if pid is None or not title:
            continue
        entries.append({"pid": pid, "title": title})

    if not entries:
        return []

    total_pages = max(e["pid"] for e in entries) + 1

    # ── Langkah 3: Deteksi noise ──────────────────────────────────────────
    common = _find_common_titles(entries, total_pages)

    # ── Langkah 4: Iterasi dan klasifikasi ────────────────────────────────
    result: list[dict] = []

    seen_main_groups: set[str]             = set()  # canonical group level-0
    seen_notes:       set[int]             = set()  # nomor catatan level-1
    seen_subbab:      set[tuple[int, str]] = set()  # (nomor_catatan, huruf)

    # nomor catatan induk aktif — diperbarui HANYA saat catatan baru ditambahkan
    current_note: int | None = None

    # Group yang ditemukan HANYA via entri "(lanjutan)" di metadata — perlu fallback
    # untuk menemukan halaman pertama yang sesungguhnya.
    cont_groups:    set[str]  = set()
    # Halaman (1-indexed) dari 4 laporan utama yang berhasil ditambahkan dari metadata TOC.
    # Digunakan untuk menghitung min_page fallback yang lebih akurat.
    core_l0_pages: list[int] = []

    for e in entries:
        raw_title = e["title"]
        page      = e["pid"] + 1

        # ── Fix D: Entri bare-number ("11.", "23.") — no title in metadata ──
        # Panjang ≤ 4 sehingga akan difilter noise; kita tetap klaim nomornya
        # agar dedup bekerja, dan tandai untuk children-scan fallback.
        if re.match(r'^\d+\.\s*$', raw_title):
            mn = int(re.match(r'^(\d+)', raw_title).group(1))
            if mn not in seen_notes:
                seen_notes.add(mn)
                current_note = mn
            continue

        # ── Level 0: Cek SEBELUM noise filter ─────────────────────────────
        # Fix B: Catatan bernomor (^\d+\.) yang judulnya mengandung keyword L0
        # (mis. "32. INFORMASI TAMBAHAN ... LAPORAN ARUS KAS") harus diproses
        # sebagai L1, bukan L0. Cek nomor SEBELUM group check.
        is_numbered_note = bool(re.match(r'^\d+\.', raw_title))
        group = None if is_numbered_note else _main_section_group(raw_title)
        if group is not None:
            if group not in seen_main_groups:
                # Cek bukan lanjutan atau laporan "entitas induk saja" (parent-only)
                is_cont_main = bool(
                    re.search(
                        r"\(lanjutan\)|\(continued\)|entitas induk saja|parent\s+(?:company|entity)\s+only",
                        raw_title, re.IGNORECASE,
                    )
                )
                if not is_cont_main:
                    seen_main_groups.add(group)
                    raw_clean  = _extract_section_title(raw_title)
                    final_title = _clean_l0_title(raw_clean)
                    # Gunakan judul kanonik Indonesia jika:
                    #   a) judul terlalu pendek (≤ 3 kata) — cleaning hapus semua kata
                    #   b) judul tidak mengandung "laporan" — kemungkinan Inggris/OCR garbled
                    #      (semua judul seksi laporan keuangan Indonesia dimulai "Laporan …")
                    if len(final_title.split()) <= 3 or "laporan" not in final_title.lower():
                        final_title = _GROUP_CANONICAL_TITLE.get(group, final_title)
                    result.append({
                        "page":  page,
                        "title": final_title,
                        "level": 0,
                    })
                    # Catat halaman laporan utama untuk kalkulasi min_page fallback
                    if group in _CORE_GROUPS:
                        core_l0_pages.append(page)
                else:
                    # Entri lanjutan ATAU laporan "entitas induk saja" (parent-only):
                    # blokir dari seen_main_groups agar entri false-positive sesudahnya
                    # tidak terambil, DAN tandai untuk fallback agar halaman pertama
                    # versi konsolidasian tetap ditemukan via scan children.
                    seen_main_groups.add(group)
                    if group in _CORE_GROUPS:
                        cont_groups.add(group)
            continue

        if _is_noise(raw_title, common):
            continue

        clean, is_cont = _clean_note_title(raw_title)
        if not clean or len(clean) < 4:
            continue

        # ── Level 1: Catatan bernomor (^\d+\.) ────────────────────────────
        # Fix C: \s* bukan \s+ — tangani "26.BEBAN..." tanpa spasi setelah titik
        # Karakter setelah titik harus huruf atau "(" (bukan digit) untuk mencegah
        # angka desimal/ribuan seperti "104.847.825.314" dianggap catatan 104.
        m_note = re.match(r"^(\d+)\.\s*([A-Za-z(])", raw_title)
        if m_note:
            num = int(m_note.group(1))

            if is_cont and num in seen_notes:
                # Entri lanjutan yang induknya sudah tercatat — lewati.
                # TIDAK memperbarui current_note agar konteks subbab tidak rusak.
                continue

            if num not in seen_notes:
                seen_notes.add(num)
                current_note = num   # perbarui konteks induk
                result.append({
                    "page":  page,
                    "title": _title_case_id(clean),
                    "level": 1,
                })
            continue

        # ── Level 2: Subbab berhurup (^[a-z]\.) ──────────────────────────
        m_sub = re.match(r"^([a-z])\.\s+", raw_title)
        if m_sub and current_note is not None:
            letter = m_sub.group(1)
            key    = (current_note, letter)

            if is_cont and key in seen_subbab:
                continue

            if key not in seen_subbab:
                seen_subbab.add(key)
                result.append({
                    "page":  page,
                    "title": _title_case_id(clean),
                    "level": 2,
                })
            continue

    # ── Langkah 5: Fallback — scan children blocks ─────────────────────────
    # Dua kondisi yang memerlukan fallback:
    #   A. Group sama sekali tidak ada di metadata TOC (completely missing)
    #   B. Group hanya ditemukan via entri "(lanjutan)" — perlu halaman pertama asli
    #      (cont_groups). Entri di metadata tertimpa false-positive sudah diblokir
    #      oleh seen_main_groups; fallback mencari halaman yang benar.
    missing_for_fallback = (_CORE_GROUPS - seen_main_groups) | cont_groups
    if missing_for_fallback:
        # Gunakan halaman TERKECIL dari 4 laporan utama yang berhasil ditemukan
        # di metadata (-6 halaman buffer) sebagai titik awal scan. Strategi ini
        # lebih akurat daripada pakai max karena laporan pertama (Posisi Keuangan)
        # bisa berada SEBELUM laporan lain yang ditemukan lebih dulu.
        if core_l0_pages:
            min_page = max(1, min(core_l0_pages) - 6)
        else:
            all_l0_pages = [r["page"] for r in result if r["level"] == 0]
            min_page = max(1, max(all_l0_pages) - 4) if all_l0_pages else 1
        result.extend(_scan_children_for_missing(data, missing_for_fallback, min_page=min_page))

    # ── Langkah 6: Fallback L1 — scan children untuk catatan yang hilang ──────
    # Cakup Fix A (tidak ada di metadata) dan Fix D (metadata hanya "N." tanpa judul).
    # "in_result_nums" = nomor catatan yang SUDAH ada di result dengan judul lengkap.
    in_result_nums: set[int] = set()
    for r in result:
        if r["level"] == 1:
            mn = re.match(r'^(\d+)\.', r["title"])
            if mn:
                in_result_nums.add(int(mn.group(1)))

    all_known = seen_notes | in_result_nums
    if all_known:
        max_note   = max(all_known)
        missing_l1 = {n for n in range(1, max_note + 1) if n not in in_result_nums}
        if missing_l1:
            result.extend(_scan_children_for_missing_l1(data, missing_l1))

    # Urut berdasarkan halaman, lalu level
    result.sort(key=lambda x: (x["page"], x["level"]))
    return result


# Judul kanonik Indonesia untuk setiap canonical group.
# Digunakan oleh fallback agar tidak salah ambil judul Inggris.
_GROUP_CANONICAL_TITLE: dict[str, str] = {
    "posisi_keuangan": "Laporan Posisi Keuangan Konsolidasian",
    "laba_rugi":       "Laporan Laba Rugi dan Penghasilan Komprehensif Lain Konsolidasian",
    "ekuitas":         "Laporan Perubahan Ekuitas Konsolidasian",
    "arus_kas":        "Laporan Arus Kas Konsolidasian",
}


def _scan_children_for_missing(data: dict, missing_groups: set[str], min_page: int = 1) -> list[dict]:
    """
    Fallback: scan `children` (block tree) untuk menemukan halaman yang
    mengandung header laporan keuangan utama yang tidak ada di metadata TOC.

    Berjalan hanya untuk canonical group yang belum ditemukan di metadata,
    sehingga tidak menghasilkan duplikat dengan entri yang sudah ada.
    """
    found: list[dict] = []
    seen_fallback: set[str] = set()

    # Keyword bahasa Indonesia saja (lebih presisi, hindari false positive dari
    # teks auditor yang menyebut "profit or loss" dalam konteks opini audit)
    _ID_KEYWORDS = {
        kw: grp for kw, grp in _MAIN_SECTION_MAP.items()
        if not any(c.isupper() for c in kw[:8])   # heuristik: keyword ID tidak all-caps di awal
        and not kw.startswith("state")
        and not kw.startswith("independent")
        and not kw.startswith("director")
        and not kw.startswith("income")
        and not kw.startswith("cash flow")
        and not kw.startswith("profit")
        and not kw.startswith("consolidat")
    }

    def _group_id_only(title: str) -> str | None:
        t = title.lower()
        for kw, grp in _ID_KEYWORDS.items():
            if kw in t:
                return grp
        return None

    for page_block in data.get("children", []) or []:
        if page_block.get("block_type") != "Page":
            continue

        m = re.match(r"/page/(\d+)/", page_block.get("id", ""))
        if not m:
            continue
        page_idx = int(m.group(1))
        page_1indexed = page_idx + 1

        # Lewati halaman yang terlalu awal (seksi auditor, cover, dll.)
        if page_1indexed < min_page:
            continue

        for block in page_block.get("children", []) or []:
            btype = block.get("block_type", "")
            # SectionHeader dan Text: scan penuh.
            # Table: hanya 40 karakter pertama — lihat komentar di bawah.
            if btype not in ("SectionHeader", "Text", "Table"):
                continue

            html = block.get("html", "") or ""
            parser = _SimpleTextParser(skip_italic=False)
            parser.feed(html)
            raw_text = _normalize(parser.get_text())
            if not raw_text:
                continue

            # Untuk tabel: periksa hanya 40 karakter pertama (setara satu baris judul).
            # Threshold ketat ini memastikan "Ekuitas yang dapat" pada tabel neraca
            # (muncul di ±60 kar.) tidak memicu false positive, sementara tabel
            # Perubahan Ekuitas yang dimulai "= Ekuitas Yang Dapat" tetap terdeteksi.
            check_text = raw_text[:40] if btype == "Table" else raw_text

            # Prioritaskan keyword Indonesia: lebih presisi, hindari false positive
            group = _group_id_only(check_text)
            # Fallback ke semua keyword jika tidak ada match Indonesia
            if group is None:
                group = _main_section_group(check_text)
            if group is None or group not in missing_groups:
                continue
            if group in seen_fallback:
                continue
            # Pastikan bukan "(lanjutan)"
            if re.search(r"\(lanjutan\)|\(continued\)", raw_text, re.IGNORECASE):
                continue

            seen_fallback.add(group)
            # Gunakan judul kanonik Indonesia — lebih andal daripada ekstrak
            # dari teks campuran Indonesia/Inggris hasil OCR.
            canonical = _GROUP_CANONICAL_TITLE.get(group)
            if canonical:
                title = canonical
            else:
                title = _clean_l0_title(_extract_section_title(raw_text))
            found.append({
                "page":  page_1indexed,
                "title": title,
                "level": 0,
            })
            # Jika semua yang dicari sudah ketemu, berhenti lebih awal
            if seen_fallback >= missing_groups:
                return found

    return found


def _scan_children_for_missing_l1(data: dict, missing_nums: set[int]) -> list[dict]:
    """
    Fallback L1: scan block tree untuk menemukan catatan bernomor yang tidak ada
    di metadata table_of_contents (atau hanya ada sebagai "N." tanpa judul).

    Tiga pola teks yang ditangani:

    1. Text / SectionHeader — nomor tepat di awal:
       "9. Piutang Usaha…"

    2. Table ALL-CAPS — judul Indonesia SEBELUM nomor (format bilingual):
       "PIUT ANG USAHA 6. TRADE RECEIVABLES data…"
       "LIABILITAS SEWA 23. LEASE LIABILITIES…"
       Dipicu oleh tabel yang menggabungkan header ID dan EN dalam satu sel.

    3. Table Title-Case — judul Indonesia Title Case sebelum nomor:
       "Pajak Dibayar Dimuka 9. Prepaid Taxes…"

    Pola 2 & 3 diekstrak dari teks SEBELUM nomor dan judul tersebut adalah
    bahasa Indonesia yang lebih bersih. OCR-fragment dua kata uppercase ≤5 char
    digabungkan otomatis ("PIUT ANG" → "PIUTANG").
    """
    found: list[dict] = []
    remaining = set(missing_nums)

    for page_block in data.get("children", []) or []:
        if page_block.get("block_type") != "Page":
            continue
        pm = re.match(r'/page/(\d+)/', page_block.get("id", ""))
        if not pm:
            continue
        page_num = int(pm.group(1)) + 1

        for block in page_block.get("children", []) or []:
            if not remaining:
                return found

            btype = block.get("block_type", "")
            if btype not in ("SectionHeader", "Text", "Table", "ListItem"):
                continue

            html = block.get("html", "") or ""
            parser = _SimpleTextParser(skip_italic=False)
            parser.feed(html)
            raw_text = _normalize(parser.get_text())
            if not raw_text:
                continue

            num = None
            title_text = None

            if btype == "Table":
                # Pola 2: ALL-CAPS title sebelum nomor
                # "LIABILITAS SEWA 23. LEASE…" → pre="LIABILITAS SEWA", num=23
                m_caps = re.match(
                    r'^[.;\s]*([A-Z][A-Z\s\-./()]{2,44}?)\s+(\d+)\.\s+[A-Z]',
                    raw_text[:100]
                )
                # Pola 3: Title-Case title sebelum nomor (satu kata atau lebih ≥3 huruf)
                # "Pajak Dibayar Dimuka 9. Prepaid…" atau "Persediaan 6. Inventories…"
                m_titl = re.match(
                    r'^[.;\s]*([A-Z][a-z]{2,}(?:[ \-][A-Z][a-z]{1,}){0,3})\s+(\d+)\.\s+[A-Z]',
                    raw_text[:100]
                ) if not m_caps else None

                mp = m_caps or m_titl
                if mp:
                    num = int(mp.group(2))
                    if num in remaining:
                        pre = mp.group(1).strip()
                        # Gabungkan fragmen OCR uppercase ≤5 char berurutan
                        pre = re.sub(r'\b([A-Z]{2,5})\s+([A-Z]{2,5})\b', r'\1\2', pre)
                        title_text = f"{num}. {pre}"
                else:
                    # Pola 1 fallback untuk Table: N. di awal (max 30 char junk sebelumnya)
                    mb = re.match(r'^.{0,30}?(\d+)\.\s+([A-Z\w])', raw_text[:80])
                    if mb:
                        num = int(mb.group(1))
                        if num in remaining:
                            title_text = raw_text[mb.start(1):]

                # Pola 4 (extended): scan full table text untuk N. di mana saja.
                # Menangani kasus seperti BWPT 32 di mana "32. Cost of (" muncul
                # jauh setelah header tabel dan tersplit antar-sel.
                if num is None:
                    for n in sorted(remaining):
                        m_ext = re.search(rf'\b{n}\.\s+([A-Z][A-Za-z])', raw_text)
                        if m_ext:
                            num = n
                            title_text = raw_text[m_ext.start():m_ext.start() + 120]
                            break
            else:
                # Text / SectionHeader / ListItem: N. harus tepat di posisi 0
                # Karakter setelah titik harus huruf — cegah false positive dari
                # angka desimal/ribuan seperti "104.847" dianggap catatan 104.
                m = re.match(r'^(\d+)\.\s*([A-Za-z(])', raw_text)
                if m:
                    num = int(m.group(1))
                    if num in remaining:
                        title_text = raw_text

            if num is None or num not in remaining or title_text is None:
                continue

            # Lewati entri lanjutan
            if re.search(r'\(lanjutan\)|\(continued\)', raw_text[:120], re.IGNORECASE):
                continue

            # Pre-truncate untuk Table: data tabel dimulai setelah tahun/angka panjang
            if btype == "Table":
                title_text = re.sub(
                    r'\s+(?:20\d{2}|19\d{2}|\d{6,}|\d+[,./]\d{3})\b.*$',
                    '', title_text[:200]
                ).strip()

            clean, is_cont = _clean_note_title(title_text)
            if is_cont or not clean or len(clean) < 4:
                continue

            # Bersihkan trailing: "14", "9.", "31 Desember" yang tersisa dari tabel
            clean = re.sub(r'\s+\d+\.?\s*$', '', clean).strip()
            clean = re.sub(
                r'\s+(?:31\s+)?(?:desember|december|maret|march|juni|june|september)\s*$',
                '', clean, flags=re.IGNORECASE
            ).strip()

            # Pastikan hasil clean masih mengandung nomor yang benar
            if not re.match(rf'^{num}\.', clean):
                continue

            remaining.discard(num)
            found.append({
                "page":  page_num,
                "title": _title_case_id(clean),
                "level": 1,
            })

    return found


# ── CLI sederhana untuk debugging / presentasi ────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python toc_extractor.py <path_to_json>")
        sys.exit(1)

    path  = Path(sys.argv[1])
    items = build_toc(path)

    INDENT = {0: "", 1: "  ", 2: "    "}
    MARKER = {0: "▸", 1: "·", 2: "–"}

    print(f"\nDaftar Isi — {path.stem}")
    print("─" * 72)
    for item in items:
        lv  = item["level"]
        print(f"  {INDENT[lv]}{MARKER[lv]} hal.{item['page']:>4}  {item['title']}")

    l0 = sum(1 for x in items if x["level"] == 0)
    l1 = sum(1 for x in items if x["level"] == 1)
    l2 = sum(1 for x in items if x["level"] == 2)
    print(f"\nTotal: {l0} bagian utama · {l1} catatan · {l2} subbab")

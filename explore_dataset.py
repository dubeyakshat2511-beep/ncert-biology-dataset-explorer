import argparse
import hashlib
import json
import ssl
import time
import urllib.request
from collections import Counter
from pathlib import Path
import pymupdf


def load_manifest(manifest_path: Path) -> list[dict]:
    with manifest_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data["documents"] if isinstance(data, dict) and "documents" in data else data


def load_pages(pages_path: Path) -> list[dict]:
    pages = []
    with pages_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                pages.append(json.loads(line))
    return pages


def resolve_pdf_path(base_dir: Path, entry: dict) -> Path:
    rel = Path(entry["relative_path"])
    if base_dir.name == rel.parts[0]:
        return base_dir.parent / rel
    return base_dir / Path(*rel.parts[1:])


def is_valid_file(pdf_path: Path, expected_sha256: str | None) -> bool:
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        return False
    if not expected_sha256:
        return True
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    return digest == expected_sha256


def download_missing_pdfs(base_dir: Path, chapters: list[dict]) -> None:
    print("Downloading & verifying NCERT Biology PDFs...")
    ctx = ssl._create_unverified_context()
    for idx, entry in enumerate(chapters, start=1):
        pdf_path = resolve_pdf_path(base_dir, entry)
        expected_sha = entry.get("sha256")
        if is_valid_file(pdf_path, expected_sha):
            continue
        if pdf_path.exists():
            pdf_path.unlink()  # Remove partial/corrupted download

        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        url = entry["source_url"]

        for attempt in range(1, 6):
            try:
                print(f"[{idx:02d}/32] Downloading {entry['document_id']} -> {pdf_path.name} (attempt {attempt}/5)")
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60, context=ctx) as resp, pdf_path.open("wb") as out:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
                if is_valid_file(pdf_path, expected_sha):
                    break
                print("  SHA-256 mismatch, retrying...")
                pdf_path.unlink(missing_ok=True)
            except Exception as exc:
                print(f"  Download interrupted ({exc}), retrying in 2s...")
                pdf_path.unlink(missing_ok=True)
                time.sleep(2)
        else:
            print(f"  [ERROR] Failed to download {entry['document_id']} after 5 attempts.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate NCERT Biology Dataset & Page IDs")
    parser.add_argument("--data-dir", type=Path, default=Path("NCERT_RAG_DATA"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--pages", type=Path, default=Path("data/pages.jsonl"))
    parser.add_argument("--download", action="store_true", help="Download missing PDFs from manifest source_url")
    parser.add_argument("--lookup-page-id", action="append", default=[], help="Page ID(s) to inspect")
    args = parser.parse_args()

    chapters = load_manifest(args.manifest)
    pages = load_pages(args.pages)

    if args.download:
        download_missing_pdfs(args.data_dir, chapters)

    pages_by_doc: dict[str, list[dict]] = {}
    all_page_ids: list[str] = []
    page_by_id: dict[str, dict] = {}

    for p in pages:
        doc_id = p["document_id"]
        pid = p["page_id"]
        pages_by_doc.setdefault(doc_id, []).append(p)
        all_page_ids.append(pid)
        page_by_id[pid] = p

    stats = {
        "Class 11": {"pdfs_opened": 0, "actual_pages": 0, "expected_pages": 0},
        "Class 12": {"pdfs_opened": 0, "actual_pages": 0, "expected_pages": 0},
    }
    issues: list[str] = []

    print("\n" + "=" * 72)
    print("NCERT BIOLOGY DATASET EXPLORATION & VALIDATION REPORT")
    print("=" * 72)

    for entry in chapters:
        doc_id = entry["document_id"]
        expected_count = int(entry["physical_page_count"])
        pdf_path = resolve_pdf_path(args.data_dir, entry)
        cls_label = "Class 11" if int(entry["class"]) == 11 else "Class 12"

        stats[cls_label]["expected_pages"] += expected_count

        if not pdf_path.exists():
            issues.append(f"[MISSING PDF] {doc_id}: Expected at {pdf_path}")
        else:
            try:
                with pymupdf.open(pdf_path) as doc:
                    actual_count = len(doc)
                stats[cls_label]["pdfs_opened"] += 1
                stats[cls_label]["actual_pages"] += actual_count
                if actual_count != expected_count:
                    issues.append(
                        f"[PAGE COUNT MISMATCH] {doc_id} ({pdf_path.name}): "
                        f"actual={actual_count}, expected={expected_count}"
                    )
            except Exception as exc:
                issues.append(f"[PDF READ ERROR] {doc_id} ({pdf_path}): {exc}")

        doc_pages = pages_by_doc.get(doc_id, [])
        phys_nums = [int(p["physical_page_number"]) for p in doc_pages]
        expected_seq = list(range(1, expected_count + 1))
        if sorted(phys_nums) != expected_seq:
            missing_p = set(expected_seq) - set(phys_nums)
            extra_p = [n for n, c in Counter(phys_nums).items() if c > 1]
            issues.append(
                f"[PAGE SEQUENCE ISSUE] {doc_id}: missing={sorted(missing_p)}, duplicates={sorted(extra_p)}"
            )

    dup_ids = [pid for pid, count in Counter(all_page_ids).items() if count > 1]
    if dup_ids:
        issues.append(f"[DUPLICATE PAGE IDs] {dup_ids}")

    c11 = stats["Class 11"]
    c12 = stats["Class 12"]
    print(f"\n{'Collection':<14} {'PDFs Opened':<14} {'Pages Counted':<16} {'Expected Pages':<16}")
    print("-" * 62)
    print(f"{'Class 11':<14} {c11['pdfs_opened']:<14} {c11['actual_pages']:<16} {c11['expected_pages']:<16}")
    print(f"{'Class 12':<14} {c12['pdfs_opened']:<14} {c12['actual_pages']:<16} {c12['expected_pages']:<16}")
    print("-" * 62)
    print(f"{'Total':<14} {c11['pdfs_opened'] + c12['pdfs_opened']:<14} {c11['actual_pages'] + c12['actual_pages']:<16} {c11['expected_pages'] + c12['expected_pages']:<16}")
    print(f"\nTotal entries in pages.jsonl : {len(all_page_ids)}")
    print(f"Unique Page IDs              : {len(set(all_page_ids))}")

    print("\n--- Validation Issues ---")
    if not issues:
        print("None! All PDFs, page counts, and Page IDs match perfectly.")
    else:
        for item in issues:
            print(f"- {item}")

    for target_pid in args.lookup_page_id:
        print("\n--- Page ID Lookup ---")
        record = page_by_id.get(target_pid)
        if not record:
            print(f"Page ID not found: {target_pid}")
            continue
        doc_id = record["document_id"]
        phys_page = int(record["physical_page_number"])
        chap = next((c for c in chapters if c["document_id"] == doc_id), None)
        pdf_path = resolve_pdf_path(args.data_dir, chap) if chap else Path("Unknown")
        print(f"Page ID       : {target_pid}")
        print(f"Document ID   : {doc_id}")
        print(f"Chapter       : {chap.get('chapter_title') if chap else 'Unknown'} (Class {chap.get('class') if chap else '?'})")
        print(f"Physical Page : {phys_page}")
        print(f"PDF Location  : {pdf_path}")
        if pdf_path.exists():
            with pymupdf.open(pdf_path) as doc:
                snippet = " ".join(doc[phys_page - 1].get_text("text").split())[:350]
            print(f"Text Snippet  : {snippet}...")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Download NCERT textbook chapter PDFs.

The viewer page  https://ncert.nic.in/textbook.php?iemh1=<chapter>-6
serves the PDF   https://ncert.nic.in/textbook/pdf/iemh1<chapter:02d>.pdf

The script walks chapter numbers 1, 2, 3, ... for each book code and stops
when the server no longer returns a PDF (or when --max-chapters is reached).

Usage:
    pip install requests
    python ncert_downloader.py                      # downloads iemh1 and iemh2
    python ncert_downloader.py --books iemh1        # only one book
    python ncert_downloader.py --out my_folder --max-chapters 15
"""

import truststore
truststore.inject_into_ssl()

import argparse
import os
import sys
import time

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


BASE_VIEW = "https://ncert.nic.in/textbook.php?{code}={chapter}-6"
BASE_PDF = "https://ncert.nic.in/textbook/pdf/{code}{chapter:02d}.pdf"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "application/pdf,*/*",
}

DEFAULT_BOOKS = ["iemh2", "iemh1"]


def download_chapter(session, code, chapter, out_dir, retries=3):
    """Download one chapter. Returns True if a PDF was saved, False if none exists."""
    view_url = BASE_VIEW.format(code=code, chapter=chapter)
    pdf_url = BASE_PDF.format(code=code, chapter=chapter)
    dest = os.path.join(out_dir, f"{code}{chapter:02d}.pdf")

    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        print(f"  [skip] {dest} already exists")
        return True

    for attempt in range(1, retries + 1):
        try:
            # Referer mimics clicking through from the textbook viewer page
            resp = session.get(
                pdf_url, headers={"Referer": view_url}, stream=True, timeout=60
            )
            if resp.status_code == 404:
                return False
            resp.raise_for_status()

            ctype = resp.headers.get("Content-Type", "")
            first = next(resp.iter_content(chunk_size=8192), b"")
            if not first.startswith(b"%PDF") and "pdf" not in ctype.lower():
                # Server returned an HTML error page instead of a PDF
                return False

            tmp = dest + ".part"
            with open(tmp, "wb") as f:
                f.write(first)
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            os.replace(tmp, dest)
            size_kb = os.path.getsize(dest) / 1024
            print(f"  [ok]   {view_url}  ->  {dest} ({size_kb:.0f} KB)")
            return True

        except requests.RequestException as e:
            print(f"  [retry {attempt}/{retries}] chapter {chapter}: {e}")
            time.sleep(2 * attempt)

    print(f"  [fail] could not download chapter {chapter} of {code}")
    return False


def download_book(session, code, out_root, max_chapters):
    out_dir = os.path.join(out_root, code)
    os.makedirs(out_dir, exist_ok=True)
    print(f"\nBook: {code}  (saving to {out_dir})")

    saved = 0
    misses = 0
    for chapter in range(1, max_chapters + 1):
        if download_chapter(session, code, chapter, out_dir):
            saved += 1
            misses = 0
        else:
            misses += 1
            print(f"  [none] no PDF for chapter {chapter}")
            # Two missing chapters in a row => assume the book has ended
            if misses >= 2:
                break
        time.sleep(1)  # be polite to the server

    print(f"Done with {code}: {saved} chapter(s) downloaded.")
    return saved


def main():
    parser = argparse.ArgumentParser(description="Download NCERT chapter PDFs")
    parser.add_argument("--books", nargs="+", default=DEFAULT_BOOKS,
                        help="Book codes from the URL, e.g. iemh1 iemh2")
    parser.add_argument("--out", default="ncert_pdfs",
                        help="Output folder (default: ncert_pdfs)")
    parser.add_argument("--max-chapters", type=int, default=20,
                        help="Highest chapter number to try (default: 20)")
    args = parser.parse_args()

    total = 0
    with requests.Session() as session:
        session.headers.update(HEADERS)
        # session.verify = "/etc/ssl/certs/ca-certificates.crt"
        session.verify = False
        for code in args.books:
            total += download_book(session, code, args.out, args.max_chapters)

    print(f"\nAll done. {total} PDF(s) saved under '{args.out}'.")
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())

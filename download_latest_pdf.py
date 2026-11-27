
import re
import argparse
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import requests
import pymupdf as fitz
from bs4 import BeautifulSoup


BASE_DIR = Path(__file__).resolve().parent

BASE_URL = "http://www.thairicemillers.org/"

LIST_URL = (
    BASE_URL
    + "index.php?lay=show&ac=article"
    + "&Ntype=19&thispage=1"
)

PDF_DIR = BASE_DIR / "pdf"
PDF_DIR.mkdir(exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 RiceGuard"
}

session = requests.Session()
session.headers.update(HEADERS)


# Convert Buddhist year to Gregorian year
def extract_date(url):

    filename = unquote(
        Path(urlparse(url).path).name
    )

    match = re.search(
        r"pricerice(\d{2})(\d{2})(\d{4})",
        filename,
        re.IGNORECASE
    )

    if not match:
        return None

    day, month, year = map(int, match.groups())

    if year >= 2400:
        year -= 543

    try:
        return date(year, month, day)

    except ValueError:
        return None


# Get PDF links
def get_pdf_links():

    print("Connecting to Thai Rice Millers Association...")

    response = session.get(
        LIST_URL,
        timeout=60
    )

    response.raise_for_status()
    response.encoding = response.apparent_encoding

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    links = set()

    for tag in soup.find_all("a", href=True):

        url = urljoin(
            response.url,
            tag["href"]
        )

        if urlparse(url).path.lower().endswith(".pdf"):
            links.add(url)

    results = []

    for url in links:

        report_date = extract_date(url)

        if report_date is not None:

            results.append({
                "date": report_date,
                "url": url
            })

        else:

            print("Skipped unknown filename:", url)

    results.sort(
        key=lambda item: (item["date"], item["url"]),
        reverse=True
    )

    print("Total PDF links:", len(links))
    print("Dated reports:", len(results))

    return results


# Validate PDF
def is_valid_pdf(path):

    if not path.exists():
        return False

    try:

        with fitz.open(str(path)) as doc:
            return doc.is_pdf and doc.page_count > 0

    except Exception:
        return False


# Download PDF
def download_pdf(item):

    url = item["url"]
    report_date = item["date"]

    filename = unquote(
        Path(urlparse(url).path).name
    )

    output_path = PDF_DIR / filename

    if is_valid_pdf(output_path):

        print("[EXISTS]", filename)

        return False

    print("[DOWNLOADING]", report_date)
    print(filename)

    temp_path = output_path.with_suffix(".part")

    try:

        with session.get(
            url,
            timeout=(15, 90),
            stream=True
        ) as response:

            response.raise_for_status()

            with open(temp_path, "wb") as file:

                for chunk in response.iter_content(
                    chunk_size=8192
                ):

                    if chunk:
                        file.write(chunk)

        if not is_valid_pdf(temp_path):
            raise ValueError("Invalid PDF file")

        temp_path.replace(output_path)

        print("[SUCCESS]", output_path)

        return True

    finally:

        if temp_path.exists():
            temp_path.unlink()


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--all",
        action="store_true",
        help="Download all historical reports"
    )

    parser.add_argument(
        "--days",
        type=int,
        default=1,
        help="Download the latest N report dates"
    )

    args = parser.parse_args()

    if args.days < 1:
        parser.error("--days must be at least 1")

    reports = get_pdf_links()

    if not reports:

        print("No dated reports found.")

        return

    latest_date = reports[0]["date"]

    print("\nLatest report:", latest_date)

    if args.all:

        selected = reports

    else:

        dates = sorted(
            {item["date"] for item in reports},
            reverse=True
        )[:args.days]

        selected = [
            item for item in reports
            if item["date"] in dates
        ]

    downloaded = 0
    failed = 0

    for item in selected:

        try:

            if download_pdf(item):

                downloaded += 1

                time.sleep(1)

        except Exception as e:

            failed += 1

            print("[ERROR]", item["url"], e)

    print("\n" + "=" * 50)

    print("Latest report:", latest_date)
    print("Selected:", len(selected))
    print("New downloads:", downloaded)
    print("Failed:", failed)
    print("PDF folder:", PDF_DIR)

    print("=" * 50)

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date

from rice_price_reader import read_pdf

BASE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=1)
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--no-download', action='store_true')
    parser.add_argument('--reprocess', action='store_true', help='Re-read previously imported local reports')
    parser.add_argument('--dry-run', action='store_true', help='Test local reports without changing JSON or CSV')
    args = parser.parse_args()
    if args.dry_run:
        args.no_download = True
        args.reprocess = True
    import pymupdf
    print('RiceGuard updater V5 | PyMuPDF', pymupdf.VersionBind)
    if args.days < 1:
        parser.error('--days must be positive')
    if not args.no_download:
        cmd = [sys.executable, str(BASE / 'download_latest_pdf.py')]
        cmd += ['--all'] if args.all else ['--days', str(args.days)]
        subprocess.run(cmd, cwd=BASE, check=True)

    target = BASE / 'rice_prices.json'
    old = json.loads(target.read_text(encoding='utf-8-sig')) if target.exists() else []
    if not isinstance(old, list):
        raise ValueError('Existing JSON must be a list')
    rows = list(old)
    seen = {r['source'] for r in old}
    files = {p.name: p for folder in (BASE, BASE / 'pdf')
             for p in folder.glob('*') if p.is_file() and
             p.name.lower().startswith('pricerice') and p.suffix.lower() == '.pdf'}
    if not files and not rows:
        raise SystemExit('No PDF or existing prices found')
    added = 0
    no_regional = 0
    failures = []
    for name, path in sorted(files.items()):
        if name in seen and not args.reprocess:
            print('[ALREADY IMPORTED]', name)
            continue
        try:
            dt, items = read_pdf(path)
            m = re.match(r'pricerice(\d{2})(\d{2})(\d{4})', name, re.I)
            if m:
                d, mo, y = map(int, m.groups())
                expected = date(y - 543 if y >= 2400 else y, mo, d).isoformat()
                if dt != expected:
                    raise ValueError(f'Date mismatch: {name}: {dt} != {expected}')
        except Exception as exc:
            failures.append((name, str(exc)))
            print("[PARSE ERROR]", name, exc)
            continue
        if not any(r['min_price'] is not None for r in items):
            no_regional += 1
            print('[NO REGIONAL PRICES]', name)
            continue
        # Replace a report date as a unit, not a mix of two report versions.
        rows = [r for r in rows if r['date'] != dt] + items
        added += 1
        print('[IMPORTED]', dt, name, len(items), 'rows')
    with (BASE / 'rice_import_errors.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['filename', 'error'])
        writer.writerows(failures)
    if not rows:
        raise SystemExit('No regional prices found; existing files unchanged')
    if args.dry_run:
        print('[DRY RUN] Existing JSON and CSV unchanged')
    elif not added and target.exists() and (BASE / 'rice_prices.csv').exists():
        print('[NO UPDATE] Existing JSON and CSV unchanged')
    else:
        rows.sort(key=lambda r: (r['date'], r['province'], r['rice_type'], r.get('crop_year') or '', r['condition']))
        fields = list(dict.fromkeys(k for r in rows for k in r))
        with TemporaryDirectory(dir=BASE) as tmp:
            j = Path(tmp) / 'rice_prices.json'
            c = Path(tmp) / 'rice_prices.csv'
            j.write_text(json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
            with c.open('w', encoding='utf-8-sig', newline='') as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            c.replace(BASE / c.name)
            j.replace(target)
        print('[SAVED]', target)
    print('Failed to parse:', len(failures))
    print('No regional prices:', no_regional)
    print('Dates in database:', len({r['date'] for r in rows}))
    print('Error report:', BASE / 'rice_import_errors.csv')
    print('Imported reports:', added)
    print('Total rows:', len(rows))
    print('Latest data:', max(r['date'] for r in rows if r['min_price'] is not None))


if __name__ == '__main__':
    main()

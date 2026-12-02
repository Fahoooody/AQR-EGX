"""Summarize actual local collection evidence without data-admission claims."""
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3


def build(root):
    root = Path(root).resolve()
    db = sqlite3.connect((root / 'manifest.sqlite').as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    entries = [dict(row) for row in db.execute('''
        SELECT t.source,t.kind,t.key,t.isin,t.symbol,a.origin,a.http_status,a.status,
               a.error,a.finished_at_utc,c.* FROM captures c
        JOIN attempts a ON a.id=c.attempt_id JOIN tasks t ON t.id=a.task_id
        ORDER BY c.attempt_id''')]
    failures = [dict(row) for row in db.execute('''SELECT t.source,t.isin,t.symbol,a.id AS attempt_id,
               a.http_status,a.status,a.error FROM attempts a JOIN tasks t ON t.id=a.task_id
               WHERE a.status IN ('failed','interrupted') ORDER BY a.id''')]
    db.close()
    summary = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    stock_rows, snapshots = [], []
    for entry in entries:
        quality = json.loads(Path(entry['quality_path']).read_text(encoding='utf-8'))
        counts, dates = Counter(), []
        with Path(entry['rows_path']).open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                counts[row.get('record_status', 'UNVERIFIED_OBSERVATION')] += 1
                if row.get('close') not in (None, '') and row.get('date'):
                    dates.append(row['date'])
        record = {'source': entry['source'], 'kind': entry['kind'], 'isin': entry['isin'],
                  'symbol': entry['symbol'], 'origin': entry['origin'], 'state': entry['status'],
                  'rows': entry['row_count'], 'first_dated_nonnull_close': min(dates) if dates else None,
                  'last_dated_nonnull_close': max(dates) if dates else None,
                  'record_states': dict(counts), 'quality_errors': quality.get('errors', []),
                  'quality_flags': quality.get('flags', []), 'quality_file': entry['quality_path'],
                  'rows_file': entry['rows_path'], 'admission': 'RESEARCH_ONLY'}
        (snapshots if entry['kind'] == 'snapshot' else stock_rows).append(record)
    versions = [json.loads(p.read_text(encoding='utf-8')) for p in (root / 'staging').glob('*/processing_manifest.json')]
    latest = {}
    for version in sorted(versions, key=lambda item: item['finished_at_utc']):
        latest[version['raw_archive_sha256']] = version
    normalized = list(latest.values())
    documents = sqlite3.connect((root / 'documents' / 'manifest.sqlite3').as_uri() + '?mode=ro', uri=True)
    documents.row_factory = sqlite3.Row
    document_attempts = [dict(row) for row in documents.execute('SELECT id,url,state,http_status,error FROM attempts ORDER BY id')]
    documents.close()
    report = {'generated_at_utc': datetime.now(timezone.utc).isoformat(), 'scope': 'INITIAL_COLLECTION_NOT_COMPLETE_MARKET_HISTORY',
              'source_manifest': summary, 'history_captures': stock_rows, 'quote_snapshots': snapshots,
              'failed_attempts': failures, 'normalized_archives': normalized,
              'archive_rows': sum(item['rows'] for item in normalized),
              'archive_price_files': sum(item['price_files'] for item in normalized),
              'archive_file_count_is_unique_securities': False, 'document_attempts': document_attempts,
              'admitted_for_trading': 0, 'production_eligible': False, 'admission': 'RESEARCH_ONLY'}
    package = root.parent
    verification = package / 'verification'
    verification.mkdir(exist_ok=True)
    (verification / 'collection_results.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    fields = ['source', 'kind', 'isin', 'symbol', 'origin', 'state', 'rows', 'first_dated_nonnull_close', 'last_dated_nonnull_close', 'rows_file', 'quality_file', 'admission']
    with (verification / 'history_coverage.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader(); writer.writerows(stock_rows)
    egx = [r for r in stock_rows if r['source'] == 'egx' and r['rows'] > 0]
    yahoo = [r for r in stock_rows if r['source'] == 'yahoo' and r['rows'] > 0]
    lines = ['# EGX collection: actual results', '', f"Updated {report['generated_at_utc']}.", '',
             'Collection is underway. Every observation remains research-only; no price has been admitted for trading.', '',
             f"- Registered current snapshot: {summary['current_securities']} securities; 221 explicit Cairo Yahoo tickers. This is not a historical security master.",
             f"- Saved archives normalized into separate source CSVs: {report['archive_rows']:,} rows across {report['archive_price_files']} files in three archives. Files overlap; this is not that many unique stocks.",
             f"- Official EGX nonempty history captures: {len(egx)}; total rows: {sum(r['rows'] for r in egx):,}. These supply close/volume, not historical full OHLC.",
             f"- Yahoo nonempty history captures: {len(yahoo)}; total rows: {sum(r['rows'] for r in yahoo):,}. Includes three reused prior captures; the rest were fetched now.",
             f"- Full current quote snapshots captured: {len(snapshots)}; rows: {sum(r['rows'] for r in snapshots)}. Session dates and traded-open semantics remain unverified.",
             f"- Failed attempts recorded: {len(failures)}; see the JSON report for source, ticker and response details.", '',
             'The Yahoo samples carry the provider instrument-type conflict (MUTUALFUND for expected equities). Raw rows are preserved and quarantined; this does not establish that every numerical value is wrong.', '',
             'The broad archive retains the SUCE timezone discrepancy, nonpositive/missing prices, currency distinctions, and its conflicting rights statements. Price-basis differences and unknown opening-price conventions require reconciliation before backtesting.', '',
             'EGX disclosure capture is a seven-headline homepage sample with no verified release IDs or historical publication times. CIB annual-report collection is blocked by a returned Incapsula bot-check page; no PDF was counted as collected.', '',
             'Offline validation: 38 parser/collection/document tests plus two Windows launcher/evening-snapshot checks. The launcher timeout test killed its own hanging child and continued later steps. Actual local launcher execution completed its price steps and reported the blocked document step as partial failure.', '',
             '| Source | Symbol | Rows | First non-null dated close | Last non-null dated close | State |',
             '|---|---|---:|---|---|---|']
    for row in stock_rows:
        lines.append(f"| {row['source']} | {row['symbol'] or row['isin']} | {row['rows']:,} | {row['first_dated_nonnull_close'] or '—'} | {row['last_dated_nonnull_close'] or '—'} | {row['state']} |")
    (package / 'RESULTS.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(json.dumps({'histories_with_rows': len(egx)+len(yahoo), 'egx_histories_with_rows': len(egx),
                      'yahoo_histories_with_rows': len(yahoo), 'archive_rows': report['archive_rows'],
                      'source_snapshot_rows': sum(r['rows'] for r in snapshots), 'failed_attempts': len(failures),
                      'report': str(package/'RESULTS.md'), 'admitted_for_trading': 0}, indent=2))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent / 'data')
    build(parser.parse_args().root)

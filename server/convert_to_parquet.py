"""Convert server/omni_processed.csv to server/omni_processed.parquet.

Read-only with respect to the CSV: this never rewrites or regenerates it, and
never touches DataPreprocessing/. The Parquet file is purely a faster load
path for api.py, which falls back to the CSV if it is missing.

    python server/convert_to_parquet.py
"""
import os
import sys
import time

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, 'omni_processed.csv')
PARQUET_PATH = os.path.join(BASE_DIR, 'omni_processed.parquet')


def main():
    if not os.path.exists(CSV_PATH):
        sys.exit(f'CSV not found: {CSV_PATH}')

    t0 = time.time()
    print(f'Reading {CSV_PATH} ...')
    df = pd.read_csv(CSV_PATH, parse_dates=['datetime'])
    # Same normalization api.py applies after loading, so Parquet and CSV
    # paths produce byte-identical frames.
    df = df.sort_values('datetime').reset_index(drop=True)
    print(f'  {len(df):,} rows x {len(df.columns)} columns in {time.time() - t0:.1f}s')

    t1 = time.time()
    df.to_parquet(PARQUET_PATH, engine='pyarrow', compression='snappy', index=False)
    csv_mb = os.path.getsize(CSV_PATH) / 1e6
    pq_mb = os.path.getsize(PARQUET_PATH) / 1e6
    print(f'Wrote {PARQUET_PATH} in {time.time() - t1:.1f}s')
    print(f'  {csv_mb:.1f} MB CSV -> {pq_mb:.1f} MB Parquet ({pq_mb / csv_mb:.0%})')

    t2 = time.time()
    pd.read_parquet(PARQUET_PATH)
    print(f'Readback check: {time.time() - t2:.1f}s')


if __name__ == '__main__':
    main()

"""quotes_clean.csv -> 로컬 PostgreSQL 적재.

사전 준비: pip install psycopg2-binary
           DB 'crawling' 생성 및 schema.sql 실행
접속 정보는 환경변수로 덮어쓸 수 있다 (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE).
기본은 --dry-run 이며, 실제 적재는 --commit 을 붙여야 한다.
"""
import csv
import os
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

CSV_PATH = Path(__file__).parent / "quotes_clean.csv"
CONN = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=os.getenv("PGPORT", "5432"),
    user=os.getenv("PGUSER", "postgres"),
    password=os.getenv("PGPASSWORD", ""),
    dbname=os.getenv("PGDATABASE", "crawling"),
)


def main(commit):
    with open(CSV_PATH, encoding="utf-8", newline="") as f:
        rows = [(r["text"], r["author"], [t for t in r["tags"].split(",") if t])
                for r in csv.DictReader(f)]
    print(f"읽은 행: {len(rows)}")

    conn = psycopg2.connect(**CONN)
    try:
        with conn.cursor() as cur:
            execute_values(
                cur,
                "INSERT INTO quotes (text, author, tags) VALUES %s "
                "ON CONFLICT (text, author) DO NOTHING",
                rows,
            )
            print(f"신규 삽입: {cur.rowcount}건 (중복은 건너뜀)")
            cur.execute("SELECT count(*) FROM quotes")
            print(f"테이블 총 행 수: {cur.fetchone()[0]}")
        if commit:
            conn.commit()
            print("COMMIT 완료")
        else:
            conn.rollback()
            print("dry-run: ROLLBACK (적재하려면 --commit)")
    finally:
        conn.close()


if __name__ == "__main__":
    main("--commit" in sys.argv)

"""한국부동산원 청약홈 분양정보 조회 서비스 -> PostgreSQL 적재 스크립트.

공공데이터포털(data.go.kr)의 'ApplyhomeInfoDetailSvc' API를 호출하여
각 엔드포인트별 테이블에 upsert 한다.

사전 준비
    pip install -r requirements.txt
    .env 에 SERVICE_KEY, DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD 설정

실행
    python applyhome_to_db.py                 # 전체 엔드포인트
    python applyhome_to_db.py apt_detail      # 특정 엔드포인트만
"""
import json
import os
import sys
import time
from urllib.parse import unquote

import psycopg2
import requests
from dotenv import load_dotenv
from psycopg2 import sql

BASE_URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1"

# 테이블명 -> (엔드포인트, 기본키 컬럼들)
ENDPOINTS = {
    "apt_detail": ("getAPTLttotPblancDetail", ["HOUSE_MANAGE_NO", "PBLANC_NO"]),
    "apt_model": ("getAPTLttotPblancMdl", ["HOUSE_MANAGE_NO", "PBLANC_NO", "MODEL_NO"]),
    "urbty_detail": ("getUrbtyOfctlLttotPblancDetail", ["HOUSE_MANAGE_NO", "PBLANC_NO"]),
    "urbty_model": ("getUrbtyOfctlLttotPblancMdl", ["HOUSE_MANAGE_NO", "PBLANC_NO", "MODEL_NO"]),
    "remndr_detail": ("getRemndrLttotPblancDetail", ["HOUSE_MANAGE_NO", "PBLANC_NO"]),
    "remndr_model": ("getRemndrLttotPblancMdl", ["HOUSE_MANAGE_NO", "PBLANC_NO", "MODEL_NO"]),
    "optional_detail": ("getOPTLttotPblancDetail", ["HOUSE_MANAGE_NO", "PBLANC_NO"]),
    "optional_model": ("getOPTLttotPblancMdl", ["HOUSE_MANAGE_NO", "PBLANC_NO", "MODEL_NO"]),
}

PER_PAGE = 100
TIMEOUT = 30
RETRIES = 3
BATCH = 500


def fetch_page(session, endpoint, key, page):
    params = {"page": page, "perPage": PER_PAGE, "returnType": "JSON", "serviceKey": key}
    last_err = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = session.get(f"{BASE_URL}/{endpoint}", params=params, timeout=TIMEOUT)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            last_err = e
            time.sleep(2 * attempt)
    raise RuntimeError(f"{endpoint} page {page} 요청 실패: {last_err}")


def fetch_all(session, endpoint, key):
    page = 1
    while True:
        payload = fetch_page(session, endpoint, key, page)
        rows = payload.get("data") or []
        if not rows:
            break
        yield from rows
        if page * PER_PAGE >= payload.get("totalCount", 0):
            break
        page += 1


def ensure_table(cur, table, pk_cols, columns):
    """테이블이 없으면 생성하고, 응답에 새 필드가 있으면 컬럼을 추가한다."""
    t = sql.Identifier(table)
    cols = list(dict.fromkeys(pk_cols + list(columns)))
    col_defs = sql.SQL(", ").join(sql.SQL("{} TEXT").format(sql.Identifier(c)) for c in cols)
    pk = sql.SQL(", ").join(map(sql.Identifier, pk_cols))
    cur.execute(
        sql.SQL(
            "CREATE TABLE IF NOT EXISTS {t} ({defs}, "
            "collected_at TIMESTAMP DEFAULT now(), PRIMARY KEY ({pk}))"
        ).format(t=t, defs=col_defs, pk=pk)
    )
    for c in cols:
        cur.execute(
            sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS {} TEXT").format(t, sql.Identifier(c))
        )


def normalize(row, pk_cols):
    out = {}
    for k, v in row.items():
        if v is None:
            out[k] = None
        elif isinstance(v, (dict, list)):
            out[k] = json.dumps(v, ensure_ascii=False)
        else:
            out[k] = str(v)
    for c in pk_cols:  # PK 는 NULL 불가
        if out.get(c) is None:
            out[c] = ""
    return out


def flush(cur, table, pk_cols, cols, batch):
    update_cols = [c for c in cols if c not in pk_cols]
    q = sql.SQL("INSERT INTO {t} ({cols}) VALUES ({ph}) ON CONFLICT ({pk}) DO ").format(
        t=sql.Identifier(table),
        cols=sql.SQL(", ").join(map(sql.Identifier, cols)),
        ph=sql.SQL(", ").join(sql.Placeholder() * len(cols)),
        pk=sql.SQL(", ").join(map(sql.Identifier, pk_cols)),
    )
    if update_cols:
        sets = [sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c)) for c in update_cols]
        sets.append(sql.SQL("collected_at = now()"))
        q += sql.SQL("UPDATE SET ") + sql.SQL(", ").join(sets)
    else:
        q += sql.SQL("NOTHING")
    cur.executemany(q, [[r.get(c) for c in cols] for r in batch])


def upsert(conn, table, pk_cols, rows):
    """같은 컬럼 구성을 가진 행끼리 묶어 배치 upsert 한다."""
    count = 0
    with conn.cursor() as cur:
        known = set()
        batch, batch_cols = [], None
        for raw in rows:
            row = normalize(raw, pk_cols)
            cols = tuple(row.keys())
            if not set(cols) <= known:
                if batch:
                    flush(cur, table, pk_cols, list(batch_cols), batch)
                    batch = []
                ensure_table(cur, table, pk_cols, cols)
                known |= set(cols) | set(pk_cols)
            if batch and (cols != batch_cols or len(batch) >= BATCH):
                flush(cur, table, pk_cols, list(batch_cols), batch)
                batch = []
            batch_cols = cols
            batch.append(row)
            count += 1
        if batch:
            flush(cur, table, pk_cols, list(batch_cols), batch)
    conn.commit()
    return count


def ensure_database(db, dbname):
    """대상 DB가 없으면 기본 'postgres' DB에 접속해 생성한다."""
    admin = psycopg2.connect(dbname="postgres", **db)
    admin.autocommit = True  # CREATE DATABASE 는 트랜잭션 안에서 실행 불가
    with admin.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
        if not cur.fetchone():
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
            print(f"[DB] '{dbname}' 데이터베이스 생성")
    admin.close()


def main():
    load_dotenv()
    key = os.getenv("SERVICE_KEY") or os.getenv("DATA_KEY")
    if not key:
        sys.exit("SERVICE_KEY(또는 DATA_KEY)가 .env 에 설정되어 있지 않습니다.")
    key = unquote(key)  # Encoding 키를 넣어도 이중 인코딩되지 않도록

    targets = sys.argv[1:] or list(ENDPOINTS)
    unknown = [t for t in targets if t not in ENDPOINTS]
    if unknown:
        sys.exit(f"알 수 없는 대상: {unknown}. 사용 가능: {list(ENDPOINTS)}")

    db = dict(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    dbname = os.getenv("DB_NAME", "budongsan")
    ensure_database(db, dbname)
    conn = psycopg2.connect(dbname=dbname, **db)
    with requests.Session() as session:
        for table in targets:
            endpoint, pk_cols = ENDPOINTS[table]
            try:
                n = upsert(conn, table, pk_cols, fetch_all(session, endpoint, key))
                print(f"[OK] {table}: {n}건 저장")
            except Exception as e:  # 한 엔드포인트 실패가 전체를 막지 않도록
                conn.rollback()
                print(f"[FAIL] {table}: {e}")
    conn.close()


if __name__ == "__main__":
    main()

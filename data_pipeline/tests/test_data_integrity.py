"""budongsan DB 데이터 무결성 테스트.

실행:  python -m pytest tests -v
       RUN_API_TESTS=1 python -m pytest tests -v   # API 건수 대조 테스트 포함 (네트워크 필요)

검증 범위
    1. 스키마 제약  : 모든 테이블에 기본키, 필수 컬럼 존재
    2. 참조 무결성  : 공고(detail) <-> 주택형(model) 고아 행 없음 (DB에 FK가 없으므로 테스트로 보장)
    3. 값 유효성    : 날짜 형식/선후관계, 면적·분양가 > 0, 지역명 유효
    4. 정합성       : 공고 총 공급세대수 = 주택형별 공급세대수 합
    5. 파생 테이블  : apt_price_clean / jeju_vs_national 이 원본과 일치
    6. (선택) 원천  : DB 적재 건수 = API totalCount
"""
import os
import sys
from pathlib import Path

import psycopg2
import pytest
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import applyhome_to_db as pipeline  # noqa: E402

load_dotenv(ROOT / ".env")

SIDO = {"서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
        "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"}
DETAIL_TABLES = [t for t in pipeline.ENDPOINTS if t.endswith("_detail")]
MODEL_TABLES = [t for t in pipeline.ENDPOINTS if t.endswith("_model")]
ALL_TABLES = list(pipeline.ENDPOINTS)
KEY = '"HOUSE_MANAGE_NO", "PBLANC_NO"'
TOTAL_SUPPLY_MISMATCH_MAX = 0.05  # 현재 약 2.5% (75/2966). 5% 초과 시 적재 이상으로 본다.


@pytest.fixture(scope="module")
def cur():
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"), port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "budongsan"), user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    conn.set_session(readonly=True)
    with conn.cursor() as c:
        yield c
    conn.close()


def scalar(cur, sql, *args):
    cur.execute(sql, args or None)  # 인자가 없으면 SQL 속 % 를 placeholder 로 해석하지 않도록 None
    return cur.fetchone()[0]


# ───────── 1. 스키마 제약 ─────────
@pytest.mark.parametrize("table", ALL_TABLES + ["apt_price_clean"])
def test_table_has_primary_key(cur, table):
    n = scalar(cur, """SELECT COUNT(*) FROM information_schema.table_constraints
                       WHERE table_name = %s AND constraint_type = 'PRIMARY KEY'""", table)
    assert n == 1, f"{table}: 기본키 없음"


@pytest.mark.parametrize("table", ALL_TABLES)
def test_table_not_empty(cur, table):
    assert scalar(cur, f'SELECT COUNT(*) FROM "{table}"') > 0


@pytest.mark.parametrize("table", ALL_TABLES)
def test_key_columns_not_blank(cur, table):
    _, pk = pipeline.ENDPOINTS[table]
    cond = " OR ".join(f'COALESCE("{c}", \'\') = \'\'' for c in pk)
    assert scalar(cur, f'SELECT COUNT(*) FROM "{table}" WHERE {cond}') == 0


# ───────── 2. 참조 무결성 ─────────
@pytest.mark.parametrize("prefix", ["apt", "urbty", "remndr", "optional"])
def test_no_orphan_models(cur, prefix):
    n = scalar(cur, f"""SELECT COUNT(*) FROM {prefix}_model m
                        WHERE NOT EXISTS (SELECT 1 FROM {prefix}_detail d
                          WHERE d."HOUSE_MANAGE_NO" = m."HOUSE_MANAGE_NO" AND d."PBLANC_NO" = m."PBLANC_NO")""")
    assert n == 0, f"{prefix}_model 에 공고가 없는 주택형 {n}건"


@pytest.mark.parametrize("prefix", ["apt", "urbty", "remndr", "optional"])
def test_every_notice_has_model(cur, prefix):
    n = scalar(cur, f"""SELECT COUNT(*) FROM {prefix}_detail d
                        WHERE NOT EXISTS (SELECT 1 FROM {prefix}_model m
                          WHERE d."HOUSE_MANAGE_NO" = m."HOUSE_MANAGE_NO" AND d."PBLANC_NO" = m."PBLANC_NO")""")
    assert n == 0, f"{prefix}_detail 에 주택형이 없는 공고 {n}건"


def test_house_manage_no_unique_per_notice(cur):
    """현재 데이터에서 HOUSE_MANAGE_NO 와 PBLANC_NO 는 1:1. 깨지면 기본키 설계를 재검토해야 한다."""
    n = scalar(cur, 'SELECT COUNT(*) FROM (SELECT "HOUSE_MANAGE_NO" FROM apt_detail '
                    'GROUP BY 1 HAVING COUNT(*) > 1) x')
    assert n == 0


# ───────── 3. 값 유효성 ─────────
@pytest.mark.parametrize("col", ["RCRIT_PBLANC_DE", "RCEPT_BGNDE", "RCEPT_ENDDE",
                                 "PRZWNER_PRESNATN_DE", "CNTRCT_CNCLS_BGNDE", "CNTRCT_CNCLS_ENDDE"])
def test_apt_date_format(cur, col):
    n = scalar(cur, rf"""SELECT COUNT(*) FROM apt_detail
                         WHERE NULLIF("{col}", '') IS NOT NULL AND "{col}" !~ '^\d{{4}}-\d{{2}}-\d{{2}}$'""")
    assert n == 0, f"{col}: 날짜 형식(YYYY-MM-DD) 위반 {n}건"


def test_receipt_period_order(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_detail
                       WHERE NULLIF("RCEPT_BGNDE", '') > NULLIF("RCEPT_ENDDE", '')""")
    assert n == 0, "접수 시작일이 종료일보다 늦은 공고"


def test_notice_date_not_after_receipt_start(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_detail
                       WHERE NULLIF("RCRIT_PBLANC_DE", '') > NULLIF("RCEPT_BGNDE", '')""")
    assert n == 0, "공고일이 접수 시작일보다 늦은 공고"


def test_notice_date_not_in_future(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_detail
                       WHERE NULLIF("RCRIT_PBLANC_DE", '')::date > CURRENT_DATE""")
    assert n == 0


def test_region_valid(cur):
    cur.execute('SELECT DISTINCT "SUBSCRPT_AREA_CODE_NM" FROM apt_detail')
    found = {r[0] for r in cur.fetchall()}
    assert found <= SIDO, f"알 수 없는 지역명: {found - SIDO}"


def test_apt_model_numbers_positive(cur):
    for col in ("SUPLY_AR", "LTTOT_TOP_AMOUNT"):
        n = scalar(cur, f"""SELECT COUNT(*) FROM apt_model
                            WHERE COALESCE(NULLIF("{col}", '')::numeric, 0) <= 0""")
        assert n == 0, f"apt_model.{col} <= 0 인 행 {n}건"


def test_apt_model_household_counts_non_negative(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_model
                       WHERE NULLIF("SUPLY_HSHLDCO", '')::int < 0 OR NULLIF("SPSPLY_HSHLDCO", '')::int < 0""")
    assert n == 0


def test_apt_total_supply_positive(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_detail
                       WHERE COALESCE(NULLIF("TOT_SUPLY_HSHLDCO", '')::int, 0) <= 0""")
    assert n == 0


# ───────── 4. 정합성 ─────────
def test_total_supply_matches_model_sum(cur):
    cur.execute("""
        SELECT COUNT(*), COUNT(*) FILTER (WHERE d."TOT_SUPLY_HSHLDCO"::int <> s.total)
        FROM apt_detail d JOIN (
            SELECT "HOUSE_MANAGE_NO" h, "PBLANC_NO" p,
                   SUM(COALESCE(NULLIF("SUPLY_HSHLDCO", '')::int, 0)
                     + COALESCE(NULLIF("SPSPLY_HSHLDCO", '')::int, 0)) total
            FROM apt_model GROUP BY 1, 2) s
          ON s.h = d."HOUSE_MANAGE_NO" AND s.p = d."PBLANC_NO" """)
    total, bad = cur.fetchone()
    assert bad / total <= TOTAL_SUPPLY_MISMATCH_MAX, f"총 공급세대수 불일치 {bad}/{total}건"


# ───────── 5. 파생 테이블 ─────────
def test_clean_keys_exist_in_raw(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_price_clean c
                       WHERE NOT EXISTS (SELECT 1 FROM apt_model m
                         WHERE m."HOUSE_MANAGE_NO" = c.house_manage_no AND m."PBLANC_NO" = c.pblanc_no
                           AND m."MODEL_NO" = c.model_no)""")
    assert n == 0


def test_clean_excludes_rentals_and_reannouncements(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_price_clean c
                       JOIN apt_detail d ON d."HOUSE_MANAGE_NO" = c.house_manage_no AND d."PBLANC_NO" = c.pblanc_no
                       WHERE d."RENT_SECD_NM" <> '분양주택' OR d."HOUSE_NM" LIKE '%추가입주자%'""")
    assert n == 0


def test_clean_values_in_range(cur):
    cur.execute("""SELECT MIN(price_per_pyeong), MAX(price_per_pyeong), MIN(supply_area_m2), MIN(top_price_manwon)
                    FROM apt_price_clean""")
    lo, hi, area_min, price_min = cur.fetchone()
    assert lo >= 300 and hi <= 20000, f"평당가 범위 이탈: {lo}~{hi}"
    assert area_min > 0 and price_min > 0


def test_clean_ppp_formula(cur):
    n = scalar(cur, """SELECT COUNT(*) FROM apt_price_clean
                       WHERE ABS(price_per_pyeong - top_price_manwon / (supply_area_m2 / 3.3058)) > 0.01""")
    assert n == 0


def test_clean_not_larger_than_raw(cur):
    assert scalar(cur, "SELECT COUNT(*) FROM apt_price_clean") <= scalar(cur, "SELECT COUNT(*) FROM apt_model")


def test_summary_notice_counts_match_raw(cur):
    cur.execute("""SELECT area, SUM(notices) FROM jeju_vs_national
                   WHERE pblanc_year IS NOT NULL AND area IN ('제주', '전국') GROUP BY area""")
    got = dict(cur.fetchall())
    assert got["전국"] == scalar(cur, "SELECT COUNT(*) FROM apt_detail")
    assert got["제주"] == scalar(cur, """SELECT COUNT(*) FROM apt_detail
                                         WHERE "SUBSCRPT_AREA_CODE_NM" = '제주'""")


# ───────── 6. (선택) 원천 API 와 건수 대조 ─────────
@pytest.mark.skipif(not os.getenv("RUN_API_TESTS"), reason="RUN_API_TESTS=1 일 때만 실행")
@pytest.mark.parametrize("table", ALL_TABLES)
def test_row_count_matches_api(cur, table):
    import requests
    from urllib.parse import unquote
    key = unquote(os.getenv("SERVICE_KEY") or os.getenv("DATA_KEY"))
    endpoint, _ = pipeline.ENDPOINTS[table]
    r = requests.get(f"{pipeline.BASE_URL}/{endpoint}",
                     params={"page": 1, "perPage": 1, "returnType": "JSON", "serviceKey": key}, timeout=30)
    r.raise_for_status()
    api_total = r.json()["totalCount"]
    db_total = scalar(cur, f'SELECT COUNT(*) FROM "{table}"')
    assert db_total == api_total, f"{table}: DB {db_total} != API {api_total}"

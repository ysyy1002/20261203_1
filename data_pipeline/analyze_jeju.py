"""적재된 청약홈 APT 분양정보를 정제하여 DB에 다시 저장하고,
제주도와 전국 평균의 공고수 / 공급 평당 분양가를 비교한다.

선행: python applyhome_to_db.py (apt_detail, apt_model 적재)
실행: python analyze_jeju.py

생성 테이블
    apt_price_clean   주택형 단위 정제 데이터 (지역, 공고일, 공급면적, 분양가, 평당 분양가)
    jeju_vs_national  연도별 제주 vs 전국 비교 (공고수, 공급세대수, 평당 분양가)

정제 기준
    - apt_model(주택형)과 apt_detail(공고)을 HOUSE_MANAGE_NO + PBLANC_NO 로 조인
    - 분양주택만 사용 (임대·분양전환임대 제외), '추가입주자' 재공고 제외
    - 숫자형 변환 후 공급면적(SUPLY_AR) <= 0, 최고분양가(LTTOT_TOP_AMOUNT) <= 0 행 제외
    - 평당 분양가 = 최고분양가(만원) / (공급면적(㎡) / 3.3058)
    - 평당 분양가가 PPP_MIN ~ PPP_MAX(만원/평) 밖이면 입력 오류로 보고 제외
    - 평균은 공급세대수(일반+특별) 가중 평균: 총 분양가 합 / 총 공급 평수 합
"""
import os

import psycopg2
from dotenv import load_dotenv

PPP_MIN = 300      # 만원/평
PPP_MAX = 20000    # 만원/평
PYEONG = 3.3058    # 1평 = 3.3058㎡
REGION = "제주"

CLEAN_SQL = f"""
DROP TABLE IF EXISTS apt_price_clean;
CREATE TABLE apt_price_clean AS
SELECT
    d."HOUSE_MANAGE_NO"                                   AS house_manage_no,
    d."PBLANC_NO"                                         AS pblanc_no,
    d."HOUSE_NM"                                          AS house_nm,
    d."SUBSCRPT_AREA_CODE_NM"                             AS region,
    d."RCRIT_PBLANC_DE"::date                             AS pblanc_date,
    EXTRACT(YEAR FROM d."RCRIT_PBLANC_DE"::date)::int     AS pblanc_year,
    m."MODEL_NO"                                          AS model_no,
    m."HOUSE_TY"                                          AS house_ty,
    m."SUPLY_AR"::numeric                                 AS supply_area_m2,
    (m."SUPLY_AR"::numeric / {PYEONG})                    AS supply_area_pyeong,
    m."LTTOT_TOP_AMOUNT"::numeric                         AS top_price_manwon,
    (COALESCE(NULLIF(m."SUPLY_HSHLDCO", '')::int, 0)
     + COALESCE(NULLIF(m."SPSPLY_HSHLDCO", '')::int, 0))  AS supply_hshldco,
    m."LTTOT_TOP_AMOUNT"::numeric
        / (m."SUPLY_AR"::numeric / {PYEONG})              AS price_per_pyeong
FROM apt_model m
JOIN apt_detail d
  ON d."HOUSE_MANAGE_NO" = m."HOUSE_MANAGE_NO"
 AND d."PBLANC_NO"      = m."PBLANC_NO"
WHERE d."RENT_SECD_NM" = '분양주택'            -- 임대(분양전환 포함)는 분양가가 아닌 보증금이므로 제외
  AND d."HOUSE_NM" NOT LIKE '%추가입주자%'      -- 본청약 공고와 중복되며 입력 오류가 있어 제외
  AND NULLIF(m."SUPLY_AR", '')::numeric > 0
  AND NULLIF(m."LTTOT_TOP_AMOUNT", '')::numeric > 0
  AND NULLIF(d."RCRIT_PBLANC_DE", '') IS NOT NULL
  AND NULLIF(d."SUBSCRPT_AREA_CODE_NM", '') IS NOT NULL
  AND m."LTTOT_TOP_AMOUNT"::numeric / (m."SUPLY_AR"::numeric / {PYEONG})
      BETWEEN {PPP_MIN} AND {PPP_MAX};

ALTER TABLE apt_price_clean ADD PRIMARY KEY (house_manage_no, pblanc_no, model_no);
CREATE INDEX ON apt_price_clean (region, pblanc_year);
"""

# 공고수는 apt_detail 기준(가격 정제에서 빠진 공고도 포함), 평당가는 정제 데이터 기준.
SUMMARY_SQL = f"""
DROP TABLE IF EXISTS jeju_vs_national;
CREATE TABLE jeju_vs_national AS
WITH notices AS (
    SELECT "SUBSCRPT_AREA_CODE_NM" AS region,
           EXTRACT(YEAR FROM "RCRIT_PBLANC_DE"::date)::int AS yr,
           COUNT(*) AS notices
    FROM apt_detail
    WHERE NULLIF("RCRIT_PBLANC_DE", '') IS NOT NULL
    GROUP BY 1, 2
),
prices AS (
    SELECT region, pblanc_year AS yr,
           SUM(supply_hshldco)                                  AS supply_hshldco,
           SUM(top_price_manwon * supply_hshldco)
             / NULLIF(SUM(supply_area_pyeong * supply_hshldco), 0) AS ppp_weighted,
           AVG(price_per_pyeong)                                AS ppp_simple
    FROM apt_price_clean
    GROUP BY 1, 2
),
joined AS (
    SELECT n.region, n.yr, n.notices, p.supply_hshldco, p.ppp_weighted, p.ppp_simple
    FROM notices n LEFT JOIN prices p USING (region, yr)
),
grouped AS (
    -- 제주
    SELECT yr, '{REGION}' AS area, SUM(notices) AS notices,
           SUM(supply_hshldco) AS supply_hshldco,
           SUM(ppp_weighted * supply_hshldco) / NULLIF(SUM(supply_hshldco), 0) AS ppp_weighted
    FROM joined WHERE region = '{REGION}' GROUP BY yr
    UNION ALL
    -- 전국 (제주 포함 전체 지역 합산)
    SELECT yr, '전국', SUM(notices), SUM(supply_hshldco),
           SUM(ppp_weighted * supply_hshldco) / NULLIF(SUM(supply_hshldco), 0)
    FROM joined GROUP BY yr
    UNION ALL
    -- 전국 시도 평균: 시도별 공고수·평당가의 단순 평균 (지역 규모 영향 제거)
    SELECT yr, '전국 시도평균', AVG(notices), AVG(supply_hshldco), AVG(ppp_weighted)
    FROM joined GROUP BY yr
)
SELECT yr AS pblanc_year, area,
       ROUND(notices::numeric, 1)        AS notices,
       ROUND(supply_hshldco::numeric, 0) AS supply_hshldco,
       ROUND(ppp_weighted::numeric, 0)   AS price_per_pyeong_manwon
FROM grouped;

-- 전체 기간
INSERT INTO jeju_vs_national
SELECT NULL, area, ROUND(SUM(notices)::numeric, 1), ROUND(SUM(supply_hshldco)::numeric, 0),
       ROUND((SUM(price_per_pyeong_manwon * supply_hshldco)
              / NULLIF(SUM(supply_hshldco), 0))::numeric, 0)
FROM jeju_vs_national
WHERE area <> '전국 시도평균'
GROUP BY area;
"""

REPORT_SQL = """
SELECT COALESCE(pblanc_year::text, '전체') AS yr,
       MAX(CASE WHEN area = '제주' THEN notices END)                  AS jeju_notices,
       MAX(CASE WHEN area = '전국' THEN notices END)                  AS nat_notices,
       MAX(CASE WHEN area = '전국 시도평균' THEN notices END)         AS nat_avg_notices,
       MAX(CASE WHEN area = '제주' THEN price_per_pyeong_manwon END)  AS jeju_ppp,
       MAX(CASE WHEN area = '전국' THEN price_per_pyeong_manwon END)  AS nat_ppp,
       MAX(CASE WHEN area = '전국 시도평균' THEN price_per_pyeong_manwon END) AS nat_avg_ppp
FROM jeju_vs_national
GROUP BY pblanc_year
ORDER BY pblanc_year NULLS LAST;
"""


def main():
    load_dotenv()
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "budongsan"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    with conn, conn.cursor() as cur:
        cur.execute(CLEAN_SQL)
        cur.execute("SELECT COUNT(*) FROM apt_price_clean")
        n_clean = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM apt_model")
        n_raw = cur.fetchone()[0]
        print(f"[정제] apt_price_clean: {n_clean}건 (원본 {n_raw}건, 제외 {n_raw - n_clean}건)")

        cur.execute(SUMMARY_SQL)
        cur.execute(REPORT_SQL)
        rows = cur.fetchall()

    print("\n[제주 vs 전국]  공고수 / 평당 분양가(만원, 공급세대 가중평균)")
    print(f"{'연도':>4} | {'제주공고':>7} {'전국공고':>8} {'시도평균공고':>11} | "
          f"{'제주평당가':>9} {'전국평당가':>9} {'시도평균평당가':>12} | 제주/전국")
    for yr, jn, nn, an, jp, np_, ap in rows:
        ratio = f"{float(jp) / float(np_):.2f}배" if jp and np_ else "-"
        f = lambda v: "-" if v is None else f"{float(v):,.0f}"
        print(f"{yr:>4} | {f(jn):>7} {f(nn):>8} {f(an):>11} | "
              f"{f(jp):>9} {f(np_):>9} {f(ap):>12} | {ratio}")
    conn.close()


if __name__ == "__main__":
    main()

"""공고별 평균 분양가 최고/최저 3건 + 제주 vs 전국 평균 비교 시각화.

선행: applyhome_to_db.py, analyze_jeju.py 실행 (apt_price_clean 테이블 필요)
실행: python visualize_jeju.py   ->  jeju_vs_national.png 생성

공고별 평균 분양가 = 해당 공고 주택형들의 평당 분양가(만원/평)를 공급세대수로 가중 평균
(공급세대수 합이 0이면 단순 평균). 세대당 평균 분양가(만원)도 함께 출력한다.
"""
import os

import matplotlib.pyplot as plt
import psycopg2
from dotenv import load_dotenv

REGION = "제주"
OUT = "jeju_vs_national.png"

# 검증된 기본 팔레트(라이트): 슬롯1 파랑 = 제주, 슬롯2 주황 = 전국
C_JEJU, C_NAT = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.family": "Malgun Gothic",
    "axes.unicode_minus": False,
    "axes.edgecolor": GRID,
    "text.color": INK,
    "axes.labelcolor": INK2,
    "xtick.color": INK2,
    "ytick.color": INK,
})

NOTICE_SQL = """
SELECT house_nm, region, pblanc_date,
       COALESCE(SUM(top_price_manwon * supply_hshldco)
                  / NULLIF(SUM(supply_area_pyeong * supply_hshldco), 0),
                AVG(price_per_pyeong))                          AS ppp,
       COALESCE(SUM(top_price_manwon * supply_hshldco) / NULLIF(SUM(supply_hshldco), 0),
                AVG(top_price_manwon))                          AS avg_price
FROM apt_price_clean
{where}
GROUP BY house_manage_no, pblanc_no, house_nm, region, pblanc_date
"""

YEARLY_SQL = """
SELECT pblanc_year,
       SUM(top_price_manwon * supply_hshldco) FILTER (WHERE region = %(r)s)
         / NULLIF(SUM(supply_area_pyeong * supply_hshldco) FILTER (WHERE region = %(r)s), 0),
       SUM(top_price_manwon * supply_hshldco) / NULLIF(SUM(supply_area_pyeong * supply_hshldco), 0)
FROM apt_price_clean GROUP BY 1 ORDER BY 1
"""

TOTAL_SQL = """
SELECT SUM(top_price_manwon * supply_hshldco) / NULLIF(SUM(supply_area_pyeong * supply_hshldco), 0),
       SUM(top_price_manwon * supply_hshldco) / NULLIF(SUM(supply_hshldco), 0)
FROM apt_price_clean {where}
"""


def top_bottom(cur, where="", params=None, n=3):
    cur.execute(NOTICE_SQL.format(where=where), params)
    rows = [r for r in cur.fetchall() if r[3] is not None]
    rows.sort(key=lambda r: r[3], reverse=True)
    return rows[:n], rows[-n:]


def label(r):
    name = r[0] if len(r[0]) <= 16 else r[0][:15] + "…"
    return f"{name}\n{r[1]} · {r[2]:%Y-%m}"


def draw_ranking(ax, top, bottom, color, title):
    rows = top + bottom
    ys = list(range(len(rows) - 1, -1, -1))  # 위에서 아래로
    vals = [float(r[3]) for r in rows]
    ax.barh(ys, vals, color=color, height=0.62)
    for y, v, r in zip(ys, vals, rows):
        ax.text(v + max(vals) * 0.015, y, f"{v:,.0f}만원/평  (세대당 {float(r[4]) / 10000:.2f}억)",
                va="center", fontsize=8.5, color=INK)
    ax.set_yticks(ys)
    ax.set_yticklabels([label(r) for r in rows], fontsize=8.5)
    sep = len(bottom) - 0.5
    ax.axhline(sep, color=INK2, lw=0.8, ls=(0, (4, 3)))
    ax.text(0.99, sep + 0.08, "▲ 최고 3", transform=ax.get_yaxis_transform(), ha="right", va="bottom",
            fontsize=9, color=INK2)
    ax.text(0.99, sep - 0.08, "▼ 최저 3", transform=ax.get_yaxis_transform(), ha="right", va="top",
            fontsize=9, color=INK2)
    ax.set_xlim(0, max(vals) * 1.55)
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", color=INK)
    ax.set_xlabel("공고별 평균 평당 분양가 (만원/평)")
    ax.xaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)


def main():
    load_dotenv()
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"), port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "budongsan"), user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    with conn.cursor() as cur:
        nat_top, nat_bot = top_bottom(cur)
        jeju_top, jeju_bot = top_bottom(cur, "WHERE region = %s", (REGION,))
        cur.execute(TOTAL_SQL.format(where="WHERE region = %s"), (REGION,))
        jeju_ppp, jeju_hh = map(float, cur.fetchone())
        cur.execute(TOTAL_SQL.format(where=""))
        nat_ppp, nat_hh = map(float, cur.fetchone())
        cur.execute(YEARLY_SQL, {"r": REGION})
        yearly = cur.fetchall()
    conn.close()

    # ── 콘솔 출력 ──
    for title, top, bot in (("전국", nat_top, nat_bot), (REGION, jeju_top, jeju_bot)):
        print(f"\n[{title}] 공고별 평균 분양가")
        for tag, grp in (("최고", top), ("최저", bot)):
            for i, r in enumerate(grp, 1):
                print(f"  {tag}{i}: {r[0]} ({r[1]}, {r[2]}) "
                      f"평당 {float(r[3]):,.0f}만원 / 세대당 {float(r[4]):,.0f}만원")
    print(f"\n[평균 비교] 평당 분양가: 제주 {jeju_ppp:,.0f} vs 전국 {nat_ppp:,.0f} 만원 "
          f"({jeju_ppp / nat_ppp:.2f}배)")
    print(f"           세대당 분양가: 제주 {jeju_hh:,.0f} vs 전국 {nat_hh:,.0f} 만원 "
          f"({jeju_hh / nat_hh:.2f}배)")

    # ── 그래프 ──
    fig = plt.figure(figsize=(16, 10), facecolor="white")
    gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.55, left=0.12, right=0.97, top=0.9, bottom=0.08)
    ax1, ax2 = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    ax3, ax4 = fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[1, 1])
    fig.suptitle("청약홈 APT 분양가: 공고별 최고·최저 3건과 제주 vs 전국 평균",
                 x=0.03, ha="left", fontsize=15, fontweight="bold")

    draw_ranking(ax1, nat_top, nat_bot, C_NAT, "전국 공고별 평균 분양가")
    draw_ranking(ax2, jeju_top, jeju_bot, C_JEJU, f"{REGION} 공고별 평균 분양가")

    # 평균 비교 (막대 2개, 직접 라벨)
    bars = ax3.bar([REGION, "전국"], [jeju_ppp, nat_ppp], color=[C_JEJU, C_NAT], width=0.5)
    for b, v in zip(bars, (jeju_ppp, nat_ppp)):
        ax3.text(b.get_x() + b.get_width() / 2, v + nat_ppp * 0.02, f"{v:,.0f}만원/평",
                 ha="center", fontsize=11, fontweight="bold")
    ax3.text(0.5, 0.93, f"제주는 전국의 {jeju_ppp / nat_ppp:.2f}배", transform=ax3.transAxes,
             ha="center", fontsize=10, color=INK2)
    ax3.set_ylim(0, max(jeju_ppp, nat_ppp) * 1.2)
    ax3.set_title("평균 평당 분양가 (전체 기간, 공급세대 가중)", loc="left", fontsize=12, fontweight="bold")
    ax3.set_ylabel("만원/평")
    ax3.yaxis.grid(True, color=GRID, lw=0.8)
    ax3.set_axisbelow(True)

    # 연도별 추이 (선 2개, 끝점 직접 라벨 + 범례)
    yrs = [r[0] for r in yearly]
    j = [float(r[1]) if r[1] is not None else None for r in yearly]
    n = [float(r[2]) for r in yearly]
    ax4.plot(yrs, j, color=C_JEJU, lw=2, marker="o", ms=7, mec="white", mew=2, label=REGION)
    ax4.plot(yrs, n, color=C_NAT, lw=2, marker="o", ms=7, mec="white", mew=2, label="전국")
    for series, color, dy in ((j, C_JEJU, 1), (n, C_NAT, -1)):
        ax4.annotate(f"{series[-1]:,.0f}", (yrs[-1], series[-1]), xytext=(8, 0),
                     textcoords="offset points", va="center", fontsize=9.5, color=INK)
    ax4.set_xticks(yrs)
    ax4.set_xlim(yrs[0] - 0.3, yrs[-1] + 0.8)
    ax4.set_title("연도별 평균 평당 분양가 추이", loc="left", fontsize=12, fontweight="bold")
    ax4.set_ylabel("만원/평")
    ax4.yaxis.grid(True, color=GRID, lw=0.8)
    ax4.set_axisbelow(True)
    ax4.legend(frameon=False, loc="upper left")

    for ax in (ax3, ax4):
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    fig.text(0.03, 0.015, "분양가 = 주택형별 최고 분양가(LTTOT_TOP_AMOUNT) 기준, 공급면적 평당 환산, 공급세대수 가중 평균. 전국은 제주 포함.",
             fontsize=8.5, color=INK2)
    fig.savefig(OUT, dpi=150)
    print(f"\n[저장] {OUT}")


if __name__ == "__main__":
    main()

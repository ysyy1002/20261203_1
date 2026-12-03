"""DB 적재 전 CSV 검사 + 정제.

검사 항목
 1. 파일 인코딩 / BOM
 2. 헤더 일치 (text, author, tags)
 3. 행마다 컬럼 수 일치
 4. 빈 값(NULL) 여부
 5. 앞뒤 공백 / 연속 공백 / 개행·제어문자
 6. 필드 최대 길이 (스키마 길이 결정용)
 7. 파일 내부 중복 (text+author)
 8. 파일 간 중복 및 내용 불일치
 9. 태그 구분자 형식 통일 여부 (',' vs ', ')
10. 따옴표(“ ”) 감싸기 일관성

정제 결과: quotes_clean.csv (병합, 중복 제거, 태그 정규화, 감싼 따옴표 제거)
"""
import csv
import re
import sys
from collections import Counter
from pathlib import Path

DIR = Path(__file__).parent
FILES = ["quotes.csv", "quotes_js.csv", "quotes_scroll.csv"]
HEADER = ["text", "author", "tags"]
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

problems = 0


def report(ok, msg):
    global problems
    if not ok:
        problems += 1
    print(f"  [{'OK' if ok else '!!'}] {msg}")


def load(name):
    raw = (DIR / name).read_bytes()
    print(f"\n== {name} ==")
    report(True, f"BOM {'있음(utf-8-sig)' if raw.startswith(b'\xef\xbb\xbf') else '없음'}")
    try:
        txt = raw.decode("utf-8-sig")
        report(True, "UTF-8 디코딩 성공")
    except UnicodeDecodeError as e:
        report(False, f"UTF-8 디코딩 실패: {e}")
        return []
    rows = list(csv.reader(txt.splitlines(keepends=True)))
    report(rows[0] == HEADER, f"헤더 = {rows[0]}")
    body = rows[1:]
    report(True, f"데이터 행 수 {len(body)}")
    bad = [i for i, r in enumerate(body, 2) if len(r) != 3]
    report(not bad, f"컬럼 수 3 아님: {bad[:5]}")
    return [dict(zip(HEADER, r)) for r in body if len(r) == 3]


def inspect(name, rows):
    for col in HEADER:
        empty = sum(1 for r in rows if not r[col].strip())
        if col != "tags":  # 태그 없는 명언은 정상 가능
            report(empty == 0, f"{col} 빈 값 {empty}건")
        else:
            print(f"  [--] tags 빈 값 {empty}건 (허용)")
    ws = sum(1 for r in rows for c in HEADER if r[c] != r[c].strip() or "  " in r[c])
    report(ws == 0, f"앞뒤/연속 공백 {ws}건")
    ctl = sum(1 for r in rows for c in HEADER if CTRL.search(r[c]) or "\n" in r[c])
    report(ctl == 0, f"개행/제어문자 {ctl}건")
    for col in HEADER:
        print(f"  [--] {col} 최대 길이 {max((len(r[col]) for r in rows), default=0)}")
    keys = Counter((r["text"], r["author"]) for r in rows)
    dup = sum(v - 1 for v in keys.values() if v > 1)
    report(dup == 0, f"파일 내부 중복 {dup}건")
    seps = Counter("', '" if ", " in r["tags"] else "','" for r in rows if "," in r["tags"])
    report(len(seps) <= 1, f"태그 구분자 형식 {dict(seps)}")
    quoted = sum(1 for r in rows if r["text"].startswith("“") and r["text"].endswith("”"))
    report(quoted in (0, len(rows)), f"“ ” 감싸기 {quoted}/{len(rows)}건")


def clean_row(r):
    text = re.sub(r"\s+", " ", r["text"]).strip().strip("“”").strip()
    tags = sorted({t.strip() for t in r["tags"].split(",") if t.strip()})
    return {"text": text, "author": re.sub(r"\s+", " ", r["author"]).strip(), "tags": ",".join(tags)}


def main():
    data = {}
    for f in FILES:
        if not (DIR / f).exists():
            report(False, f"{f} 없음")
            continue
        data[f] = load(f)
        inspect(f, data[f])

    print("\n== 파일 간 비교 ==")
    base = {(clean_row(r)["text"], r["author"]): clean_row(r)
            for r in data.get("quotes.csv", [])}
    for f, rows in data.items():
        if f == "quotes.csv":
            continue
        other = {(clean_row(r)["text"], r["author"]): clean_row(r) for r in rows}
        report(base.keys() == other.keys(),
               f"quotes.csv 와 {f}: 공통 {len(base.keys() & other.keys())}, "
               f"한쪽에만 {len(base.keys() ^ other.keys())}")
        diff = [k for k in base.keys() & other.keys() if base[k] != other[k]]
        report(not diff, f"{f}: 같은 명언인데 내용(태그) 다름 {len(diff)}건 -> 정규화 후 비교")

    merged = {}
    for rows in data.values():
        for r in rows:
            c = clean_row(r)
            merged.setdefault((c["text"], c["author"]), c)
    out = DIR / "quotes_clean.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:  # DB 적재용은 BOM 없이
        w = csv.DictWriter(fh, fieldnames=HEADER)
        w.writeheader()
        w.writerows(merged.values())
    print(f"\n정제 완료: {len(merged)}건 -> {out.name} (UTF-8, BOM 없음)")
    print(f"경고 항목 수: {problems}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

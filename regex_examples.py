"""정규표현식(re) 예시 모음. 실행: python regex_examples.py"""
import re

# 1. search / match / fullmatch
print("== 1. search / match / fullmatch ==")
s = "주문번호: A-1024"
print(re.search(r"\d+", s).group())            # 1024 (어디든 첫 매칭)
print(re.match(r"주문", s) is not None)         # True (문자열 시작에서만)
print(re.fullmatch(r"[A-Z]-\d+", "A-1024"))     # 전체가 일치해야 함

# 2. findall / finditer
print("\n== 2. findall / finditer ==")
text = "가격: 1,200원, 3,500원, 10,000원"
print(re.findall(r"[\d,]+(?=원)", text))        # ['1,200', '3,500', '10,000']
for m in re.finditer(r"([\d,]+)원", text):
    print(m.group(1), m.span())

# 3. 그룹과 이름 있는 그룹
print("\n== 3. 그룹 ==")
m = re.search(r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})", "오늘은 2026-12-03")
print(m.group("year"), m.group("month"), m.group("day"), m.groupdict())

# 4. sub (치환)
print("\n== 4. sub ==")
print(re.sub(r"\s+", " ", "공백   이   많은\n문장"))
print(re.sub(r"(\d{3})-(\d{4})-(\d{4})", r"\1-****-\3", "010-1234-5678"))  # 마스킹
print(re.sub(r"\d+", lambda m: str(int(m.group()) * 2), "a1 b22 c333"))   # 함수 치환

# 5. split
print("\n== 5. split ==")
print(re.split(r"[,;\s]+", "a, b;c  d"))

# 6. 자주 쓰는 패턴 검증
print("\n== 6. 검증 패턴 ==")
PATTERNS = {
    "이메일": r"[\w.+-]+@[\w-]+(\.[\w-]+)+",
    "휴대폰": r"01[016789]-?\d{3,4}-?\d{4}",
    "URL": r"https?://[^\s/$.?#].[^\s]*",
    "날짜": r"\d{4}-\d{2}-\d{2}",
    "한글만": r"[가-힣]+",
}
samples = {
    "이메일": ["user@example.com", "bad@", "a.b+c@mail.co.kr"],
    "휴대폰": ["010-1234-5678", "01012345678", "02-123-4567"],
    "URL": ["https://quotes.toscrape.com/", "ftp://x.com", "http://a.b"],
    "날짜": ["2026-12-03", "2026/12/03"],
    "한글만": ["안녕하세요", "hello안녕"],
}
for name, pat in PATTERNS.items():
    for v in samples[name]:
        print(f"{name:5} {v:30} -> {bool(re.fullmatch(pat, v))}")

# 7. 탐욕 vs 비탐욕
print("\n== 7. greedy vs lazy ==")
html = "<b>굵게</b> 그리고 <b>또 굵게</b>"
print(re.findall(r"<b>.*</b>", html))    # 탐욕: 하나로 합쳐짐
print(re.findall(r"<b>.*?</b>", html))   # 비탐욕: 각각

# 8. 컴파일 + 플래그
print("\n== 8. compile / flags ==")
pat = re.compile(r"^error:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
log = "INFO: ok\nERROR: disk full\nerror: timeout"
print(pat.findall(log))

# 9. 크롤링 데이터에 적용 (quotes.toscrape.com 명언)
print("\n== 9. 명언 텍스트 정제 ==")
quote = "“It is our choices, Harry, that show what we truly are.”"
clean = re.sub(r"^[“”\"']+|[“”\"']+$", "", quote)        # 감싼 따옴표 제거
print(clean)
print(re.findall(r"\b[A-Z][a-z]+\b", clean))             # 대문자로 시작하는 단어
print(re.split(r"\s*,\s*", "change, deep-thoughts,thinking ,world"))  # 태그 분리

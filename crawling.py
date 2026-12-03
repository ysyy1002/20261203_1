"""
quotes.toscrape.com 크롤러
- 모든 페이지를 순회하며 명언(quote), 저자(author), 태그(tags)를 수집
- 결과를 CSV / JSON 파일로 저장
"""

import csv
import json
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://quotes.toscrape.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; study-crawler/1.0)"}


def parse_page(html):
    """한 페이지의 HTML에서 명언 목록과 다음 페이지 링크를 추출"""
    soup = BeautifulSoup(html, "html.parser")
    quotes = []

    for q in soup.select("div.quote"):
        quotes.append({
            "text": q.select_one("span.text").get_text(strip=True),
            "author": q.select_one("small.author").get_text(strip=True),
            "author_url": urljoin(BASE_URL, q.select_one("span a")["href"]),
            "tags": [t.get_text(strip=True) for t in q.select("div.tags a.tag")],
        })

    next_btn = soup.select_one("li.next a")
    next_url = urljoin(BASE_URL, next_btn["href"]) if next_btn else None
    return quotes, next_url


def crawl_all(delay=0.5):
    """첫 페이지부터 '다음' 버튼이 없을 때까지 모든 페이지 크롤링"""
    session = requests.Session()
    session.headers.update(HEADERS)

    url = BASE_URL
    all_quotes = []
    page = 1

    while url:
        print(f"[{page}페이지] {url}")
        res = session.get(url, timeout=10)
        res.raise_for_status()

        quotes, url = parse_page(res.text)
        all_quotes.extend(quotes)

        page += 1
        time.sleep(delay)  # 서버 부하 방지

    return all_quotes


def save_csv(quotes, filename="quotes.csv"):
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["text", "author", "author_url", "tags"])
        writer.writeheader()
        for q in quotes:
            writer.writerow({**q, "tags": ", ".join(q["tags"])})


def save_json(quotes, filename="quotes.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(quotes, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    data = crawl_all()
    print(f"\n총 {len(data)}개의 명언을 수집했습니다.")

    for q in data[:3]:
        print(f"- {q['text']} — {q['author']} {q['tags']}")

    save_csv(data)
    save_json(data)
    print("\nquotes.csv, quotes.json 파일로 저장 완료")


"""
Selenium 크롤링 예제 - quotes.toscrape.com

requests로는 가져올 수 없는 '자바스크립트로 그려지는 페이지'를
실제 브라우저(Chrome)를 띄워서 크롤링한다.

1) 로그인 페이지에서 아이디/비밀번호 입력 후 로그인
2) /js/ 페이지(자바스크립트 렌더링)에서 '다음' 버튼을 클릭하며 전체 수집
3) /scroll 페이지(무한 스크롤)에서 스크롤을 내리며 전체 수집

설치: pip install selenium
(Selenium 4.6 이상은 크롬 드라이버를 자동으로 내려받으므로 별도 설치 불필요)
"""

import csv
import time

from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE_URL = "https://quotes.toscrape.com"
HEADLESS = False  # True로 바꾸면 브라우저 창을 띄우지 않고 실행


def create_driver():
    """크롬 드라이버 생성"""
    options = Options()
    if HEADLESS:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1200,900")
    driver = webdriver.Chrome(options=options)
    driver.implicitly_wait(3)  # 요소를 찾을 때 최대 3초까지 기다림
    return driver


def login(driver, username="admin", password="1234"):
    """로그인 폼 자동 입력 (이 사이트는 아무 값이나 입력해도 로그인됨)"""
    driver.get(f"{BASE_URL}/login")

    driver.find_element(By.ID, "username").send_keys(username)
    pw = driver.find_element(By.ID, "password")
    pw.send_keys(password)
    pw.send_keys(Keys.ENTER)  # 엔터로 폼 제출

    # 로그인 성공 시 상단에 'Logout' 링크가 나타날 때까지 대기
    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.LINK_TEXT, "Logout"))
    )
    print(f"로그인 성공: {username}")


def extract_quotes(driver):
    """현재 화면에 보이는 명언 요소들에서 데이터 추출"""
    results = []
    for q in driver.find_elements(By.CSS_SELECTOR, "div.quote"):
        results.append({
            "text": q.find_element(By.CSS_SELECTOR, "span.text").text,
            "author": q.find_element(By.CSS_SELECTOR, "small.author").text,
            "tags": ", ".join(t.text for t in q.find_elements(By.CSS_SELECTOR, "a.tag")),
        })
    return results


def crawl_js_pages(driver):
    """자바스크립트로 렌더링되는 /js/ 페이지를 '다음' 버튼 클릭으로 순회"""
    driver.get(f"{BASE_URL}/js/")
    all_quotes = []
    page = 1

    while True:
        # 명언 요소가 화면에 그려질 때까지 대기
        WebDriverWait(driver, 10).until(
            EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div.quote"))
        )
        quotes = extract_quotes(driver)
        all_quotes.extend(quotes)
        print(f"[JS {page}페이지] {len(quotes)}개 수집")

        try:
            next_btn = driver.find_element(By.CSS_SELECTOR, "li.next a")
        except NoSuchElementException:
            break  # 다음 버튼이 없으면 마지막 페이지

        next_btn.click()
        page += 1
        time.sleep(0.5)

    return all_quotes


def crawl_infinite_scroll(driver, max_scrolls=20):
    """무한 스크롤 페이지: 더 이상 새 명언이 안 나올 때까지 스크롤"""
    driver.get(f"{BASE_URL}/scroll")
    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "div.quote"))
    )

    prev_count = 0
    for i in range(max_scrolls):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1.5)  # 새 데이터가 로딩될 시간

        count = len(driver.find_elements(By.CSS_SELECTOR, "div.quote"))
        print(f"[스크롤 {i + 1}회] 현재 {count}개")
        if count == prev_count:
            break  # 더 늘어나지 않으면 끝
        prev_count = count

    return extract_quotes(driver)


def save_csv(quotes, filename):
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["text", "author", "tags"])
        writer.writeheader()
        writer.writerows(quotes)
    print(f"{filename} 저장 완료 ({len(quotes)}개)")


if __name__ == "__main__":
    driver = create_driver()
    try:
        login(driver)

        js_quotes = crawl_js_pages(driver)
        save_csv(js_quotes, "quotes_js.csv")

        scroll_quotes = crawl_infinite_scroll(driver)
        save_csv(scroll_quotes, "quotes_scroll.csv")

        print("\n예시:")
        for q in js_quotes[:3]:
            print(f"- {q['text']} — {q['author']}")
    finally:
        driver.quit()  # 오류가 나도 브라우저는 반드시 종료
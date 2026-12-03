#sqlinjection.py

from q import q, conn

# 0. 회원 테이블 준비
q("DROP TABLE IF EXISTS member")
q("CREATE TABLE member (id text PRIMARY KEY, pw text, name text)")
q("INSERT INTO member VALUES ('kim', '1234', '김철수'), ('lee', 'abcd', '이영희'), ('admin', 'admin!@#', '관리자')")


# 1. 위험한 로그인 : 입력값을 SQL 문자열에 그대로 이어 붙임
def login_bad(id, pw):
    sql = f"SELECT name FROM member WHERE id = '{id}' AND pw = '{pw}'"
    # conn.execute("SELECT name FROM member WHERE id = %s AND pw = %s", (id,pw))
    print(sql)                      # 실제로 DB에 가는 SQL 확인
    q(sql)

login_bad("kim", "1234")
login_bad("admin' --", "아무거나")
login_bad("' OR '1'='1' --", "")
login_bad("' UNION SELECT pw FROM member --", "")

sql = f"SELECT name FROM member WHERE id = 'admin'"
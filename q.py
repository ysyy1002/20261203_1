#q.py

import psycopg

conn = psycopg.connect("host=localhost dbname=postgres user=postgres password=1111", autocommit=True)


def q(sql):
    try:
        cur = conn.execute(sql)
        if cur.description:                          # SELECT → 결과 출력
            print([c.name for c in cur.description])
            for row in cur.fetchall():
                print(row)
        else:                                        # INSERT, UPDATE, CREATE ... → 실행 결과
            print(cur.statusmessage)
    except Exception as e:
        conn.rollback()                              # 에러 난 트랜잭션 정리 → 다음 쿼리 정상 실행
        print("에러:", e)



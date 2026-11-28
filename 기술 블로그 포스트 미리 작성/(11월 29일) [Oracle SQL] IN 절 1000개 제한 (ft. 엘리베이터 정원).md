## 체크박스 1001개를 골랐더니

목록 화면에서 "전체 선택" 후 일괄 처리를 누르면 , 이런 에러가 날 때가 있다.

```
ORA-01795: maximum number of expressions in a list is 1000
```

Oracle 은 `IN ( ... )` 목록 안에 값을 **최대 1000개**까지만 받는다.
데이터가 적을 때는 몰랐다가 , 운영 데이터가 쌓이면 터지는 대표적인 에러다.

### 버전에 따라 다르다

직접 Docker 로 띄워서 값 1001개를 넣어 봤다.

| 버전 | 1001개 | 한도 |
|---|---|---|
| Oracle 21c (XE) | **ORA-01795** | 1,000 |
| Oracle 23ai / 26ai (Free 23.26) | 성공 | **65,535** |

최신 버전은 한도가 65,535 로 크게 늘었다.
65,536개를 넣으면 같은 에러가 `... is 65535` 로 나온다.

하지만 현업에서는 19c , 21c 처럼 **1000개 제한이 있는 버전**을 아직 많이 쓴다.
그리고 한도가 늘어도 , 값 수만 개를 SQL 에 직접 나열하는 건 아래에서 볼 단점이 그대로 남는다.

엘리베이터로 생각하면 쉽다.

- **IN 목록** : 정원이 1000명인 엘리베이터
- **1001명**이 한 번에 타려고 하면 출발을 안 한다
- 방법은 **나눠 태우기** , **다른 길로 가기** , **화물 엘리베이터 쓰기** 정도다

이번 글은 IN 절 1000개 제한을 피하는 방법들을 정리한다.

---

## 어디서 1000개가 넘어갈까

```java
// 화면에서 받은 ID 목록 (1500개)
List<Long> ids = request.getOrderIds();
orderMapper.findByIds(ids);
```

```xml
<select id="findByIds" resultType="Order">
  SELECT * FROM orders
  WHERE id IN
  <foreach collection="ids" item="id" open="(" separator="," close=")">
    #{id}
  </foreach>
</select>
```

MyBatis 가 만든 SQL 은 이렇게 된다.

```sql
SELECT * FROM orders WHERE id IN (?, ?, ?, ... , ?)  -- ? 가 1500개
```

자주 나오는 상황

- 목록 화면 **전체 선택** 후 일괄 처리
- 엑셀 업로드로 받은 코드 목록으로 조회
- 앞 쿼리 결과의 ID 를 모아서 **다음 쿼리의 조건으로** 넘길 때

마지막 경우가 특히 많다. 이건 뒤에서 다시 보자.

---

## 방법 1 : 나눠 태우기 (IN 을 OR 로 이어 붙이기)

1000개씩 끊어서 `IN (...) OR IN (...)` 으로 만든다.

```sql
SELECT * FROM orders
WHERE id IN (1, 2, ... , 1000)
   OR id IN (1001, 1002, ... , 1500)
```

목록 하나는 1000개를 넘지 않으니 에러가 나지 않는다.

### Java 에서 1000개씩 자르기

```java
static <T> List<List<T>> partition(List<T> list, int size) {
    List<List<T>> chunks = new ArrayList<>();
    for (int i = 0; i < list.size(); i += size) {
        chunks.add(list.subList(i, Math.min(i + size, list.size())));
    }
    return chunks;
}
```

2500개를 넣으면 `[1000, 1000, 500]` 세 묶음이 된다.
(Guava 의 `Lists.partition` , commons-collections4 의 `ListUtils.partition` 도 같은 일을 한다)

### MyBatis 에서 이어 붙이기

```xml
<select id="findByIdChunks" resultType="Order">
  SELECT * FROM orders
  WHERE
  <foreach collection="idChunks" item="chunk" separator="OR">
    id IN
    <foreach collection="chunk" item="id" open="(" separator="," close=")">
      #{id}
    </foreach>
  </foreach>
</select>
```

```java
public List<Order> findByIds(List<Long> ids) {
    if (ids.isEmpty()) {
        return List.of();  // 빈 목록이면 WHERE 뒤가 비어서 SQL 문법 에러가 난다
    }
    return orderMapper.findByIdChunks(partition(ids, 1000));
}
```

**빈 목록 처리**를 꼭 해야 한다.
묶음이 0개면 `WHERE` 뒤가 비어서 , 1000개 에러 대신 문법 에러가 난다.

공통 함수로 만들어 두면 화면마다 따로 고칠 필요가 없다.

### 대신 , 단점

- 값이 많아질수록 **SQL 이 길어진다** (1만 개면 바인드 변수 1만 개)
- 값 개수가 바뀔 때마다 **다른 SQL 문장**이 되어서 , Oracle 이 실행 계획을 매번 새로 만든다 (하드 파싱)

몇천 개 정도면 괜찮지만 , 그 이상이면 다른 방법이 낫다.

---

## 방법 2 : 다른 길로 가기 (서브쿼리 , JOIN)

1000개가 넘는 ID 가 **이미 DB 에 있는 데이터**라면 , 애초에 ID 를 꺼낼 필요가 없다.

```java
// ❌ ID 를 꺼내서 다시 넣기
List<Long> ids = orderMapper.findIdsByStatus("PAID");   // 5000개
List<Order> orders = orderMapper.findByIds(ids);         // ORA-01795
```

```sql
-- ✅ DB 안에서 바로 연결
SELECT o.*
FROM orders o
WHERE o.id IN (SELECT p.order_id FROM payments p WHERE p.status = 'PAID');
```

**서브쿼리 결과에는 1000개 제한이 없다.**
제한은 `IN (1, 2, 3 ...)` 처럼 **값을 직접 나열한 목록**에만 걸린다.

데이터를 DB → 애플리케이션 → DB 로 왕복시키지 않으니 더 빠르기도 하다.
1000개 에러가 났다면 , 먼저 **"이 ID 들은 어디서 왔지 ?"** 를 확인해 보자.

(JOIN 이 낯설다면 [inner ? outer ?](https://problem-child.tistory.com/111) 글을 참고해 주세요)

---

## 방법 3 : 화물 엘리베이터 (임시 테이블)

ID 가 화면 , 엑셀 업로드처럼 **DB 밖에서** 들어오고 , 개수가 아주 많다면
임시 테이블에 넣고 JOIN 한다.

```sql
-- 한 번만 만들어 두는 테이블 (트랜잭션이 끝나면 데이터가 사라진다)
CREATE GLOBAL TEMPORARY TABLE tmp_ids (
  id NUMBER PRIMARY KEY
) ON COMMIT DELETE ROWS;
```

```sql
-- 1. ID 를 넣고 (배치 INSERT)
INSERT INTO tmp_ids (id) VALUES (?);

-- 2. JOIN 으로 조회
SELECT o.*
FROM orders o
JOIN tmp_ids t ON t.id = o.id;
```

- **GTT (Global Temporary Table)** 는 세션 / 트랜잭션마다 데이터가 따로 보인다. 다른 사용자의 ID 와 섞이지 않는다
- 값이 몇만 개여도 SQL 은 늘 **같은 문장**이라 실행 계획을 재사용한다

대신 INSERT 와 조회가 **같은 트랜잭션** 안에서 일어나야 한다 (`ON COMMIT DELETE ROWS` 라서).
Spring 이라면 `@Transactional` 안에서 처리한다.

(JOIN 할 때 인덱스가 왜 중요한지는 [Index 란 ?](https://problem-child.tistory.com/122) 글을 참고해 주세요)

---

## 방법 4 : 튜플 IN (편법)

인터넷에서 자주 보이는 방법

```sql
SELECT * FROM orders
WHERE (id, 0) IN ((1, 0), (2, 0), (3, 0), ... )
```

1000개 제한은 **값 하나짜리 목록**에 걸리고 , `(값, 값)` 처럼 **여러 컬럼을 묶은 목록**에는 걸리지 않는다.
그래서 의미 없는 `0` 을 붙여서 제한을 피한다.

동작은 하지만 , 처음 보는 사람이 **왜 이렇게 썼는지 알기 어렵다.**
SQL 길이 , 하드 파싱 문제도 방법 1 과 똑같이 남는다.
쓴다면 주석으로 이유를 꼭 남기자.

---

## 그 밖의 방법

- **여러 번 나눠 조회 후 합치기** : 1000개씩 쿼리를 여러 번 날리고 Java 에서 합친다. 단순하지만 정렬 , 페이징 , 중복 제거를 직접 해야 한다
- **컬렉션 바인딩** : ID 배열을 Oracle 컬렉션 타입으로 한 번에 넘기고 `TABLE()` 로 펼쳐서 JOIN 한다. SQL 이 짧고 고정되지만 , JDBC 설정이 조금 복잡하다

---

### 직접 돌려 본 결과 (Oracle 21c XE)

| 방법 | 조건 | 결과 |
|---|---|---|
| IN 값 1001개 | 한 목록 | ORA-01795 |
| IN 나눠서 OR | 1000 + 500 | 1500건 조회 |
| 튜플 IN | 1500쌍 | 1500건 조회 |
| 서브쿼리 | 결과 2500건 | 2500건 조회 |
| 임시 테이블 JOIN | 3000건 INSERT 후 | 3000건 조회 , COMMIT 후 0건 |
| 빈 WHERE | 묶음 0개 | ORA-00936: missing expression |

---

## 어떤 걸 쓸까

```
ID 가 DB 안에서 나왔나 ?
 ├─ 예  → 방법 2 (서브쿼리 , JOIN)
 └─ 아니오 (화면 , 엑셀 , 외부 API)
      ├─ 수천 개 이하   → 방법 1 (나눠서 OR)
      └─ 수만 개 이상   → 방법 3 (임시 테이블)
```

| 방법 | 장점 | 단점 | 어울리는 경우 | 비유 |
|---|---|---|---|---|
| IN 나눠서 OR | 간단 , 공통 함수로 재사용 | SQL 이 길어짐 , 하드 파싱 | 화면에서 고른 수천 개 이하 | 나눠 태우기 |
| 서브쿼리 / JOIN | 제한 없음 , 왕복 없음 | ID 가 DB 에 있어야 함 | 앞 쿼리 결과를 조건으로 쓸 때 | 계단으로 가기 |
| 임시 테이블 (GTT) | 개수 상관없음 , 실행 계획 재사용 | INSERT 비용 , 트랜잭션 필요 | 외부에서 온 대량 ID | 화물 엘리베이터 |
| 튜플 IN | 코드 수정이 적음 | 의도가 안 보임 , SQL 길이 문제 남음 | 급한 임시 처리 | 정원표 가리기 |
| 나눠 조회 후 합치기 | 이해하기 쉬움 | 정렬 , 페이징 직접 처리 | 단순 조회 | 여러 번 왕복 |

---

## 정리

- Oracle 의 `IN (값 목록)` 은 **최대 1000개**까지만 받는다 (ORA-01795). 23ai 부터는 65,535개로 늘었다
- 제한은 **값을 직접 나열한 목록**에만 걸린다. 서브쿼리에는 걸리지 않는다
- ID 가 DB 에서 나왔다면 꺼내지 말고 **서브쿼리 / JOIN** 으로
- 밖에서 들어온 ID 는 **1000개씩 나눠 OR** , 아주 많으면 **임시 테이블 JOIN**
- 나눠 붙이는 방식은 **빈 목록 처리**를 꼭 하고 , 공통 함수로 만들어 재사용하자

정원을 넘겼으면 억지로 밀어 넣지 말고 , 나눠 타거나 다른 길로 가자.

"""영어단어·전공용어 늘리기(data/vocab) 시험. 서버 없이 메모리 DB 로 돈다.

    python tests/vocab_test.py

- 처음 켤 때 계열마다 한 번 더해지고, 원래 단어는 앞에 그대로 남는다.
- 다시 켜도 또 더하지 않는다(운영사가 엑셀로 지운 단어가 되살아나지 않음).
- 100개씩 묶어 저장한다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.content import PAGE, VOCAB, extend_vocab, seed_content  # noqa: E402
from app.models import Base, ContentSet  # noqa: E402

ok = 0


def check(cond, msg):
    global ok
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    ok += 1
    print("  ok -", msg)


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
S = sessionmaker(bind=engine)

with S() as db:
    seed_content(db)
    before = {cs.key: (cs.words, cs.terms) for cs in db.query(ContentSet)}
    extend_vocab(db)
    sets = {cs.key: cs for cs in db.query(ContentSet)}
    keys = sorted(p.stem for p in VOCAB.glob("*.txt"))
    check(keys == sorted(sets), f"계열 9개 모두 파일이 있다 ({', '.join(keys)})")
    for k, cs in sorted(sets.items()):
        w = [x for lv in cs.words for x in lv]
        t = [x for lv in cs.terms for x in lv]
        ow = [x for lv in before[k][0] for x in lv]
        ot = [x for lv in before[k][1] for x in lv]
        check(w[:len(ow)] == ow and t[:len(ot)] == ot, f"{k}: 원래 단어·용어는 앞에 그대로")
        check(len(w) >= 300 and len(t) >= 100, f"{k}: 영어단어 {len(w)}개, 전공용어 {len(t)}개")
        check(len({x[0].lower() for x in w}) == len(w) and len({x[0] for x in t}) == len(t), f"{k}: 겹치는 것 없음")
        check(all(len(lv) <= PAGE for lv in cs.words + cs.terms), f"{k}: {PAGE}개씩 묶음")
        check(all(len(x) == 2 and x[0] and x[1] for x in w + t), f"{k}: 칸이 비지 않음")

    # 운영사가 엑셀로 줄였다고 치고 다시 켠다 → 되살리지 않는다
    sets["mech"].words = [sets["mech"].words[0][:10]]
    db.commit()
    extend_vocab(db)
    check(sum(map(len, db.get(ContentSet, "mech").words)) == 10, "다시 켜도 또 더하지 않음")

print(f"\n{ok}개 통과")

"""chunk 크기와 overlap 후보마다 색인을 만들고, 시험 질문의 정답이 상위 3개 조각에 드는지 센다.

- 글 적중: 상위 3개 조각 중 하나라도 정답 글의 조각이다.
- 문장 적중: 정답 문장 전체가 상위 3개 조각 중 어딘가에 잘리지 않고 들어 있다.
  정답 문장이 둘인 교차 질문은 둘 다 들어 있어야 한다.
"""
import json

from rag import build_index, chroma, embed, search

CANDIDATES = [(300, 50), (500, 50), (800, 100), (800, 0)]

with open("data/test_questions.json", encoding="utf-8") as f:
    questions = json.load(f)
q_vectors = embed([q["question"] for q in questions])  # 질문 embedding은 한 번만 만든다

for size, overlap in CANDIDATES:
    name = f"eval_{size}_{overlap}"
    col = build_index(size, overlap, name)
    post_hits = sentence_hits = 0
    print(f"\n== 크기 {size}자, overlap {overlap}자: 조각 {col.count()}개")
    for q, vec in zip(questions, q_vectors):
        top = search(vec, 3, name)
        post_hit = any(t["post_id"] == q["post_id"] for t in top)
        sentence_hit = all(any(a in t["text"] for t in top) for a in q["answers"])
        post_hits += post_hit
        sentence_hits += sentence_hit
        found = ", ".join(f"{t['post_id']}-{t['kind']}-{t['seq']}({t['score']:.2f})" for t in top)
        print(f"  {q['post_id']} {q['name'][:6]:<6} 글 {'O' if post_hit else 'X'} 문장 {'O' if sentence_hit else 'X'} | {found}")
    print(f"  글 적중 {post_hits}/{len(questions)}, 문장 적중 {sentence_hits}/{len(questions)}")
    chroma.delete_collection(name)  # 비교용 컬렉션은 남기지 않는다

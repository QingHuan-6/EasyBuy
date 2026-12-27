"""Check the checked-in fixtures without network access or rewriting data."""
from pathlib import Path
from collections import Counter
import json
import sys

repo = Path(__file__).resolve().parents[3]
data = repo / 'quality/data'
base = data / (sys.argv[1] if len(sys.argv) > 1 else 'eval')
counts = dict(intent_cases=101, non_guide_intent_cases=30, rag_recall_cases=300,
              agent_e2e_queries=8, agent_e2e_20_scenarios=20, agent_no_inventory_cases=5,
              memory_retrieval_cases=10, image_search_cases=3)
rows = {}
for name, size in counts.items():
    rows[name] = [json.loads(line) for line in (base / (name+'.jsonl')).read_text('utf8').splitlines()]
    assert len(rows[name]) == size, name
cases = sum(rows.values(), [])
assert len({x['id'] for x in cases}) == 477
rag = rows['rag_recall_cases']
assert len({x['query'] for x in rag}) == 300
targets = Counter(x['metadata']['product_id'] for x in rag)
assert len(targets) == 100 and set(targets.values()) == {3}
catalog = {}
for f in (data/'ecommerce_agent_dataset').glob('*/data/*.json'):
    item = json.loads(f.read_text('utf-8-sig'))
    catalog[item['product_id']] = item
for x in rag:
    pid = x['metadata']['product_id']
    assert catalog[pid]['title'] == x['metadata']['title']
    assert pid in x['expected_product_ids']
    assert set(x['expected_chunk_ids']) == {p+'_ck_marketing' for p in x['expected_product_ids']}
intents = rows['intent_cases'] + rows['non_guide_intent_cases']
assert len({x['query'] for x in intents}) == 131
labels = {'guide': 'product_deep compare_decide outfit_styling category_shop_brand category_shop_no_brand category_shop_complex scene_solution open_explore',
          'non_guide': 'cart_service order_service coupon_service review_service after_sales_service account_service navigation_service chitchat unsupported'}
for x in intents:
    assert x['expected_intent'] in labels[x['expected_route']].split(), x['id']
for x in cases:
    assert not any(v in str(x) for v in ['???','file_eval_', 'example.com','fast_product'])
    for key in ['expected_product_ids','expected_cart_product_ids','forbidden_memory_product_ids','expected_memory_product_ids','seed']:
        assert set(x.get(key,[])) <= targets.keys(), x['id']
    for pid in list(x.get('choices',{}).values()) + [x.get('target')]:
        assert not pid or pid in targets
    if 'image_path' in x or 'image_url' in x:
        pid = x.get('image_product') or x['expected_product_id']
        p = repo / (x.get('image_path') or x['image_url'])
        assert pid in targets and p.is_file() and p == data/'ecommerce_agent_dataset'/catalog[pid]['image_path']
    if 'required_groups' in x:
        assert not all(any(t.lower() in x['query'].lower() for t in group) for group in x['required_groups'])
print('Offline OK:', base.name, '477 cases, 131 intents, 300 RAG queries, 100 products')

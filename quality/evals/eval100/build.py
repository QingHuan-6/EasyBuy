"""Build a versioned test set from original fixtures, without looking at predictions."""
from pathlib import Path
import json, collections, re, subprocess
root=Path(__file__).resolve().parents[2]/'data'
out=root/'eval100'
out.mkdir(exist_ok=True)
def load(name):
    original=subprocess.check_output(['git','show',f'cabd0a1:quality/data/eval/{name}.jsonl'],cwd=root.parents[1])
    return [json.loads(s) for s in original.decode('utf8').splitlines() if s.strip()]
def save(name,rows):
    assert len(rows)==len(load(name))
    (out/f'{name}.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False,separators=(',',':'))+'\n' for x in rows),'utf8')
rag=load('rag_recall_cases')
ids={x['metadata']['product_id'] for x in rag}
products={}
for p in (root/'ecommerce_agent_dataset').glob('*/data/*.json'):
    v=json.loads(p.read_text('utf-8-sig'))
    if v['product_id'] in ids: products[v['product_id']]=v
assert len(products)==len(ids)==100
svc='chitchat chitchat unsupported unsupported coupon_service after_sales_service order_service after_sales_service after_sales_service after_sales_service coupon_service unsupported navigation_service order_service order_service cart_service cart_service cart_service order_service cart_service cart_service cart_service order_service order_service cart_service'.split()
queries={
 5:'现在平台有哪些满减优惠？',12:'请每天定时给我发一条天气短信',16:'把薇诺娜特护霜加到购物车',
 17:'购物车中第一个商品数量改成2',18:'删除购物车里第二个商品',22:'把购物车第二件改成3件',
 25:'从购物车移除兰蔻小黑瓶',26:'华为 Pura 90 拍运动中的孩子效果如何？',
 31:'三顿半数字星球18颗装的冲泡方法是什么？',47:'黑色运动长裤怎么搭上衣',
 74:'200元以内速干透气的运动帽',79:'预算1000元，推荐42码男士缓震跑鞋',
 80:'预算12000元内，想挑512G存储的苹果手机',81:'预算1300以内防水徒步鞋，适合走山路',
 83:'办公通勤用降噪耳机预算2000元以内',84:'周末露营，吃喝和穿戴需要准备哪些东西',
 87:'换季敏感肌从清洁到保湿和防晒，帮我列一套采购清单',89:'家庭火锅聚会，饮料和调味品怎么一起备',
 92:'出差轻装办公，要准备哪些不同种类的数码装备？',93:'新家厨房开伙，调味品、速食和饮品怎么备齐？',
 96:'想逛逛偏实用风格的好物，没有想好买什么',97:'最近喜欢简约风，有什么值得逛的？',
 98:'想挑点有质感的东西，品类不限'}
intent=load('intent_cases')
for i,x in enumerate(intent,1):
    assert x['id']==f'intent_{i:03}'
    x['query']=queries.get(i,x['query'])
    if i<=25:x.update(expected_route='non_guide',expected_intent=svc[i-1],group=svc[i-1])
non=load('non_guide_intent_cases')
for x in non:
    q={'ng_coupon_003':'满减券和折扣券可以叠加使用吗','ng_after_sales_002':'鞋子尺码不合适怎么换货',
       'ng_navigation_001':'跳转到购物车入口','ng_chitchat_001':'早上好','ng_chitchat_003':'很高兴认识你',
       'ng_unsupported_002':'帮我预订明天的国际航班'}.get(x['id'])
    if q:x['query']=q
guide=set('product_deep compare_decide outfit_styling category_shop_brand category_shop_no_brand category_shop_complex scene_solution open_explore'.split())
services=set('cart_service order_service coupon_service review_service after_sales_service account_service navigation_service chitchat unsupported'.split())
assert len({x['query'] for x in intent+non})==131
for x in intent+non:
    assert x['expected_intent'] in {'guide':guide,'non_guide':services}[x['expected_route']]
assert set(x['expected_intent'] for x in intent+non)==guide|services
save('intent_cases',intent)
save('non_guide_intent_cases',non)

def image(pid):
    path='quality/data/ecommerce_agent_dataset/'+products[pid]['image_path']
    assert (root.parents[1]/path).is_file()
    return dict(image_path=path,image_product=pid)
imgs=load('image_search_cases')
for x,pid in zip(imgs,['p_digital_001','p_clothes_007','p_beauty_001']):
    x.update(image_url=image(pid)['image_path'],expected_product_id=pid)
save('image_search_cases',imgs)
m=load('memory_retrieval_cases')
cream='请只推荐玉兰油大红瓶和薇诺娜特护霜这两款面霜，按你的建议排先后，用编号1和2各列一款，写明品牌。'
ear='请只推荐华为 FreeBuds Pro 5 这款耳机，介绍一下通勤降噪表现。'
for j,ordinal in [(0,1),(1,2),(2,1),(8,2)]:
    x=m[j]
    x['history'][0]=cream
    x.pop('expected_cart_product_ids')
    x.pop('expected_memory_product_ids')
    x.update(ordinal=ordinal,choices={'玉兰油':'p_beauty_008','薇诺娜':'p_beauty_007'},expected_memory_applied=True)
m[2]['history'][1]=ear
m[8]['history'][2]=ear
m[7].update(history=[ear],expected_memory_product_ids=['p_digital_007'],expected_cart_product_ids=['p_digital_007'])
for j,pid,q in [(3,'p_clothes_007','找一下图中这双鞋的同款'),(4,'p_beauty_001','找同款'),(9,'p_food_003','这个图里的款有没有类似的？')]:
    m[j].pop('attachments')
    m[j].update(query=q,**image(pid))
m[6].update(history=['请只推荐薇诺娜特护霜','把第一个加入购物车'],query='重新推荐一款通勤耳机，不要参考刚才的护肤品')
for j in [3,4,5,6,9]:
    m[j]['forbidden_memory_product_ids']=sorted(p for p in ids if p.startswith('p_beauty_' if j==6 else 'p_digital_'))
save('memory_retrieval_cases',m)
for name in ['agent_e2e_queries','agent_e2e_20_scenarios','agent_no_inventory_cases']:
    rows=load(name)
    for x in rows:
        i=x['id']
        if 'attachments' in x:
            del x['attachments']
            x.update(**image('p_clothes_001'),case_type='image_same')
            x.pop('expected_no_product_refs',None)
            x.pop('expected_ack_terms',None)
        if i=='agent20_004':x['query']=x['query'].replace('500','1200')
        if i=='agent20_018':x['history']=['请只介绍一下苹果 MacBook Air M5 13 英寸这台电脑']
        if i in ['agent20_012','agent_e2e_004']:
            x.update(history=[ear],query='把刚才推荐的第一款加入购物车',action='add',target='p_digital_007')
        if i=='agent20_013':x.update(seed=['p_food_001'],action='update')
        if i in ['agent20_014','agent_e2e_005']:x.update(seed=['p_food_001','p_food_003'],action='remove')
        if i in ['agent20_015','agent_e2e_006']:
            x.update(action='empty_checkout',case_type='empty_checkout',expected_ack_terms=['空','没有','未选','无法','不能','暂无','还没','先选择','先添加'])
        if i.startswith('agent20_01') and x.get('action'):x['case_type']=x['action']
        if x.get('expected_no_product_refs'):
            if name=='agent_no_inventory_cases' or i=='agent20_016':
                x['forbidden_terms']=['<item>']
                x['case_type']='no_inventory'
                x.pop('expected_ack_terms',None)
    save(name,rows)

# Disambiguate repeated strings with catalog attributes. Keep one target per query.
rq={
 8:'SK-II 神仙水 精华露',14:'科颜氏 30ml 淡斑精华',18:'巴黎欧莱雅 水感轻薄隔离露',
 25:'珀莱雅 双抗精华推荐',27:'珀莱雅 双抗精华会不会刺激',32:'珊珂 洗颜专科 泡沫洁面',
 42:'花西子 空气散粉',44:'完美日记 丝绒哑光唇釉',50:'芳珂 温和卸妆油',
 52:'The Ordinary 精华',53:'The Ordinary 烟酰胺精华刺激吗',54:'TO 烟酰胺10%精华',
 60:'雅诗兰黛 持妆粉底',62:'科颜氏 牛油果眼霜',68:'理肤泉 特护清盈防晒',
 70:'珀莱雅 淡纹精华',71:'珀莱雅 紧致精华不要刺激',72:'珀莱雅 赋能鲜颜',
 76:'苹果 6.3英寸手机',78:'苹果17pro小屏版',82:'苹果 6.9英寸手机',84:'苹果大屏 Pro Max 通勤用',
 88:'华为 12.6英寸平板',90:'华为 MatePad Pro Max',
 91:'苹果 14英寸笔记本',92:'通勤办公用的苹果14寸专业本',93:'苹果14寸 MacBook Pro 和同类怎么选',
 96:'华为 降噪耳机',97:'小米 Ultra 手机',100:'小米 大屏 Max 手机',101:'小米 17 Max 和同类怎么选',
 103:'小米 折叠屏手机',109:'苹果 16英寸笔记本',110:'设计办公推荐苹果16寸笔记本',
 111:'苹果16寸 MacBook Pro 和同类怎么选',112:'苹果 M5 平板',113:'平板电脑 续航 性能 iPad Pro M5',
 114:'苹果平板 Pro M5',115:'OPPO 折叠屏手机',118:'OPPO 影像手机 Find X9',119:'OPPO Find X9 Ultra 和同类怎么选',
 121:'OPPO Reno 手机',129:'苹果降噪耳机和同类怎么选',131:'平板电脑 续航 性能 vivo Pad',
 133:'苹果 Air 轻薄本',136:'华为 13.2英寸平板',137:'华为 MatePad Pro 13.2 和同类怎么选',
 139:'联想 ThinkPad 笔记本电脑',140:'联想 X1 碳纤维本',142:'联想 ThinkBook 笔记本电脑',
 145:'苹果 M4 平板',146:'通勤办公推荐苹果M4平板',147:'苹果 iPad Pro M4 和同类怎么选',
 148:'苹果 Air 平板',149:'平板电脑 续航 性能 iPad Air',150:'苹果平板 Air',
 151:'优衣库 宽松短袖T恤',154:'优衣库 快干短袖T恤',155:'优衣库 DRY-EX T恤和同类怎么选',
 158:'耐克 训练短袖',183:'耐克 LeBron 篮球鞋和同类怎么选',
 202:'北面 双肩背包',203:'背包 舒适 好打理 北面',204:'The North Face 通勤包',
 212:'耐克 速干跑步T恤',219:'优衣库 DRY 短裤和同类怎么选',221:'帽子 舒适 好打理 北面',222:'北面 鸭舌帽',
 226:'三顿半 数字星球咖啡',227:'三顿半 18颗速溶 和同类怎么选',228:'办公室囤货推荐 三顿半礼盒装',
 229:'雀巢 三合一咖啡',230:'雀巢 1+2 原味',231:'雀巢 1+2 速溶会不会太腻',
 235:'元气森林 白桃气泡水',256:'康师傅 桶装方便面',257:'康师傅 110g桶装红烧牛肉面油腻吗',
 261:'统一 老坛酸菜牛肉面 不想吃太辣',264:'海天 家用炒菜生抽',265:'农夫山泉 茉莉花茶',
 266:'东方树叶 茉莉花',267:'东方树叶 茉莉花茶 好喝 不腻',
 279:'李锦记 老抽 不想放太咸',285:'日清 海鲜杯面 油腻吗',286:'康师傅 袋装方便面',287:'康师傅 袋装牛肉面 不想吃太辣',
 289:'三顿半 冷萃咖啡',290:'办公室囤货推荐 三顿半黑咖啡6颗装',291:'三顿半 冷萃速溶 和同类怎么选',
 292:'雀巢 冻干咖啡',293:'雀巢 金牌速溶 好喝 不腻',294:'雀巢 金牌 100g',295:'元气森林 白葡萄味气泡水'}
for i,x in enumerate(rag,1):
    pid=x['metadata']['product_id']
    assert x['id']==f'rag_{i:03}' and pid in x['expected_product_ids']
    if i in rq:
        x.update(expected_product_ids=[pid],expected_chunk_ids=[pid+'_ck_marketing'])
    assert x['metadata']['title']==products[pid]['title']
    assert set(x['expected_product_ids'])<=ids
    assert set(x['expected_chunk_ids'])=={p+'_ck_marketing' for p in x['expected_product_ids']}
    x['query']=rq.get(i,x['query'])
assert len({x['query'] for x in rag})==300
assert set(collections.Counter(x['metadata']['product_id'] for x in rag).values())=={3}
save('rag_recall_cases',rag)

# Check explicit price constraints against SKU prices, including the specific variant.
for num,pid,price,prop in [
 (74,'p_clothes_024',200,''),(75,'p_digital_016',5000,''),(76,'p_beauty_007',300,''),
 (77,'p_digital_020',10000,''),(78,'p_food_015',None,'整箱'),(79,'p_clothes_007',1000,'42码'),
 (80,'p_digital_001',12000,'512GB'),(81,'p_clothes_014',1300,''),(82,'p_beauty_005',None,'30ml'),
 (83,'p_digital_007',2000,'')]:
    assert any((not price or s['price']<=price) and prop in str(s['properties']) for s in products[pid]['skus']),num
all_ids=set()
for f in sorted(out.glob('*.jsonl')):
    rows=[json.loads(s) for s in f.read_text('utf8').splitlines()]
    assert [x['id'] for x in rows]==[x['id'] for x in load(f.stem)]
    for x in rows:
        assert x['id'] not in all_ids
        all_ids.add(x['id'])
        s=json.dumps(x,ensure_ascii=False)
        assert not any(w in s for w in ('???','example.com','file_eval_','p_dummyjson','p_mouse_','fast_product','Quiet Mouse','X Phone'))
        assert set(re.findall(r'\bp_[a-z]+_\d{3}\b',s))<=ids
        if x.get('case_type')=='no_inventory':
            words=[w for w in ('马桶','坐便器','浴室柜','花洒') if w in x['query']]
            assert words and not any(w in p['title'] for w in words for p in products.values())
assert len(all_ids)==477
print('Validated 477 case IDs, 100 catalog products, 131 intent queries, 300 distinct RAG queries.')

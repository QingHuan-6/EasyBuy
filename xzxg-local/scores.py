from check import s,local,login,root
auth=login('admin')
queries=['手机','拍照手机','适合日常拍照的手机','X Phone 12','鼠标','静音鼠标','Quiet Mouse S','跑鞋']
for q in queries:
    vec=s.post('http://127.0.0.1:18001/v1/embeddings',headers=local,json={'input':[q]},timeout=12).json()['data'][0]['embedding']
    hits=s.post('http://127.0.0.1:19531/v2/vectordb/entities/search',headers=local,json={'collectionName':'shop_products_bgem3_v1','data':[vec],'limit':3,'outputFields':['product_id']},timeout=12).json()['data']
    r=s.post(root+'eval/products',headers=auth,json={'query':q,'rerank_model_enabled':True,'llm_filter_enabled':False},timeout=20).json()
    print(q,[(i['id'],round(i['distance'],3)) for i in hits],r['candidate_product_ids'],r['product_ids'],str(r['rerank'])[:260])

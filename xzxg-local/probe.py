import sys, pathlib
base=pathlib.Path(__file__).parent.resolve()
sys.path.insert(0,str(base.parent/'xzxg-shop/deployments/local-ai'))
if sys.argv[1]=='vectors':
    import vectors, tempfile
    tmp=tempfile.mkdtemp(dir=base)
    f=vectors.load(pathlib.Path(tmp)/'models')
    name='shop_products_bgem3_v1'
    def post(path,**kw):print(path,f(path,dict(collectionName=name,**kw)))
    vec=[0.01]*1024
    post('collections/create',primaryFieldName='product_id',dimension=1024)
    post('entities/upsert',data=[dict(product_id='p1',brand='a',embedding=vec)])
    post('collections/get_stats')
    post('entities/search',data=[vec],limit=10,outputFields=['brand','product_id'])
else:
    import gpu
    for model in ('BAAI/bge-m3','BAAI/bge-reranker-v2-m3','Qwen/Qwen3-VL-Embedding-2B'):
        path=base/'models'/model
        t=gpu.AutoTokenizer.from_pretrained(path,local_files_only=True)
        print(model,t('hello').input_ids)
    print(t.apply_chat_template([{'role':'system','content':"Represent the user's input."},{'role':'user','content':[{'type':'image'}]}],tokenize=False,add_generation_prompt=True))
    p=gpu.Qwen2VLImageProcessorPil.from_pretrained(path,local_files_only=True)
    print(p(images=[gpu.Image.new('RGB',(128,128))],return_tensors='pt')['image_grid_thw'])
    import re
    for url in set(re.findall(r"https://images.unsplash.com/[^']+",(base.parent/'xzxg-shop/backend/migrations/001_mysql_schema.sql').read_text(encoding='utf8'))):
        for i in range(5):
            try: print(gpu.image_from(url,base/'catalog-cache').size);break
            except Exception as e:print(type(e))

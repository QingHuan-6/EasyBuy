import requests, pathlib, sys, json, websocket, soundfile as sf, numpy as np, math
from scipy.signal import resample_poly
base=pathlib.Path(__file__).parent
s=requests.Session()
s.trust_env=False
root="http://127.0.0.1:8080/api/v1/"
local={'Authorization':'Bearer '+(base/'local.key').read_text().strip()}
def login(name):
    r=s.post(root+'auth/login',json={'username':name,'password':name+'123456'},timeout=6)
    r.raise_for_status()
    return {'Authorization':'Bearer '+r.json()['token']}
def asr():
    samples,sr=sf.read(base/'models/iic/SenseVoiceSmall/example/zh.mp3')
    if samples.ndim>1:samples=samples.mean(1)
    samples=resample_poly(samples,16000//math.gcd(sr,16000),sr//math.gcd(sr,16000))
    pcm=(samples.clip(-1,1)*32767).astype('<i2').tobytes()
    r=s.post('http://127.0.0.1:18004/asr',data=pcm,headers=local,timeout=40)
    r.raise_for_status()
    print('ASR',r.json())
    ws=websocket.create_connection('ws://127.0.0.1:8080/api/v1/speech/realtime',header=login('user'),timeout=35)
    ws.send(json.dumps({'type':'start','sample_rate':16000}))
    assert json.loads(ws.recv())['type']=='ready'
    for i in range(0,len(pcm),1280):ws.send_binary(pcm[i:i+1280])
    ws.send('{"type":"end"}')
    out=json.loads(ws.recv());ws.close()
    print('Go WS',out)
    assert out['type']=='final' and out['text']==r.json()['text']
def upload():
    auth=login('user')
    data=next((base/'catalog-cache').iterdir()).read_bytes()
    r=s.post(root+'files',files={'file':('demo.jpg',data,'image/jpeg')},headers=auth,timeout=15)
    print('upload',r.status_code)
    if not r.ok:print(r.text[:120])
    r.raise_for_status()
    url=r.json()['file']['url']
    (base/'test-file.txt').write_text(url.split('/')[-1])
    assert s.get('http://127.0.0.1:8080'+url,headers=auth).content==data
    print('download OK')
def gpu():
    url='http://127.0.0.1:18001/'
    query='适合跑步的鞋'
    docs=['笔记本电脑','透气的运动跑鞋','儿童手表']
    r=s.post(url+'v1/embeddings',headers=local,json={'input':[query]+docs},timeout=30)
    r.raise_for_status()
    x=np.array([i['embedding'] for i in r.json()['data']])
    print(x.shape,x[1:]@x[0]);assert (x[1:]@x[0]).argmax()==1
    r=s.post(url+'api/v1/services/rerank/text-rerank/text-rerank',headers=local,json={'input':{'query':query,'documents':docs},'parameters':{'top_n':3}},timeout=30)
    r.raise_for_status();print('rerank',r.json());assert r.json()['output']['results'][0]['index']==1
def search():
    r=s.get(root+'admin/vector/status',headers=login('admin'),timeout=15)
    print('collections',r.status_code,r.text[:1300])
    file_id=(base/'test-file.txt').read_text().strip()
    r=s.post(root+'search/image',headers=login('user'),json={'file_id':file_id,'top_k':3},timeout=45)
    print('search',r.status_code,r.text[:400]);r.raise_for_status()
    assert len(r.json()['items'])>0
def products():
    auth=login('admin')
    r=s.post(root+'eval/products',headers=auth,json={'query':'手机','rerank_model_enabled':True,'llm_filter_enabled':False},timeout=60)
    r.raise_for_status()
    print('products',r.json()['product_ids'],str(r.json()['rerank'])[:500])
    r=s.post(root+'eval/rag',headers=auth,json={'query':'拍照手机'},timeout=40)
    r.raise_for_status()
    print('knowledge',str(r.json()['items'])[:250])
for cmd in sys.argv[1:]:
    {'gpu':gpu,'asr':asr,'upload':upload,'search':search,'products':products}[cmd]()

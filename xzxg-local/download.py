import hashlib, requests, subprocess, pathlib, concurrent.futures, time
root=pathlib.Path(__file__).parent/'models'
def download(m):
    files=requests.get('https://www.modelscope.cn/api/v1/models/'+m+'/repo/files?Revision=master&Recursive=true',timeout=45).json()['Data']['Files']
    for f in sorted(files,key=lambda x:x['Size']):
        n=f['Path']
        if f['Type']!='blob' or ('/' in n and n!='example/zh.mp3') or not n.endswith(('.json','.yaml','.jinja','.mp3','.mvn','.model','.txt','model.pt','pytorch_model.bin','.safetensors')):continue
        p=root/m/n
        assert root in p.resolve().parents
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists() and p.stat().st_size==f['Size']:continue
        tmp=str(p)+'.part'
        for attempt in range(4):
            if subprocess.call(['curl.exe','-fsSL','-C','-','--connect-timeout','15','--speed-limit','1000','--speed-time','45','-o',tmp,'https://www.modelscope.cn/'+m+'/resolve/master/'+n])==0:
                if pathlib.Path(tmp).stat().st_size==f['Size']:break
            time.sleep(2)
        else:print('FAILED',m,n,flush=True);continue
        with open(tmp,'rb') as data:
            h=hashlib.sha256()
            for b in iter(lambda:data.read(4194304),b''):h.update(b)
        if f.get('Sha256') and h.hexdigest()!=f['Sha256'].lower():raise ValueError(n)
        pathlib.Path(tmp).replace(p)
        print(m,n,flush=True)
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    list(pool.map(download,['BAAI/bge-m3','BAAI/bge-reranker-v2-m3','Qwen/Qwen3-VL-Embedding-2B','iic/SenseVoiceSmall']))

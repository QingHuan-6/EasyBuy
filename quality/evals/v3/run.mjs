import assert from 'node:assert/strict'
import {readFile,appendFile,mkdir} from 'node:fs/promises'
import {createHash,randomUUID} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {baseURL,loadJSONL,login,authHeaders,requestJSON,streamAgentAnswer} from '../lib.mjs'

const [mode='validate',split='dev',allow,...extra]=process.argv.slice(2)
const paid=['intent','agent'].includes(mode)
assert(['validate','rag','intent','agent'].includes(mode)&&['dev','test'].includes(split)&&!extra.length,'Invalid arguments')
assert(paid?allow==='--allow-paid':!allow,'Paid modes require --allow-paid')
const here=fileURLToPath(new URL('.',import.meta.url))
const file=here+'cases.jsonl'
const sha=createHash('sha256').update((await readFile(file,'utf8')).replaceAll('\r\n','\n').trimEnd()).digest('hex')
assert.equal(sha,(await readFile(here+'SHA256','utf8')).trim(),'V3 changed')
const rows=await loadJSONL(file)
const ids=new Set((await loadJSONL(here+'../../data/eval/rag_recall_cases.jsonl')).map(x=>x.metadata.product_id))
assert.equal(ids.size,100)
assert.equal(rows.length,48)
assert.equal(new Set(rows.map(x=>x.id)).size,48)
assert.equal(new Set(rows.map(x=>x.query??x.turns[0])).size,48)
const guide='product_deep compare_decide outfit_styling category_shop_brand category_shop_no_brand category_shop_complex scene_solution open_explore'.split(' ')
const services='cart_service order_service coupon_service review_service after_sales_service account_service navigation_service chitchat unsupported'.split(' ')
assert.deepEqual(new Set(rows.filter(x=>x.kind==='intent').map(x=>x.intent)),new Set([...guide,...services]))
for(const x of rows){
 assert(x.id.startsWith(x.kind))
 if(x.kind==='intent')assert((x.route==='guide'?guide:services).includes(x.intent)&&['guide','non_guide'].includes(x.route))
 if(x.kind==='rag')assert(x.targets.length&&x.targets.every(p=>ids.has(p)))
 if(x.kind==='agent')assert(x.turns.length&&x.rubric&&x.cart.every(p=>ids.has(p)))
}
for(const [kind,d,t] of [['rag',8,16],['intent',5,13],['agent',2,4]]){
 for(const [s,n] of [['dev',d],['test',t]])assert.equal(rows.filter(x=>x.kind===kind&&x.split===s).length,n)
}
if(mode==='validate'){console.log('48 cases verified, offline',sha);process.exit(0)}
assert.equal(baseURL,'http://127.0.0.1:8080/api/v1')
const catalog=await requestJSON('/products?page_size=100')
assert.equal(catalog.total,100)
assert.deepEqual(new Set(catalog.items.map(x=>x.productId)),ids)
const cases=rows.filter(x=>x.kind===mode&&x.split===split)
const admin=mode==='agent'?'':await login('admin','admin123456')
const post=(t,p,b)=>requestJSON(p,{method:'POST',headers:{...authHeaders(t),'Content-Type':'application/json'},body:JSON.stringify(b)})
const dir=here+'../../reports/v3'
await mkdir(dir,{recursive:true})
const out=dir+'/'+mode+'-'+split+'-'+Date.now()+'.jsonl'
console.log(out)
const results=[]
for(const x of cases){
 const r={id:x.id,sha,split,mode}
 if(mode==='rag'){
  const {items}=await post(admin,'/eval/rag',{query:x.query,top_k:10})
  assert(Array.isArray(items))
  r.sources=items.map(y=>y.source)
  r.rank=r.sources.findIndex(p=>x.targets.includes(p))+1
  r.recall=new Set(r.sources.filter(p=>x.targets.includes(p))).size/x.targets.length
 }else if(mode==='intent'){
  const y=await post(admin,'/eval/intent',{query:x.query})
  r.route=y.route;r.intent=y.intent
  r.pass=x.route===y.route&&x.intent===y.intent
 }else{
  const username='v3_'+randomUUID().slice(0,12)
  const {token}=await post('','/auth/register',{username,display_name:username,password:randomUUID()+'A7'})
  const session=await post(token,'/agent/sessions',{title:x.id})
  r.history=[]
  for(const q of x.turns){
   const {run_id,answer,blocks,events}=await streamAgentAnswer(token,session.session_id,q)
   assert(run_id&&!events.some(e=>e.type==='error'),'stream error')
   const cart=(await requestJSON('/cart',{headers:authHeaders(token)})).items??[]
   r.history.push({q,answer,blocks,run_id,cart})
  }
  r.cartOK=r.history.every(({cart},i)=>{
   const wanted=i===x.turns.length-1?x.cart:[]
   return cart.length===wanted.length&&cart.every(y=>y.quantity===1&&wanted.includes(y.productId))
  })
  r.rubric=x.rubric
  r.verdict=r.cartOK?'manual_review':'fail'
 }
 await appendFile(out,JSON.stringify(r)+'\n')
 results.push(r)
}
const mean=f=>results.reduce((s,x)=>s+Number(f(x)),0)/results.length
if(mode==='rag')console.log({n:results.length,hit1:mean(x=>x.rank===1),hit3:mean(x=>x.rank>0&&x.rank<=3),hit10:mean(x=>x.rank>0),recall10:mean(x=>x.recall),mrr10:mean(x=>x.rank?1/x.rank:0)})
if(mode==='intent')console.log({correct:results.filter(x=>x.pass).length,total:results.length})
if(mode==='agent')console.log('Review each response and SKU against rubric. Cart match alone is insufficient.')

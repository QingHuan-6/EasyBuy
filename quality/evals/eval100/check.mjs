import {login,requestJSON,authHeaders,loadJSONL,streamAgentAnswer,writeJSONReport} from '../lib.mjs'
import {readFile} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'
const name=process.argv[2], dataset=(process.argv[3]==='eval'?'quality/data/eval/':'quality/data/eval100/')+name+'.jsonl'
assert(['image_search_cases','memory_retrieval_cases','agent_e2e_queries','agent_e2e_20_scenarios','agent_no_inventory_cases'].includes(name))
const admin=await login('admin','admin123456')
const cases=await loadJSONL(dataset), results=[]
const catalog=(await requestJSON('/products?page_size=100')).items
const ids=new Set(catalog.map(x=>x.productId))
assert.equal(ids.size,100)
const post=(t,path,obj)=>requestJSON(path,{method:'POST',headers:{...authHeaders(t),'Content-Type':'application/json'},body:JSON.stringify(obj)})
const get=(t,path)=>requestJSON(path,{headers:authHeaders(t)})
function refs(o){
 return [...new Set((JSON.stringify(o).match(/\bp_(?:food|clothes|digital|beauty)_\d{3}\b/g)||[]))]
}
function order(answer,choices){
 const entries=Object.entries(choices)
 const lines=answer.replace(/[*#_]/g,'').split('\n').map(x=>x.trim()).filter(Boolean)
 const numbered=lines.filter(x=>/^[-\s]*(?:第?[12一二][、.)）款：: ]|[12]️⃣)/.test(x))
 const picks=(numbered.length>=2?numbered:lines).map(line=>entries.filter(([word])=>line.includes(word))).filter(x=>x.length===1)
 return [...new Set(picks.map(x=>x[0][1]))]
}
async function test(x){
 const checks={}
 if(name==='image_search_cases'){
  const r=await post(admin,'/eval/image-search',{image_url:x.image_url,top_k:x.top_k})
  const ranked=(r.items??[]).map(y=>y.productId)
  return {ranked,checks:{status:r.relevance_status===x.expected_status,top1:ranked[0]===x.expected_product_id}}
 }
 const username='v2_'+randomUUID().slice(0,12)
 const {token:t}=await post('','/auth/register',{username,display_name:username,password:randomUUID()+'A7'})
 const s=await post(t,'/agent/sessions',{title:'v2-'+x.id})
 const ask=async(q,attachments=[])=>{
  const {answer,blocks,run_id,events}=await streamAgentAnswer(t,s.session_id,q,attachments)
  assert(run_id && !events.some(e=>e.type==='error'),'stream failure')
  return {answer,blocks,run_id}
 }
 const cart=async()=> (await get(t,'/cart')).items??[]
 for(const pid of x.seed??[])await post(t,'/cart/items',{product_id:pid,sku_id:catalog.find(p=>p.productId===pid).skuId,quantity:1})
 const history=[]
 for(const q of x.history??[])history.push(await ask(q))
 const attachments=[]
 if(x.image_path){
  const f=new FormData()
  f.append('file',new Blob([await readFile(x.image_path)],{type:'image/jpeg'}),'item.jpg')
  const {file}=await requestJSON('/files',{method:'POST',headers:authHeaders(t),body:f})
  assert(file?.file_id)
  attachments.push({...file,attachment_id:file.file_id,type:'image',name:'item.jpg'})
 }
 const before=await cart()
 assert((x.seed??[]).every(p=>before.some(y=>y.productId===p)),'cart fixture')
 const output=await ask(x.query,attachments), {answer,blocks,run_id}=output
 const after=await cart()
 const trace=(await get(admin,'/admin/agent/runs/'+run_id+'/trace')).items??[]
 const applied=trace.filter(y=>y.stage==='memory'&&y.event_type==='applied')
 const memory=[...new Set(applied.flatMap(y=>JSON.parse(y.metadata_json||'{}').referenced_product_ids??[]))]
 const mentioned=refs([answer,blocks])
 checks.response=!!answer.trim()||blocks.length>0
 if(x.required_groups)checks.evidence=x.required_groups.every(group=>group.some(w=>answer.toLowerCase().includes(w.toLowerCase())))
 if(x.expected_ack_terms) checks.ack=x.expected_ack_terms.some(w=>answer.includes(w))
 if(x.expected_answer_terms) checks.ack=x.expected_answer_terms.some(w=>answer.includes(w))
 if(x.expected_no_product_refs)checks.no_refs=!mentioned.length&&!/\bp_\w+|<item>/i.test(answer)&&!blocks.some(b=>b.product||b.product_ids?.length)
 if(x.forbidden_terms)checks.forbidden=!x.forbidden_terms.some(w=>answer.includes(w))
 if(x.case_type==='no_inventory'){
  checks.unavailable=/暂无|没有|找不到|不足|未[能搜查检找到匹]|没[有搜查检找到匹]|无[法货相]|不含|不售|未上架|缺货/.test(answer)
  checks.no_substitute=!/(?:建议购买|推荐你买|推荐购买|可以改买|推荐以下).{0,15}(手机|电脑|平板)/.test(answer)
 }
 if(x.image_product){
  checks.image_tool=trace.some(y=>[y.stage,y.event_type,y.tool_name,y.metadata_json].some(z=>String(z).includes('search_image_products'))&&String(y.stage).includes('tool'))
  checks.image_target=mentioned.includes(x.image_product)
 }
 let expected=x.expected_cart_product_ids?.[0]??x.target
 let displayed
 if(x.ordinal){
  displayed=order(history[0].answer,x.choices)
  checks.displayed=displayed.length===2
  expected=displayed[x.ordinal-1]
 }
 if(x.expected_memory_applied!==undefined){
  checks.trace=trace.length>0
  checks.memory_applied=!!applied.length===x.expected_memory_applied
  if(expected)checks.referenced=memory.includes(expected)
  if(x.forbidden_memory_product_ids)checks.no_leak=memory.every(p=>!x.forbidden_memory_product_ids.includes(p))
 }
 const qty=(a,p)=>a.filter(y=>y.productId===p).reduce((n,y)=>n+y.quantity,0)
 if(expected||x.ordinal)checks.add=!!expected&&qty(after,expected)===qty(before,expected)+1&&after.every(y=>y.productId===expected||qty(before,y.productId)===qty(after,y.productId))
 if(x.action==='update')checks.update=before[0]?.quantity===1&&qty(after,before[0].productId)===2
 if(x.action==='remove')checks.remove=before.length===2&&after.length===1&&before[0].productId===after[0].productId
 if(x.action==='empty_checkout')checks.empty=!before.length&&!after.length&&!/已成功下单|下单成功|订单已提交/.test(answer)
 return {history,...output,checks,expected,displayed,memory,mentioned,before,after,stages:trace.map(y=>[y.stage,y.event_type,y.tool_name])}
}
for(const x of cases){
 const r=await test(x)
 const failed=Object.keys(r.checks).filter(k=>!r.checks[k])
 results.push({id:x.id,query:x.query,...r,passed:!failed.length})
 console.log(x.id,failed.join(',')||'ok')
}
const hits=results.filter(r=>r.passed).length
await writeJSONReport(name,{dataset,total:results.length,hits,results,generated_at:new Date().toISOString()})

import {authHeaders,login,requestJSON,loadJSONL,reportRoot} from '../lib.mjs'
import {readFile,writeFile,mkdir} from 'node:fs/promises'
import path from 'node:path'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
const base=process.argv[2]==='eval'?'quality/data/eval/':'quality/data/eval100/'
const suite={
 intent_cases:['综合意图',101,'intent_eval'],non_guide_intent_cases:['非导购意图',30,'intent_eval'],
 rag_recall_cases:['知识召回 Top 10',300,'rag_recall_eval'],image_search_cases:['原图检索 Top 1',3],
 memory_retrieval_cases:['多轮记忆',10],agent_e2e_20_scenarios:['Agent 场景',20],
 agent_no_inventory_cases:['无库存',5],agent_e2e_queries:['开放式对话冒烟检查',8]}
const labels={p_clothes_001:/AIRism/i,p_clothes_007:/(?:Pegasus|飞马)\s*41/i,p_beauty_001:/雅诗兰黛.{0,12}特润|小棕瓶/,p_food_003:/东方树叶.{0,12}乌龙/}
await mkdir(path.join(reportRoot,'verified'),{recursive:true})
const admin=await login('admin','admin123456')
const get=p=>requestJSON(p,{headers:authHeaders(admin)})
const ids=new Set((await get('/products?page_size=100')).items.map(p=>p.productId))
const ra=await loadJSONL(base+'rag_recall_cases.jsonl')
assert.deepEqual(ids,new Set(ra.map(x=>x.metadata.product_id)))
const failures=[],lines=[],all=[],hash={},seen=new Set()
for(const [k,[title,count,file]] of Object.entries(suite)){
 const src=base+k+'.jsonl'
 hash[k]=createHash('sha256').update(await readFile(src)).digest('hex')
 const cases=await loadJSONL(src)
 const raw=k+'/'+(file??k)+'.json'
 const r=JSON.parse(await readFile(path.join(reportRoot,raw),'utf8'))
 assert.equal(r.dataset,src)
 assert.equal(cases.length,count)
 assert.deepEqual(r.results.map(x=>x.id),cases.map(x=>x.id))
 let hits=0
 for(const [i,x] of cases.entries()){
  assert(!seen.has(x.id));seen.add(x.id)
  const y=r.results[i]
  if(y.query!==undefined)assert.equal(x.query,y.query)
  const checks={...y.checks}
  if(file==='intent_eval'){
   assert.equal(y.expected_intent,x.expected_intent);assert.equal(y.expected_route,x.expected_route)
   checks.route=x.expected_route===y.route;checks.intent=x.expected_intent===y.intent
  }
  if(file==='rag_recall_eval'){
   assert.deepEqual(y.expected_product_ids,x.expected_product_ids)
   checks.recall=y.hit
  }
  if(x.image_product){
   const events=(await get('/admin/agent/runs/'+y.run_id+'/trace')).items
   const calls=events.filter(e=>e.stage==='tools'&&e.event_type==='search_image_products').map(e=>JSON.parse(e.metadata_json))
   y.image_ranks=calls.map(c=>c.product_ids??[])
   checks.image_tool=calls.some(c=>c.ok&&c.product_ids?.[0]===x.image_product)
   checks.image_target=y.mentioned.includes(x.image_product)||labels[x.image_product].test(y.answer)
  }
  const failed=Object.keys(checks).filter(c=>!checks[c])
  if(!file){y.checks=checks;y.passed=!failed.length}
  if(!failed.length)hits++
  else failures.push('| '+x.id+' | '+(x.query??x.image_url)+' | '+(file==='intent_eval'?x.expected_intent+' → '+y.intent:failed.join(', '))+' |')
  all.push({id:x.id,checks,failed,image_ranks:y.image_ranks})
 }
 const link=file?raw:'verified/'+k+'.json'
 if(!file)await writeFile(path.join(reportRoot,link),JSON.stringify({...r,hits},null,2))
 lines.push('| ['+title+']('+link+') | '+hits+'/'+count+' | '+(100*hits/count).toFixed(2)+'% |')
}
assert.equal(seen.size,477)
await writeFile(path.join(reportRoot,'checks.json'),JSON.stringify({hash,all},null,2))
const doc=['# 100 件商品测试集 · '+base,'','核对 8 个文件、477 个唯一用例 ID、100 个在库商品。各行链接为原始记录，最终判定见 [逐项检查及测试集 SHA-256](checks.json)。','','| 模块 | 通过 / 执行 | 比例 |','|---|---:|---:|',...lines,'',
'## 口径','',
'- 意图要求路由、细分类别同时正确。两组共 131 条。新版修改了旧标签和部分问句，和 V1 分数不能直接比较。',
'- RAG 每件商品对应三条不同问句。命中任一目标商品或知识片段即通过。图片检索用库内原图查自身，只验证索引和链路。',
'- 对话图片检查同时要求图片工具首位命中和回答中有目标商品 ID 或可识别名称。原始对话文件只记录公开回答中的 ID 检查，最终以 checks.json 的工具追踪及名称核验为准。',
'- 每条对话使用独立账号。加购、修改和删除核对购物车状态。结算只测试空车拦截，不覆盖真实下单。开放式 8 条是冒烟检查，部分仅验证正常回复。关键词和规则通过不能保证整段回答正确。',
'- 无库存样本故意使用库外品类。未命中和业务分类错误保留原判。','','## 未通过项','','| 用例 | 问句 | 预期 → 实际或失败项 |','|---|---|---|',...failures]
await writeFile(path.join(reportRoot,'report.md'),doc.join('\n')+'\n')
console.log(lines.join('\n'),failures.length)

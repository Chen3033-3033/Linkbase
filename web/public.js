const datasets={study:JSON.parse(document.getElementById('snapshot').textContent),models:JSON.parse(document.getElementById('models').textContent)}
export async function api(path,payload){
  const snapshot=datasets[payload.db]
  if(path==='/api/schema')return snapshot.schema
  if(path==='/api/health')return snapshot.health
  if(path==='/api/query' && snapshot.unused[payload.sql])return snapshot.unused[payload.sql]
  if(path!=='/api/table')throw Error('此展示檔僅提供公開研究資料。')
  const {table,match,search,page,size,sort,desc}=payload
  const {columns,rows}=snapshot.tables[table]
  const needle=search.toLowerCase()
  const filtered=rows.filter(row=>Object.entries(match).every(([key,value])=>row[columns.indexOf(key)]===value)&&row.some(cell=>String(cell??'').toLowerCase().includes(needle)))
  if(sort){
    const index=columns.indexOf(sort)
    const compare=new Intl.Collator('zh-Hant',{numeric:true}).compare
    filtered.sort((a,b)=>compare(a[index],b[index])*(desc?-1:1))
  }
  return {columns,rows:filtered.slice((page-1)*size,page*size),total:filtered.length}
}
export function sqlPage({main,el,button,heading,download,makeGrid,db}){
  const snapshot=datasets[db]
  heading('SQL 範例','選擇範例，查看建立展示檔時由 SQLite 執行的查詢結果。')
  const inputs=el('section','data-box editor'),bar=el('div','tablebar')
  const selector=el('select')
  selector.setAttribute('aria-label','切換查詢範例')
  snapshot.examples.forEach(({title},i)=>selector.add(new Option(title,i)))
  bar.append(selector,el('span','example-tag','唯讀快照'))
  const code=el('pre','example-code')
  const out=el('section','data-box output')
  inputs.append(bar,code)
  main.append(inputs,out)
  function show(){
    const {title,sql,data}=snapshot.examples[Number(selector.value)]
    code.textContent=sql
    const tools=el('div','tablebar')
    tools.append(el('strong','',data.rows.length+' 筆結果'),button('匯出結果','save',()=>download(data,title)))
    out.replaceChildren(tools,makeGrid(data,false))
  }
  selector.onchange=show
  show()
}
export function research({main,el,button,heading,download}){
  const $=s=>document.querySelector(s)
  const repo='https://github.com/Chen3033-3033/Linkbase'
  const records=JSON.parse($('#evidence').textContent), topics=JSON.parse($('#topics').textContent)
  const countLang=rows=>new Set(rows.map(r=>r.code)).size
  const verified=records.filter(r=>r.status==='已核對')
  const external=(text,href,cls='inline')=>{
    const a=el('a',cls,text)
    if(/^https?:\/\//i.test(href))a.href=href
    a.target='_blank'
    a.rel='noopener noreferrer'
    return a
  }
  const h=heading('跨國工具比較',countLang(records)+' 種搜尋語言 · '+records.length+' 筆案例。已開啟原文核對 '+countLang(verified)+' 種語言，另有 '+(records.length-verified.length)+' 筆僅見搜尋摘要。')
  h.append(external('比較方法與 SQL ↗',repo+'/tree/main/research'))
  const start=el('section','local-run'), caption=el('div'), commands=el('div','quick-command')
  caption.append(el('h2','','在本機試跑 SQLite'),el('p','sub','解壓原始碼後，在專案目錄用 Python 3.12 執行。這裡只展示公開資料。'))
  caption.append(external('下載原始碼 ZIP',repo+'/archive/refs/heads/main.zip','action main'),external('查看測試紀錄 ↗',repo+'/actions/workflows/backend.yml'))
  const options=el('div','example-options')
  const script=el('code'), hint=el('p','sub')
  for(const [name,cmd,note] of [
    ['跨表查詢','demo','用虛構的四張表算出每位顧客的消費金額。'],
    ['檔案檢查','inspect research/cases.csv','查看分隔符號、缺值筆數和前三筆資料。'],
    ['整批試匯','validate research/config.json --json','檢查案例、語言和功能之間的外鍵，輸出 JSON 報告。']
  ]){
    const btn=button(name,null,()=>{
      for(const b of options.children)b.setAttribute('aria-pressed',String(b===btn))
      script.textContent='python -X utf8 database.py '+cmd
      hint.textContent=note
    },'example-option')
    options.append(btn)
  }
  options.firstChild.click()
  commands.append(options,script,hint)
  start.append(caption,commands)
  const section=el('section','comparison')
  const controls=el('div','compare-controls')
  const input=el('input')
  input.type='search'
  input.placeholder='搜尋語言、地區、產品或功能'
  input.setAttribute('aria-label',input.placeholder)
  const filter=(label,entries)=>{
    const select=el('select')
    select.setAttribute('aria-label',label)
    for(const [value,label] of entries)select.add(new Option(label,value))
    return select
  }
  const topic=filter('功能分類',[['','全部功能'],...Object.entries(topics)])
  const status=filter('查證狀態',[['已核對','已核對原文'],['','全部來源'],['僅摘要','僅搜尋摘要']])
  const count=el('span','compare-total')
  count.setAttribute('role','status')
  const list=el('div','case-list')
  let shown
  const save=button('匯出 CSV','save',()=>download({
    columns:['語言','地區','產品或機構','主要功能','功能摘要','查證狀態','原文網址','搜尋詞'],
    rows:shown.map(r=>[r.lang,r.region,r.tool,topics[r.tag],r.finding,r.status,r.url,r.query])
  },'Linkbase_功能比較'))
  function refresh(){
    const q=input.value.trim().toLocaleLowerCase()
    shown=records.filter(r=>(!topic.value||r.tag===topic.value)&&(!status.value||r.status===status.value)&&
      [r.region,r.lang,r.code,r.tool,r.query,r.finding,topics[r.tag]].join(' ').toLocaleLowerCase().includes(q))
    count.textContent=shown.length+' 筆 · '+countLang(shown)+' 種語言'
    save.disabled=shown.length===0
    list.replaceChildren()
    if(!shown.length){
      const empty=el('div','compare-empty','找不到符合條件的案例。')
      empty.append(button('清除篩選',null,()=>{input.value=topic.value=status.value='';refresh();input.focus()},'inline'))
      list.append(empty)
      return
    }
    for(const r of shown){
      const row=el('article','case-row'),who=el('div'),what=el('div')
      const source=external(r.tool+' ↗',r.url,'case-link')
      who.append(source,el('p','sub',r.region+' · '+r.lang))
      const details=el('details')
      const term=el('bdi','',r.query)
      term.lang=r.code
      details.append(el('summary','','查看搜尋詞'),term)
      what.append(el('p','',r.finding),details)
      const tags=el('div','case-tags')
      tags.append(el('span','',topics[r.tag]))
      if(r.status==='僅摘要')tags.append(el('small','','僅搜尋摘要'))
      row.append(who,tags,what)
      list.append(row)
    }
  }
  controls.append(input,topic,status,count,save)
  input.oninput=topic.onchange=status.onchange=refresh
  section.append(controls,list)
  main.append(start,section)
  refresh()
}

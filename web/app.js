import {workspace,tools} from './desk.js'
const offline=!!document.getElementById('snapshot')
const preview=offline?await import('./public.js'):null
const $ = s => document.querySelector(s)
const el = (tag,cls='',txt='') => {
  const node=document.createElement(tag)
  if(cls)node.className=cls
  node.textContent=txt
  return node
}
const paths={
  db:'M3 5a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0M3 5v14a9 3.5 0 0 0 18 0V5M3 12a9 3.5 0 0 0 18 0',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  table:'M3 4h18v16H3zM3 9h18M3 14.5h18M9 9v11',
  graph:'M3 3h7v6H3zM14 15h7v6h-7zM6.5 9v7q0 2 2 2h5.5M10 6h5q2 0 2 2v2',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  shield:'M12 2 3.7 5v6.5q.5 7 8.3 10.5 7.8-3.5 8.3-10.5V5zM8.5 12l2.4 2.4 4.8-5',
  right:'M9 6l6 6-6 6',left:'M15 6l-6 6 6 6',down:'M6 9l6 6 6-6',
  upload:'M12 16V3m-5 5 5-5 5 5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  save:'M12 3v13m-5-5 5 5 5-5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  refresh:'M20 10a8.5 8.5 0 1 0-1.5 7M20 4v6h-6',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
  x:'M6 6l12 12M18 6 6 18',bars:'M3 6h18M3 12h18M3 18h18',
  sort:'m8 9 4-4 4 4m-8 6 4 4 4-4',up:'M12 20V4m-6 6 6-6 6 6',
  link:'M10 14a5 5 0 0 0 7.2.1l3.1-3.2a5 5 0 0 0-7.1-7.1L11 6M14 10a5 5 0 0 0-7.2-.1L3.7 13a5 5 0 0 0 7.1 7.1L13 18',
  key:'M13 8a5 5 0 1 0 10 0 5 5 0 1 0-10 0M14 11 3 22M5 20l-2-2M8 17l-2-2',
  columns:'M3 4h18v16H3zM9 4v16M15 4v16',run:'M6 4v16l14-8z',
  eye:'M2 12Q12-3 22 12 12 27 2 12M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  arrow:'M5 12h14m-6-6 6 6-6 6',external:'M14 4h6v6M20 4 9 15M10 5H4v15h15v-6',
  check:'M4 12l5 5L20 6',more:'M5 7h14M5 12h14M5 17h14',
  book:'M4 4h11l5 5v11H4zM15 4v6h5M8 13h8M8 16h5',
}
function icon(key){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  svg.classList.add('ico')
  const path=document.createElementNS(svg.namespaceURI,'path')
  path.setAttribute('d',paths[key])
  svg.append(path)
  return svg
}
function button(label,key,action,cls='action'){
  const b=el('button',cls,label)
  if(key)b.prepend(icon(key))
  b.onclick=action
  return b
}
function tool(label,key,action){
  const b=button('',key,action,'tool')
  b.title=label
  b.setAttribute('aria-label',label)
  return b
}
document.querySelectorAll('[data-icon]').forEach(n=>n.prepend(icon(n.dataset.icon)))
async function api(path,payload){
  if(offline)return preview.api(path,payload)
  const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(60000)})
  const data=await res.json()
  if(!res.ok)throw Error(data.error||'讀取資料失敗')
  return data
}
let timer
function notice(text){
  clearTimeout(timer)
  $('#notice').textContent=text
  $('#notice').hidden=false
  timer=setTimeout(()=>$('#notice').hidden=true,4600)
}
const main=$('#main'),select=$('#db'),detail=$('#detail')
let db='main',schema,tab='browse',table='',panel='rows',epoch=0,request=0
let args,searchTimer
const drafts={}
const trail=[]
const localTables=()=>schema.tables.filter(t=>t.kind==='data')
const info=()=>schema.tables.find(t=>t.name===table)
const active=(b,on)=>b.setAttribute('aria-pressed',String(on))
const errorText=err=>err.name==='TimeoutError'?'等候逾時，請重新整理確認目前資料。':err.message
function menu(open){
  document.body.classList.toggle('withmenu',open)
  $('#right').inert=open
  $('#openMenu').setAttribute('aria-expanded',String(open))
  if(open)$('#closeMenu').focus()
}
matchMedia('(max-width:900px)').addEventListener('change',()=>menu(false))
$('#openMenu').onclick=()=>menu(true)
$('#closeMenu').onclick=$('.backdrop').onclick=()=>{menu(false);$('#openMenu').focus()}
select.onchange=()=>loadDB(select.value)
if(!offline)$('#refresh').onclick=()=>loadDB(db,true)
async function startImport(){
  try{
    const {openImport}=await import('./import.js')
    if(document.querySelector('.db-import[open]'))return
    openImport({api,onSuccess:()=>{notice('匯入完成，已切換到我的資料庫');loadDB('main')}})
  }catch(e){notice(errorText(e))}
}
if(!offline)$('#upload').onclick=startImport
document.querySelectorAll('nav [data-tab]').forEach(b=>b.onclick=()=>go(b.dataset.tab))
document.addEventListener('keydown',e=>{
  if(document.querySelector('dialog[open]'))return
  if(e.key==='Escape'&&document.body.classList.contains('withmenu'))$('#closeMenu').click()
  if((e.ctrlKey||e.metaKey)&&e.key==='Enter'&&$('#execute')){$('#execute').click();e.preventDefault()}
  if(e.key==='/'&&$('#search')&&!e.target.matches('input,textarea,select')){e.preventDefault();$('#search').focus()}
})
function nav(){
  for(const b of document.querySelectorAll('nav [data-tab]')){
    active(b,b.dataset.tab===tab)
    if(b.dataset.tab===tab)$('#crumbPage').textContent=b.textContent
  }
  const tree=$('#tables')
  tree.replaceChildren()
  for(const [kind,title] of [['data','資料表'],['meta','系統資料表'],['view','檢視表']]){
    const items=schema.tables.filter(t=>t.kind===kind)
    const details=el('details')
    details.open=kind==='data'||items.some(t=>t.name===table)
    const h=el('summary','',title)
    h.append(el('span','count',items.length),icon('down'))
    details.append(h)
    for(const t of items){
      const b=button('',kind==='view'?'eye':'table',()=>go('browse',t.name),'tablelink')
      b.append(el('span','tname',t.name),el('span','num',t.count.toLocaleString()))
      b.title=t.name
      active(b,t.name===table&&tab==='browse')
      details.append(b)
    }
    if(!items.length)details.append(el('div','none','尚未匯入'))
    tree.append(details)
  }
}
async function loadDB(name,keep=false,initial=false){
  const version=++epoch
  ++request
  menu(false)
  db=name
  select.value=db
  $('#crumbDB').textContent=select.selectedOptions[0].text
  $('#connection').textContent='讀取中'
  clearTimeout(searchTimer)
  $('#tables').replaceChildren()
  main.replaceChildren(el('p','quiet','正在讀取資料庫…'))
  schema=null
  try{
    const s=await api('/api/schema',{db})
    if(version!==epoch)return
    schema=s
    $('#connection').textContent=offline?'公開資料副本':'本機已連線'
    if(!keep||!info()){
      table=(db==='study'?'研究來源':db==='demo'?'顧客':localTables()[0]?.name)||''
      keep=false
    }
    let view=keep?tab:(initial||offline)?'desk':'browse'
    if(offline&&initial&&['#research','#browse'].includes(location.hash))view=location.hash.slice(1)
    go(view,table,keep)
  }catch(e){
    if(version!==epoch)return
    $('#connection').textContent='無法連線'
    main.replaceChildren(el('p','warning',errorText(e)),button('重新連線','refresh',()=>loadDB(db)))
  }
}
let toolMode='ask',saving=false
async function manage(action,params,message){
  if(offline||db!=='main'||saving||!confirm(message))return
  const previous=epoch
  saving=true
  const pane=$('.workspace')
  pane.inert=true
  notice('正在處理，請稍候…')
  try{
    const data=await api('/api/'+action,{db:action==='merge'?undefined:db,confirm:true,...params})
    const feedback={models:'已安裝 25 張模型表',snapshot:'已建立快照 '+data.version,
      restore:'已另存至資料庫目錄：'+data.file,'index-text':'已建立全文索引',
      merge:'已更新 '+data.changed+' / '+data.received+' 筆，快照 '+data.snapshot}
    if(previous===epoch){
      if(action==='merge')table=params.table
      if(action==='snapshot'){toolMode='history';table=$('.modebar select')?.value||table}
      if(action==='index-text'){table=params.table;toolMode='search'}
      if(action==='models')tab='desk'
      if(action==='merge')tab='browse'
      if(action!=='restore'&&action!=='index-text')await loadDB('main',true,action==='models')
    }
    notice(feedback[action])
  }catch(e){
    notice(e.name==='TimeoutError'||e.name==='TypeError'?'未收到結果，請重新整理後確認，避免重複送出。':errorText(e))
  }finally{saving=false;pane.inert=false}
}
function go(view,name=table,keep=false,mode='ask'){
  if(!schema)return
  const moveFocus=document.activeElement.closest('#sidebar, #detail, #main')
  ++epoch
  ++request
  clearTimeout(searchTimer)
  menu(false)
  if(detail.open)detail.close()
  tab=view
  table=name
  if(!keep){
    trail.length=0
    panel='rows'
    args={page:1,size:25,search:'',sort:'',desc:false,match:{}}
  }
  nav()
  main.replaceChildren()
  main.scrollTop=0
  if(moveFocus)main.focus({preventScroll:true})
  const ui={main,el,icon,button,heading,go,db,schema,tables:localTables(),offline,manage,table,api,download,makeGrid}
  if(view==='desk')workspace(ui)
  if(view==='tools'){
    if(!keep)toolMode=mode
    tools({...ui,mode:toolMode})
  }
  if(view==='research'&&offline)preview.research(ui)
  if(view==='browse')browse()
  if(view==='health')health()
  if(view==='sql')offline?preview.sqlPage(ui):sqlPage()
  if(view==='graph'){
    const top=heading('關聯圖','選取資料表即可瀏覽內容')
    if(!offline)top.append(button('匯出 Mermaid','save',async()=>{
      try{
        const result=await api('/api/er',{db})
        if(top.isConnected)saveFile(result.mermaid,'text/plain','Linkbase.mmd')
      }catch(e){notice(errorText(e))}
    }))
    const canvas=el('div','graph-area')
    main.append(canvas)
    import('./graph.js').then(({renderGraph})=>{
      if(canvas.isConnected)renderGraph(canvas,schema,n=>go('browse',n))
    }).catch(e=>canvas.replaceChildren(el('p','warning',errorText(e))))
  }
}
function heading(title,desc){
  const head=el('div','heading'),txt=el('div')
  txt.append(el('h1','',title),el('p','sub',desc))
  head.append(txt)
  main.append(head)
  return head
}
function browse(){
  const t=info()
  if(!t){
    const area=el('section','empty')
    area.append(icon('db'),el('h1','','建立你的第一張表'),el('p','sub','選取 CSV 或 Excel 檔案，預覽欄位並設定表格之間的關聯。'),
      button('匯入資料','upload',startImport),button('查看訂單範例','arrow',()=>loadDB('demo'),'inline'))
    main.append(area)
    return
  }
  const foreign=schema.links.filter(k=>[k.child,k.parent].includes(table))
  const previous=trail.at(-1)
  if(previous){
    const back=button('返回 '+previous.table,'left',()=>{
      trail.pop()
      args=previous.args
      panel='rows'
      go('browse',previous.table,true)
    },'inline return-table')
    main.append(back)
  }
  const h=heading(table,`${t.count.toLocaleString()} 筆資料　·　${t.columns.length} 個欄位　·　${foreign.length} 條關聯`)
  const tabs=el('div','switch')
  for(const [v,label,ico] of [['rows','資料','table'],['cols','欄位結構','columns']]){
    const b=button(label,ico,()=>{
      if(panel===v)return
      panel=v
      go('browse',table,true)
      $('.switchbtn[aria-pressed=true]').focus()
    },'switchbtn')
    active(b,panel===v)
    tabs.append(b)
  }
  if(db==='main'&&t.kind==='data'&&!offline)h.append(button('增量更新','upload',()=>go('tools',table,false,'merge')))
  h.append(tabs)
  if(panel==='cols')return columns(t,foreign)
  const wrap=el('section','data-box'),bar=el('div','tablebar')
  const finder=el('label','finder')
  const input=el('input')
  input.type='search'
  input.value=args.search
  input.id='search'
  input.name='search'
  input.autocomplete='off'
  input.placeholder='搜尋所有欄位…'
  input.setAttribute('aria-label','搜尋此表所有欄位')
  input.setAttribute('aria-keyshortcuts','/')
  finder.append(icon('search'),input,el('kbd','','/'))
  input.oninput=()=>{
    ++request
    args.search=input.value
    args.page=1
    exporter.disabled=true
    data.inert=true
    clearTimeout(searchTimer)
    searchTimer=setTimeout(fetchRows,240)
  }
  input.onkeydown=e=>{if(e.key==='Enter'){clearTimeout(searchTimer);fetchRows()}}
  const exporter=button('匯出本頁','save',null)
  exporter.id='export'
  exporter.disabled=true
  bar.append(finder,button('查看關聯','graph',()=>go('graph'),'action relate'),exporter)
  if(Object.keys(args.match).length){
    const badge=button(matchLabel(args.match),'x',()=>{args.match={};args.page=1;go('browse',table,true)},'filterbadge')
    badge.title='清除關聯篩選'
    badge.setAttribute('aria-label',badge.title+' '+badge.textContent)
    main.append(badge)
  }
  const data=el('div','results')
  data.id='data'
  wrap.append(bar,data)
  main.append(wrap)
  fetchRows()
}
function columns(t,links){
  const box=el('section','data-box structure')
  const grid=el('div','scroll')
  const fields=el('table','struct')
  const tr=fields.createTHead().insertRow()
  for(const label of ['欄位','型別','鍵值','參照'])tr.append(el('th','',label))
  const body=fields.createTBody()
  for(const c of t.columns){
    const row=body.insertRow()
    row.insertCell().textContent=c.name
    row.insertCell().textContent=c.type
    const badges=row.insertCell(),refs=row.insertCell()
    if(c.pk)badges.append(el('span','pill warm','主鍵 '+c.pk))
    for(const k of links.filter(k=>k.child===table&&k.columns.includes(c.name))){
      badges.append(el('span','pill blue','外鍵'))
      refs.append(button(k.parent+' · '+k.references[k.columns.indexOf(c.name)],'link',()=>go('browse',k.parent),'inline'))
    }
  }
  grid.append(fields)
  box.append(grid)
  main.append(box)
  const incoming=links.filter(k=>k.parent===table)
  if(incoming.length){
    const foot=el('div','incoming','參照此表')
    for(const k of incoming)foot.append(button(k.child+' · '+k.columns.join('、'),'link',()=>go('browse',k.child),'inline'))
    main.append(foot)
  }
}
function download(data,name){
  const escape=value=>{
    let s=String(value??'')
    if(typeof value==='string'&&/^\s*[=+\-@\t\r]/.test(s))s="'"+s
    return '"'+s.replaceAll('"','""')+'"'
  }
  const csv=[data.columns,...data.rows].map(r=>r.map(escape).join(',')).join('\r\n')
  saveFile('\uFEFF'+csv,'text/csv;charset=utf-8',name+'.csv')
}
function saveFile(content,type,name){
  const url=URL.createObjectURL(new Blob([content],{type}))
  const a=el('a')
  a.href=url
  a.download=name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),30000)
}
const matchLabel=match=>Object.entries(match).map(([k,v])=>k+' = '+v).join('、')
function showDetail(cols,row,title){
  const top=el('div','dialoghead'),h=el('h2','',title)
  h.id='detail-title'
  top.append(h,tool('關閉','x',()=>detail.close()))
  const list=el('dl')
  cols.forEach((key,i)=>{
    const dd=el('dd','',row[i]??'NULL')
    dd.dir='auto'
    if(db==='study'&&key==='網址'&&/^https?:\/\//.test(row[i])){
      const a=el('a','inline','開啟原始來源')
      a.href=row[i]
      a.target='_blank'
      a.rel='noreferrer noopener'
      a.append(icon('external'))
      dd.replaceChildren(a)
    }
    list.append(el('dt','',key),dd)
  })
  detail.replaceChildren(top)
  if(tab==='browse'){
    const targets=schema.links.filter(k=>k.child===table||k.parent===table)
    if(targets.length){
      const links=el('section','row-links')
      links.append(el('h3','','關聯資料'))
      for(const k of targets){
        const forward=k.child===table,linked=forward?k.parent:k.child
        const from=forward?k.columns:k.references,to=forward?k.references:k.columns
        const match=Object.fromEntries(to.map((key,i)=>[key,row[cols.indexOf(from[i])]]))
        const missing=Object.values(match).some(v=>v==null)
        const link=button('','link',()=>{
          trail.push({table,args})
          args={page:1,size:args.size,search:'',sort:'',desc:false,match}
          go('browse',linked,true)
        },'linked')
        const label=el('span')
        label.append(el('strong','',linked),el('small','',missing?'外鍵為空，無法對應':matchLabel(match)))
        link.disabled=missing
        link.append(label,el('span','relation-kind',forward?'此筆參照':'參照此筆'),icon('right'))
        links.append(link)
      }
      detail.append(links)
    }
  }
  detail.append(list)
  detail.showModal()
  detail.scrollTop=0
}
detail.onclick=e=>{if(e.target===detail&&e.clientX<detail.getBoundingClientRect().left)detail.close()}
function makeGrid(data,sortable){
  const scroll=el('div','scroll'),grid=el('table','records')
  const sources=sortable&&db==='study'&&table==='研究來源'
  grid.setAttribute('aria-label',sortable?table:'SQL 查詢結果')
  if(sources)grid.classList.add('sources')
  const visible=data.columns.map((_,i)=>i).filter(i=>!sources||i<5)
  const header=grid.createTHead().insertRow()
  for(const i of visible){
    const key=data.columns[i],th=el('th')
    if(sortable){
      const col=info().columns[i]
      const fk=schema.links.some(l=>l.child===table&&l.columns.includes(key))
      const btn=button(key,col.pk?'key':fk?'link':null,()=>{
        args.desc=args.sort===key?!args.desc:false
        args.sort=key;args.page=1
        fetchRows('.sortbtn',i)
      },'sortbtn')
      const direction=args.sort===key?(args.desc?'descending':'ascending'):'none'
      th.setAttribute('aria-sort',direction)
      btn.append(icon(direction==='none'?'sort':args.desc?'down':'up'))
      th.append(btn)
    }else th.textContent=key
    header.append(th)
  }
  const more=el('th','endcol')
  more.append(el('span','sr','詳細資料'))
  header.append(more)
  const body=grid.createTBody()
  for(const [i,row] of data.rows.entries()){
    const tr=body.insertRow()
    const n=(sortable?(args.page-1)*args.size:0)+i+1
    const open=()=>{
      tr.querySelector('button').focus({preventScroll:true})
      showDetail(data.columns,row,(sortable?table:'查詢結果')+'  /  第 '+n+' 筆')
    }
    tr.onclick=open
    visible.forEach(j=>{
      const key=data.columns[j],value=row[j],td=tr.insertCell()
      const val=el('span','value',value??'NULL')
      val.dir='auto'
      if(value===null)val.classList.add('null')
      else if(db==='study'&&key==='證據類型'){
        val.className='pill '+({'原廠文件':'violet','地方教材':'blue','機構實例':'green'}[value]||'')
      }else if(db==='study'&&key==='語言代碼')val.classList.add('iso')
      else if(sortable&&info().columns[j].pk)val.classList.add('pk')
      else if(typeof value==='number')val.classList.add('numeric')
      if(sources&&j===1)val.classList.add('org')
      if(sources&&j===4)td.className='longtext'
      td.title=String(value??'NULL')
      td.append(val)
    })
    const arrow=tool('查看第 '+n+' 筆','right',e=>{e.stopPropagation();open()})
    tr.insertCell().append(arrow)
  }
  scroll.append(grid)
  if(!data.rows.length){
    const filtered=sortable&&(args.search||Object.keys(args.match).length)
    const empty=el('div','no-results')
    empty.append(el('p','',!sortable?'查詢沒有傳回資料':filtered?'找不到符合條件的資料':'這張表還沒有資料'))
    if(filtered)empty.append(button(args.search?'清除搜尋':'清除關聯篩選','x',()=>{
      if(args.search){
        const input=$('#search')
        input.value=''
        input.focus()
        input.dispatchEvent(new Event('input'))
      }else $('.filterbadge').click()
    },'inline'))
    scroll.append(empty)
  }
  return scroll
}
async function fetchRows(focusSelector,index=0){
  const id=++request,box=$('#data'),exporter=$('#export')
  if(!box)return
  box.setAttribute('aria-busy','true')
  box.inert=true
  exporter.disabled=true
  try{
    const data=await api('/api/table',{db,table,...args})
    if(request!==id)return
    exporter.disabled=!data.rows.length
    exporter.onclick=()=>download(data,table+'_'+args.page)
    const footer=el('div','pager'),pages=Math.max(1,Math.ceil(data.total/args.size))
    const page=args.page
    const change=(n,focus)=>{args.page=n;fetchRows(focus)}
    const prev=tool('上一頁','left',()=>change(page-1,'.pager button:first-of-type'))
    const next=tool('下一頁','right',()=>change(page+1,'.pager button:last-of-type'))
    prev.disabled=page===1
    next.disabled=page>=pages
    const size=el('select')
    size.setAttribute('aria-label','每頁筆數')
    for(const count of [10,25,50,100])size.add(new Option(`每頁 ${count} 筆`,count))
    size.value=args.size
    size.onchange=()=>{args.size=Number(size.value);change(1,'.pager select')}
    const start=(args.page-1)*args.size
    const status=el('span','range',data.total?`${start+1}–${start+data.rows.length} ／ 共 ${data.total.toLocaleString()} 筆`:'0 筆資料')
    status.setAttribute('role','status')
    footer.append(status,size,prev,el('span','pnum',`${args.page} / ${pages}`),next)
    box.replaceChildren(makeGrid(data,true),footer)
    box.inert=false
    if(focusSelector&&document.activeElement===document.body){
      const target=box.querySelectorAll(focusSelector)[index]
      if(target?.disabled)footer.querySelector('button:enabled')?.focus()
      else target?.focus()
    }
  }catch(e){
    if(request!==id)return
    box.inert=false
    const warning=el('p','warning',errorText(e))
    warning.setAttribute('role','alert')
    box.replaceChildren(warning,button('重試','refresh',()=>fetchRows(),'inline'))
  }finally{if(request===id)box.removeAttribute('aria-busy')}
}
const quote=s=>'"'+s.replaceAll('"','""')+'"'
function sqlPage(){
  heading('SQL 查詢','唯讀模式　·　支援 SELECT 與 WITH，最多顯示 500 筆')
  const examples={}
  if(db==='study'){
    examples['依主題找來源']=`SELECT t.主題, l.語言, s.機構與地區, s.設計摘要, s.網址
FROM 設計主題 t
JOIN 來源主題 m ON m.主題代碼 = t.主題代碼
JOIN 研究來源 s ON s.來源編號 = m.來源編號
JOIN 語言檢索 l ON l.語言代碼 = s.語言代碼
WHERE t.主題 = '多對多'
ORDER BY s.來源編號;`
    examples['各語言的來源數']=`SELECT l.語言, COUNT(s.來源編號) AS 已核對來源
FROM 語言檢索 l LEFT JOIN 研究來源 s USING (語言代碼)
GROUP BY l.語言代碼 ORDER BY 已核對來源 DESC;`
  }
  if(db==='demo')examples['顧客訂單彙總']=`SELECT 顧客姓名, COUNT(DISTINCT 訂單.訂單編號) AS 訂單數,
       COALESCE(SUM(數量 * 成交單價), 0) AS 總金額
FROM 顧客 LEFT JOIN 訂單 USING (顧客編號)
LEFT JOIN 訂單明細 USING (訂單編號)
GROUP BY 顧客編號, 顧客姓名;`
  if(table)examples['選取目前資料表']=`SELECT * FROM ${quote(table)} LIMIT 100;`
  examples['查看外鍵']='SELECT * FROM 外鍵關聯 ORDER BY 子表, 外鍵編號, 欄位順序;'
  const editor=el('section','data-box editor'),bar=el('div','tablebar')
  const choose=el('select')
  choose.setAttribute('aria-label','載入範例查詢')
  choose.add(new Option('載入範例查詢',''))
  for(const name in examples)choose.add(new Option(name,name))
  const area=el('textarea')
  area.name='sql'
  area.autocomplete='off'
  area.value=drafts[db]??Object.values(examples)[0]
  area.setAttribute('aria-label','SQL 陳述式')
  area.spellcheck=false
  area.oninput=()=>drafts[db]=area.value
  choose.onchange=()=>{
    if(!choose.value)return
    area.value=examples[choose.value]
    area.oninput()
    choose.value=''
    area.focus()
  }
  const out=el('section','data-box output')
  out.setAttribute('aria-label','查詢結果')
  out.hidden=true
  let advise
  const run=button('執行查詢','run',async()=>{
    const sql=area.value
    run.disabled=true
    if(advise)advise.disabled=true
    out.hidden=false
    out.replaceChildren(el('p','quiet','查詢中…'))
    try{
      const result=await api('/api/query',{db,sql})
      if(!out.isConnected)return
      const line=el('div','tablebar')
      const status=el('strong','',`查詢結果　${result.rows.length} 筆${result.truncated?'（已達顯示上限）':''}`)
      status.setAttribute('role','status')
      line.append(status,button('匯出結果','save',()=>download(result,'查詢結果')))
      out.replaceChildren(line,makeGrid(result,false))
    }catch(e){
      const error=el('p','warning',errorText(e))
      error.setAttribute('role','alert')
      out.replaceChildren(error)
    }
    finally{run.disabled=false;if(advise)advise.disabled=false}
  },'action main')
  run.id='execute'
  bar.append(choose)
  if(db==='main'){
    advise=button('索引建議','key',async()=>{
      advise.disabled=run.disabled=true
      out.hidden=false
      out.replaceChildren(el('p','quiet','正在暫存副本比較查詢計畫…'))
      try{
        const report=await api('/api/advise',{db,sql:area.value})
        const lines=['原查詢計畫',...report.plan,'',report.suggestions.length?'候選索引（未套用）':'未找到改善計畫的單欄索引']
        for(const item of report.suggestions)lines.push(item.sql,...item.plan)
        out.replaceChildren(el('pre','query-text',lines.join('\n')))
      }catch(e){out.replaceChildren(el('p','warning',errorText(e)))}
      finally{advise.disabled=run.disabled=false}
    })
    bar.append(advise)
  }
  bar.append(el('kbd','','Ctrl + Enter'),run)
  editor.append(area,bar)
  main.append(editor,out)
}
async function health(){
  heading('資料檢查','核對檔案完整性、外鍵和每張表實際被引用的筆數')
  const loading=el('p','quiet','正在檢查資料庫與跨表關聯…')
  loading.setAttribute('role','status')
  main.append(loading)
  let result
  try{
    result=await api('/api/health',{db})
  }catch(e){
    if(!loading.isConnected)return
    loading.className='warning'
    loading.textContent=errorText(e)
    main.append(button('重新檢查','refresh',()=>go('health'),'inline'))
    return
  }
  if(!loading.isConnected)return
  loading.remove()
  const {issue,groups,coverage}=result
  const count=groups.flat().length
  const report=el('div','data-box report')
  function line(title,desc,ok){
    const section=el('section','testline')
    const text=el('div')
    text.append(el('h3','',title),el('p','sub',desc))
    section.append(el('span','pill '+(ok?'green':'warm'),ok?'通過':'待確認'),text)
    report.append(section)
  }
  line('檔案與外鍵完整性',issue||'SQLite 完整性檢查正常，已宣告的外鍵沒有違規紀錄。',!issue)
  if(count===25&&schema.tables.filter(t=>t.source?.file==='research/us-models.sql').length===25&&groups.length===22){
    line('內建模型分組','25 張表分屬 22 組獨立模型。不同主題之間沒有預設外鍵。',true)
  }else line('外鍵路徑連通性',count<2?'目前只有 '+count+' 張匯入表，尚無法驗證跨表關聯。':`共 ${count} 張表，依外鍵分成 ${groups.length} 組。`+(groups.length>1?'不同組之間沒有外鍵路徑。':'各表之間都有路徑，仍須核對鍵值的實際意義。'),count>=2&&groups.length===1)
  groups.forEach((group,i)=>{
    const div=el('div','incoming','第 '+(i+1)+' 組')
    for(const name of group)div.append(button(name,'table',()=>go('browse',name),'inline'))
    report.append(div)
  })
  main.append(report)
  if(coverage.length){
    const section=el('section','coverage')
    section.append(el('h2','','父表引用情形'),el('p','sub','每條關聯分開計算。同一筆被引用多次只計一次，未被引用的資料仍可保留。'))
    for(const item of coverage)section.append(coverageRow(item))
    main.append(section)
  }
  if(!offline)main.append(button('查看匯入清單','book',()=>go('browse','匯入清單')))
}
function coverageRow({child,parent,columns,references,total,unused,sql}){
  const entry=el('div','coverage-entry'),row=el('div','coverage-row')
  const source=el('div'),target=el('div')
  source.append(el('strong','',child),el('small','',columns.join('、')))
  target.append(el('strong','',parent),el('small','',references.join('、')))
  const stats=el('div','coverage-stats')
  const used=total-unused
  stats.append(el('span','',total?`已引用 ${used.toLocaleString()} / ${total.toLocaleString()} 筆`:'父表尚無資料'))
  if(total){
    const progress=el('progress')
    progress.max=total
    progress.value=used
    progress.setAttribute('aria-label',child+' 已引用的 '+parent+' 筆數')
    stats.append(progress)
  }
  row.append(source,icon('arrow'),target,stats)
  entry.append(row)
  if(!unused){
    row.append(el('span','covered',total?'已全部引用':'無資料'))
    return entry
  }
  const output=el('section','unused-output')
  output.hidden=true
  const label='查看未引用 '+unused.toLocaleString()+' 筆'
  const reveal=button(label,null,async()=>{
    output.hidden=!output.hidden
    reveal.setAttribute('aria-expanded',String(!output.hidden))
    reveal.textContent=output.hidden?label:'收合明細'
    if(output.hidden)return
    const loading=el('p','quiet','正在查詢…')
    loading.setAttribute('role','status')
    output.replaceChildren(loading)
    try{
      const data=await api('/api/query',{db,sql})
      if(!loading.isConnected)return
      const status=el('div','tablebar')
      status.append(el('strong','',parent+' · 未引用 '+data.rows.length+' 筆'+(data.truncated?'（已達顯示上限）':'')),
        button('匯出結果','save',()=>download(data,parent+'_未引用')))
      output.replaceChildren(status,makeGrid(data,false))
    }catch(e){loading.replaceWith(el('p','warning',errorText(e)))}
  },'inline')
  reveal.setAttribute('aria-expanded','false')
  row.append(reveal)
  entry.append(output)
  return entry
}
if(offline){
  loadDB(['#research','#browse'].includes(location.hash)?'study':'models',false,true)
}else{
  try{
    const res=await fetch('/api/info',{signal:AbortSignal.timeout(10000)})
    if(!res.ok)throw Error('無法取得資料庫清單')
    const {databases}=await res.json()
    for(const option of [...select.options])if(!databases.includes(option.value))option.remove()
    $('#upload').hidden=!databases.includes('main')
    loadDB(select.value,false,true)
  }catch(e){
    main.replaceChildren(el('p','warning',errorText(e)),button('重新連線','refresh',()=>location.reload()))
  }
}

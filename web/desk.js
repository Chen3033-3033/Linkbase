import {encode} from './import.js'

const labels = {
  acs_variable:'人口普查變數', agency_total:'機關支出', aqs_county:'空品監測區域', aqs_sample:'空氣品質觀測',
  aqs_site:'空品測站', authorship:'作者與作品', bank_snapshot:'銀行歷史紀錄', bea_parameter:'經濟統計參數',
  bls_value:'勞動統計', cdo_availability:'氣候測項', data_gov_record:'政府資料目錄', edgar_measure:'公司財報指標',
  eia_facet:'能源統計維度', fda_identifier:'藥品識別碼', fiscal_field:'財政欄位', food_data_type:'食品資料類型',
  fred_value:'經濟觀測版本', loc_item:'國會圖書館館藏', loc_resource:'數位館藏資源', ncbi_link:'文獻連結',
  park:'國家公園', scenario_revision:'地震情境版本', school_directory:'學校名錄', trial:'臨床試驗', water_series:'水文時間序列'
}
const keyNames = t=>t.columns.filter(c=>c.pk).sort((a,b)=>a.pk-b.pk).map(c=>c.name).join(' · ')
const title = t=>t.source?.file==='research/us-models.sql' ? labels[t.name] || t.name : t.name

export function workspace({main,el,icon,button,heading,go,db,schema,tables,offline,manage}){
  const head=heading('資料工作台',offline?(db==='models'?'22 組模型 · 使用虛構資料展示':'公開研究資料副本 · 僅供瀏覽與匯出'):'從表名、欄位或主鍵找到資料，再檢視與更新。')
  if(offline)head.append(button('跨國工具比較','book',()=>go('research'),'action main'))
  else if(db==='main'&&!tables.some(t=>t.source?.file==='research/us-models.sql'))
    head.append(button('安裝 25 張模型表','db',()=>manage('models',{},'安裝 25 張空表？若表名衝突將整批取消。')))
  const strip=el('div','summary-strip')
  const names=new Set(tables.map(t=>t.name))
  const links=schema.links.filter(l=>names.has(l.child)&&names.has(l.parent))
  for(const [key,label,n] of [['table','資料表',tables.length],['columns','欄位',tables.reduce((v,t)=>v+t.columns.length,0)],
      ['link','外鍵關聯',links.length],['db','資料筆數',tables.reduce((v,t)=>v+t.count,0)]]){
    const metric=el('div')
    metric.append(icon(key),el('span','',label),el('strong','',n.toLocaleString()))
    strip.append(metric)
  }
  const section=el('section','directory'), bar=el('div','directory-bar'), search=el('input')
  search.type='search'
  search.placeholder='搜尋表名或欄位'
  search.setAttribute('aria-label',search.placeholder)
  const filter=el('label','finder')
  filter.append(icon('search'),search)
  const count=el('span','sub')
  count.setAttribute('role','status')
  bar.append(el('h2','','資料表目錄'),count,filter,button('關聯圖','graph',()=>go('graph')))
  const list=el('div','directory-list')
  section.append(bar,list)
  main.append(strip,section)
  function render(){
    const q=search.value.trim().toLowerCase()
    const found=tables.filter(t=>[title(t),t.name,...t.columns.map(c=>c.name)].some(s=>s.toLowerCase().includes(q)))
    count.textContent=found.length+' 張'
    list.replaceChildren()
    if(!found.length){
      list.append(el('p','quiet',q?'找不到符合條件的表':'尚無資料表，可匯入檔案或安裝模型。'))
      if(q)list.append(button('清除搜尋','x',()=>{search.value='';render();search.focus()},'inline'))
      return
    }
    for(const t of found){
      const line=button('',null,()=>go('browse',t.name),'directory-row')
      const name=el('span','dir-name')
      name.append(el('strong','',title(t)))
      if(title(t)!==t.name)name.append(el('small','',t.name))
      const key=el('span','dir-key',keyNames(t)||'無主鍵')
      key.prepend(icon('key'))
      line.append(icon('table'),name,key,el('span','',t.columns.length+' 欄'),el('span','',t.count.toLocaleString()+' 筆'),icon('right'))
      list.append(line)
    }
  }
  search.oninput=render
  render()
}

export function tools({main,el,button,heading,db,table,tables,api,makeGrid,download,manage,mode}){
  heading('查詢與更新',db==='main'?'更新前會保留完整快照。':'此資料庫僅供讀取，切換到「我的資料庫」可管理資料。')
  if(!tables.length){main.append(el('p','quiet','請先匯入資料或在工作台安裝模型。'));return}
  const bar=el('div','modebar')
  const picker=el('select')
  picker.setAttribute('aria-label','目標資料表')
  for(const t of tables)picker.add(new Option(t.name,t.name))
  if(tables.some(t=>t.name===table))picker.value=table
  const tabs=el('div','switch')
  const area=el('section','task-area'),out=el('section','tool-output')
  out.setAttribute('aria-live','polite')
  bar.append(picker,tabs)
  main.append(bar,area,out)
  const items=[['ask','中文查詢'],['search','全文搜尋']]
  if(db==='main')items.push(['merge','增量更新'],['history','版本快照'])
  for(const [id,label] of items){
    const b=button(label,null,()=>{mode=id;render()},'switchbtn')
    b.dataset.mode=id
    tabs.append(b)
  }
  picker.onchange=render
  let seq=0
  async function run(action){
    const token=seq
    area.inert=true
    out.replaceChildren(el('p','quiet','處理中…'))
    try{
      const result=await action()
      if(token!==seq||!out.isConnected)return
      if(!result){out.replaceChildren();return}
      const header=el('div','tablebar')
      header.append(el('strong','',result.rows.length+' 筆結果 · 最多顯示 100 筆'),button('匯出結果','save',()=>download(result,'查詢結果')))
      out.replaceChildren(header)
      if(result.sql)out.append(el('pre','query-text',result.sql+'  '+JSON.stringify(result.params)))
      out.append(makeGrid(result,false))
    }catch(e){
      if(token===seq)out.replaceChildren(el('p','warning',e.message))
    }finally{if(token===seq)area.inert=false}
  }
  function render(){
    const token=++seq
    area.inert=false
    area.replaceChildren()
    out.replaceChildren()
    for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
    const name=picker.value,t=tables.find(item=>item.name===name)
    const row=el('div','task-row')
    if(mode==='ask'||mode==='search'){
      const ask=mode==='ask',input=el('input')
      input.type='search'
      input.placeholder=ask?'輸入中文問題':'輸入要比對的文字'
      input.setAttribute('aria-label',input.placeholder)
      const examples=el('div','samples')
      if(ask){
        const first=t.columns[0].name
        input.value=name+'有幾筆？'
        for(const q of [input.value,'列出 '+name,'查詢 '+name+'的'+first]){
          examples.append(button(q,null,()=>{input.value=q;input.focus()},'inline'))
        }
      }else if(db==='main'){
        examples.append(button('建立全文索引','columns',()=>manage('index-text',{table:name},'為 '+name+' 建立一次性 FTS5 索引？之後將自動同步。')))
      }
      const submit=button(ask?'執行查詢':'搜尋','search',()=>run(()=>api('/api/'+mode,ask?{db,question:input.value}:{db,table:name,term:input.value})),'action main')
      input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)submit.click()}
      row.append(input,submit)
      area.append(el('h2','',ask?'用中文查詢資料':'搜尋文字欄位'),row,examples,
        el('p','sub',ask?'支援列出、統計、加總。可加一個條件，例如「列出 顧客 姓名包含王」。':'三字以上需先建立全文索引。較短的詞會直接查表。'))
      return
    }
    if(mode==='merge'){
      const file=el('input'),sheet=el('input')
      file.type='file'
      file.accept='.csv,.tsv,.xlsx'
      file.setAttribute('aria-label','選擇增量檔')
      sheet.placeholder='Excel 工作表名稱'
      sheet.setAttribute('aria-label',sheet.placeholder)
      sheet.hidden=true
      file.onchange=()=>{sheet.hidden=!file.files[0]?.name.toLowerCase().endsWith('.xlsx')}
      const submit=button('核對更新','upload',()=>run(async()=>{
        const f=file.files[0]
        if(!f||(!sheet.hidden&&!sheet.value))throw Error('請選擇檔案，Excel 需填工作表名稱。')
        if(f.size>=24*1024**2)throw Error('請使用小於 24 MiB 的檔案。')
        const data={files:[await encode(f)],table:name}
        if(!sheet.hidden)data.sheet=sheet.value
        if(area.isConnected&&token===seq)await manage('merge',data,'將 '+f.name+' 寫入 '+name+'？相同主鍵會更新整列，空欄會清空原值。')
      }),'action main')
      row.append(file,sheet,submit)
      area.append(el('h2','','按主鍵更新 '+name),el('p','sub','主鍵　'+keyNames(t)),el('p','sub','需包含全部欄位，沒有列出的舊資料會保留。'),
        el('pre','query-text',t.columns.map(c=>c.name).join(', ')),row)
      return
    }
    const versions=el('select')
    versions.setAttribute('aria-label','選擇版本')
    area.append(el('h2','','歷史快照'),el('p','sub','每個版本包含整個資料庫。比較只檢查所選表，還原一律另存新檔。'),row)
    row.append(button('建立快照','save',()=>manage('snapshot',{},'儲存目前完整資料庫的副本？')))
    const status=el('p','sub','讀取版本中…')
    area.append(status)
    api('/api/history',{db}).then(data=>{
      if(token!==seq)return
      if(!data.versions.length){status.textContent='尚無歷史版本。';return}
      for(const v of data.versions)versions.add(new Option(v,v))
      status.textContent=data.versions.length+' 個版本，由新到舊。'
      row.append(versions,button('比較差異','columns',()=>run(async()=>{
        const d=await api('/api/changes',{db,version:versions.value,table:name})
        if(token===seq)status.textContent=name+'　新增 '+d.added+' 筆　修改 '+d.updated+' 筆　刪除 '+d.deleted+' 筆'
      })),button('另存還原檔','save',()=>manage('restore',{version:versions.value},'將此版本還原為新檔？正式庫將保持原狀。')))
      versions.onchange=()=>status.textContent='已切換版本，請重新比較。'
    }).catch(e=>{status.textContent=e.message})
  }
  render()
}

// Предпросмотр, навигация и восстановление поставки.
let historyStack=[], reviewMode=null, resumePoint=null, pendingSave=Promise.resolve(), rowPage=0
const modes={all:'Все строки',auto:'Автоматически',manual:'Вручную',saved:'Из памяти',many:'Несколько PN',none:'Без PN',real:'Невиртуальные',low:'Полнота ниже 80%',warning:'Предупреждения'}
for(const [id,name] of Object.entries(modes))$('viewFilter').add(new Option(name,id))

function engineering(raw){
  const [number,unit]=String(raw).split(' '), n=Number(number)
  const scales={
    'Ω':[[1e6,'МОм'],[1e3,'кОм'],[1,'Ом'],[.001,'мОм']],
    pF:[[1e12,'Ф'],[1e9,'мФ'],[1e6,'мкФ'],[1e3,'нФ'],[1,'пФ']],
    nH:[[1e9,'Гн'],[1e6,'мГн'],[1e3,'мкГн'],[1,'нГн']],
    Hz:[[1e9,'ГГц'],[1e6,'МГц'],[1e3,'кГц'],[1,'Гц']]
  }
  if(!n || !Object.hasOwn(scales,unit))return raw
  const [factor,label]=scales[unit].find(([v])=>Math.abs(n)>=v)||scales[unit].at(-1)
  return Number((n/factor).toPrecision(12)).toString().replace('.',',')+' '+label
}

function resolved(g){
  const manual=Object.hasOwn(choices,g.name)
  const codes=manual?[choices[g.name]].filter(Boolean):g.saved?[g.saved]:g.hits
  const status=manual?'manual':g.saved?'saved':codes.length>1?'many':codes.length?'auto':'none'
  return {codes,status,score:g.scores[codes[0]]}
}
function currentStats(){
  const s={total:job.stats.total,one:0,none:0,many:0,remembered:0}
  for(const g of job.groups){
    const {codes,status}=resolved(g)
    s[codes.length>1?'many':codes.length?'one':'none']+=g.rows.length
    if(status==='saved')s.remembered+=g.rows.length
  }
  return s
}
function initPreview(state={}){
  historyStack=[]
  rowPage=state.page||0
  resumePoint=state.point
  $('viewFilter').value=state.filter||'all'
  $('rowSearch').value=state.query||''
  $('autosave').textContent='Сессия сохранена на этом компьютере'
}
function drawPreview(){
  const mode=$('viewFilter').value, query=$('rowSearch').value
  const rows=[]
  for(const g of job.groups){
    const {codes,status,score}=resolved(g)
    if(mode!=='all' && mode!==status && !(mode==='real'&&codes.some(k=>!/^(24|29)/.test(k))) &&
       !(mode==='low'&&score!=null&&score<80) && !(mode==='none'&&!codes.length) &&
       !(mode==='warning'&&(g.warning||g.missing||needsWarning(g))))continue
    if(query&&!termsMatch(query,[g.name,...codes,...codes.map(k=>job.catalog[k])].join(' ')))continue
    for(const row of g.rows)rows.push({row,g,codes,status,score})
  }
  rows.sort((a,b)=>a.row-b.row)
  const size=Number($('pageSize').value)
  rowPage=Math.max(0,Math.min(rowPage,Math.ceil(rows.length/size)-1))
  $('preview').replaceChildren()
  for(const {row,g,codes,status,score} of rows.slice(rowPage*size,(rowPage+1)*size)){
    const tr=el($('preview'),'tr','')
    el(tr,'td',row+(g.quantity?.[row]?' · кол-во '+g.quantity[row]:''))
    const title=el(tr,'td',g.name)
    if(g.warning||g.missing)el(title,'div',g.warning||'PN отсутствует в базе','warn')
    const code=el(tr,'td',codes.slice(0,3).join(', ')+(codes.length>3?' … +'+(codes.length-3):'')||'—')
    code.title=codes.map(k=>k+' · '+job.catalog[k]).join('\n')
    const exact=status==='auto' && g.nameMatches?.[codes[0]]
    el(tr,'td',exact || (status==='auto'&&g.preferred?'★ Предпочтительный':modes[status]),status)
    el(tr,'td',score==null?'—':(codes.length>1?'до ':'')+score+'%')
    el(el(tr,'td',''),'button','Проверить').onclick=()=>{
      list=[g];pos=0;reviewMode=null;showGroup()
    }
  }
  $('rowPage').textContent=rows.length?'Страница '+(rowPage+1)+' из '+Math.ceil(rows.length/size)+' · Строк '+rows.length:'Нет строк'
  $('rowPrev').disabled=!rowPage
  $('rowNext').disabled=(rowPage+1)*size>=rows.length
}
function saveProgress(next){
  if(next!=null)resumePoint=reviewMode!=null&&next<list.length?{mode:reviewMode,pos:next}:null
  const state={action:'progress',token:job.token,choices:{...choices},filter:$('viewFilter').value,
    query:$('rowSearch').value,page:rowPage,point:resumePoint}
  $('autosave').textContent='Сохранение…'
  pendingSave=pendingSave.then(()=>api(state)).then(()=>{
    $('autosave').textContent='Сессия сохранена'
  }).catch(e=>{$('autosave').textContent='Не удалось сохранить сессию. '+e.message})
}
for(const [key,delta] of [['rowNext',1],['rowPrev',-1],['viewFilter',0],['rowSearch',0]]){
  $(key)[delta?'onclick':'oninput']=()=>{rowPage=delta?rowPage+delta:0;drawPreview();saveProgress()}
}
async function sessionInfo(){
  const info=await api({action:'session'})
  if(!info.filename||job)return
  $('sessionTitle').textContent=info.filename+(info.stale?' · База изменилась. Нужен новый подбор.':' · Новый подбор заменит эту сессию.')
  $('sessionBox').hidden=false
  $('resume').disabled=info.stale
  $('discard').onclick=async()=>{
    if(!confirm('Удалить локальную сессию? Запомненные решения сохранятся.'))return
    await api({action:'discard',token:info.token})
    $('sessionBox').hidden=true
  }
  $('resume').onclick=()=>busy(async()=>{
    job=await api({action:'resume',token:info.token})
    $('pnMode').value=job.pnMode
    $('exactName').checked=job.exactName
    layout=job.column.startsWith('@pn:')?JSON.parse(job.column.slice(4)):null
    $('column').value=layout?'':job.column
    $('layoutTitle').textContent=layout?.sheet||''
    fileName=job.filename.replace(/\.xlsx$/i,'')+'_PN.xlsx'
    choices=Object.assign(Object.create(null),job.state.choices)
    initPreview(job.state)
    summary()
    $('sessionBox').hidden=true
    $('result').hidden=false
    $('message').textContent='Продолжение работы · '+job.filename
    if(resumePoint)review(resumePoint.mode)
  })
}
$('why').ontoggle=async()=>{
  if(!$('why').open)return
  const name=list[pos].name, box=$('explanation')
  box.textContent='Сверка…'
  try{
    const data=await api({action:'explain',name,token:job.token})
    if(list[pos].name!==name)return
    box.replaceChildren()
    specs(box,{specs:data.query})
    for(const step of data.steps)el(box,'div',step)
    if(data.near.length)el(box,'b','Отклонённые варианты · только для проверки')
    for(const hit of data.near)el(box,'div',hit.pn+' · '+hit.score+'% · '+Object.entries(hit.diff).map(([k,v])=>
      labels[k]+' ('+displayValue(data.query[k])+' → '+displayValue(v)+')').join(', '))
  }catch(e){box.textContent=e.message}
}

$('resolve').addEventListener('keydown',e=>{
  if(e.altKey||e.metaKey||e.isComposing||$('resolve').inert)return
  const typing=e.target.matches('input:not([type=checkbox]),textarea,select,[contenteditable=true]')
  const buttons=[...$('options').querySelectorAll('button')]
  const i=buttons.indexOf(document.activeElement)
  if(e.ctrlKey&&e.code==='KeyF'){$('manual').focus();$('manual').select()}
  else if(e.key==='Escape'&&e.target===$('manual')){
    $('manual').value=''
    options()
    const target=$('options').querySelector('button')||$('original')
    target.focus()
  }
  else if(typing)return
  else if(e.ctrlKey&&e.code==='KeyZ'){
    if(historyStack.length){
      const [name,old]=historyStack.pop()
      if(old===undefined)delete choices[name];else choices[name]=old
      const n=list.findIndex(g=>g.name===name)
      if(n>=0)pos=n
      summary();showGroup();saveProgress(pos)
    }
  }else if(e.ctrlKey)return
  else if(e.key==='ArrowLeft')$('back').click()
  else if(e.key==='ArrowRight')$('skip').click()
  else if(e.key===' ')$('remember').checked=!$('remember').checked
  else if(/^[1-9]$/.test(e.key))buttons[Number(e.key)-1]?.click()
  else if(e.key==='ArrowDown')buttons[Math.min(buttons.length-1,i+1)]?.focus()
  else if(e.key==='ArrowUp')buttons[i<=0?0:i-1]?.focus()
  else return
  e.preventDefault()
})

initCatalog()
sessionInfo().catch(e=>$('message').textContent=e.message)

// Дополнительные режимы открываются поверх текущей позиции.
let mandatory={},layout=null
const aux=$('aux'), bodyBox=$('auxBody')
function panel(title){
  $('auxTitle').textContent=title
  bodyBox.replaceChildren()
  if(!aux.open)aux.showModal()
  return bodyBox
}
function button(parent,text,fn){
  const b=el(parent,'button',text)
  b.onclick=async()=>{try{await fn()}catch(e){el(bodyBox,'p',e.message,'warn')}}
  return b
}
function selectIn(parent,label,values){
  const s=el(el(parent,'label',label),'select','')
  for(const [v,t] of values)s.add(new Option(t,v))
  return s
}
function toggle(parent,label,checked=false){
  const c=el(el(parent,'label',label,'check'),'input','')
  c.type='checkbox';c.checked=checked
  return c
}
function grid(parent,columns){
  const table=el(el(parent,'div','','scrollBox'),'table','')
  const head=el(el(table,'thead',''),'tr','')
  for(const name of columns)el(head,'th',name)
  return el(table,'tbody','')
}
function markingParts(box,diff){
  const [a,b]=[0,1].map(i=>diff.map(x=>x[i]).join(''))
  if(a===b)return
  let n=0
  while(n<Math.min(a.length,b.length)&&a[n]===b[n])n++
  const rules=[[/^(TPS2065)(DBV)(R|T)$/,'корпус DBV · разная упаковка'],
    [/^(LM358)(D)(R?)$/,'корпус D · разный суффикс упаковки'],
    [/^(STM32F103)(C)(8|B)(T6)$/,'разный код объёма Flash']]
  let msg='Общая часть '+(a.slice(0,n)||'—')+' · различие с позиции '+(n+1)
  for(const [rx,hint] of rules)if(rx.test(a)&&rx.test(b))msg=a.match(rx)[1]+' · '+hint
  if(/^74HC(T)?\d/.test(a)&&/^74HC(T)?\d/.test(b)&&a.startsWith('74HCT')!==b.startsWith('74HCT'))msg='Разные серии HC и HCT'
  el(box,'small',msg+' · проверьте исполнение').style.gridColumn='1/-1'
}
function sideCard(tr,item){
  $('side').hidden=false
  $('sideBody').replaceChildren()
  specs($('sideBody'),item,true)
  editLink($('sideBody'),item.pn)
  for(const row of $('rows').children)row.classList.toggle('activeRow',row===tr)
  button($('sideBody'),'Похожие',()=>reset(item.specs?.marking||item.name))
}
$('sideClose').onclick=()=>{$('side').hidden=true}
$('sideMode').onchange=()=>{if(!$('sideMode').checked)$('side').hidden=true;else $('rows').firstElementChild?.focus()}
function renderQueue(){
  const queue=$('queue')
  queue.replaceChildren()
  if(!$('resolve').classList.contains('wide'))return
  const meter=el(queue,'progress','')
  meter.max=list.length;meter.value=pos+1
  list.forEach((g,i)=>{
    const b=button(queue,(Object.hasOwn(choices,g.name)?'✓ ':'')+g.rows[0]+' · '+g.name,()=>{pos=i;showGroup();saveProgress(pos)})
    if(i===pos)b.className='primary'
  })
  requestAnimationFrame(()=>queue.querySelector('.primary')?.scrollIntoView({block:'nearest'}))
}
$('wide').onclick=()=>{
  $('wide').textContent=$('resolve').classList.toggle('wide')?'Обычное окно':'На весь экран'
  renderQueue()
}
$('resolve').addEventListener('close',()=>{$('resolve').classList.remove('wide');$('wide').textContent='На весь экран'})
$('fullscreen').onclick=()=>{
  list=job.groups;pos=0;reviewMode=null
  if(!list.length)return
  $('resolve').classList.add('wide');$('wide').textContent='Обычное окно';showGroup()
}

async function inspect(search){
  const g=list[pos], query=g.query, kind=query.kind||null
  const box=panel(search?'Расширенный поиск':'Сравнение кандидатов')
  el(box,'p',g.name)
  const codes=[...new Set([...g.hits,...(g.suggestions||[]).map(x=>x.pn),g.saved,choices[g.name]].filter(Boolean))]
  const data=await api({action:'inspect',kind,codes})
  if(!aux.open)return
  const controls=el(box,'div','','tools')
  const only=toggle(controls,'Только отличия')
  const filters=el(box,'div','','tools')
  const disable=el(box,'div','','tools')
  const output=el(box,'div','')
  if(!kind)el(box,'small','Тип не определён. Для поиска по всей базе используйте поле ручного поиска.')
  const fields=Object.keys(query).filter(k=>k!=='kind')
  const checks={}
  const same=(x,y)=>displayValue(x)===displayValue(y)
  const pool=Object.keys(data).filter(code=>!kind||data[code].kind===kind)
  const virtual=search?toggle(controls,'Учитывать фильтр PN',true):null
  function draw(){
    output.replaceChildren();disable.replaceChildren()
    const active=fields.filter(k=>checks[k]?.checked)
    const eligible=pool.filter(code=>!virtual?.checked||!outsidePNMode(code))
    const find=keys=>eligible.filter(code=>keys.every(k=>same(data[code][k],query[k])))
    const found=search?find(active):codes
    if(search){
      el(disable,'small','Исключить из сравнения')
      for(const k of active)button(disable,labels[k]+' · '+find(active.filter(f=>f!==k)).length,()=>{checks[k].checked=false;draw()})
      if(!found.length&&active.length>2){
        for(const [i,k] of active.entries())for(const j of active.slice(i+1)){
          const count=find(active.filter(f=>f!==k&&f!==j)).length
          if(count)button(disable,labels[k]+' + '+labels[j]+' · '+count,()=>{checks[k].checked=checks[j].checked=false;draw()})
        }
      }
    }
    el(output,'p','Вариантов — '+found.length)
    const keys=[...new Set([...fields,...found.flatMap(c=>Object.keys(data[c]||{}))])].filter(k=>k!=='kind'&&(!only.checked||found.some(c=>!same(data[c]?.[k],query[k]))))
    const tb=grid(output,['PN',...(search?['Название']:[]),...keys.map(k=>labels[k]||k),'Полнота',...(search?[]:['Название'])])
    let cursor=0
    function chunk(){
      for(const code of [ ...(!cursor?[null]:[]),...found.slice(cursor,cursor+100)]){
        const tr=el(tb,'tr',''),spec=code?data[code]||{}:query,cell=el(tr,'td','')
        if(code)button(cell,code,()=>{aux.close();choose(code)})
        else el(cell,'b','Поставка')
        for(const k of keys)el(tr,'td',displayValue(spec[k]),!code?'':!(k in query)||(search?!checks[k]?.checked:g.modes[k]==='ignore')?'muted':!(k in spec)?'unknown':same(spec[k],query[k])?'equal':'different')
        el(tr,'td',g.scores[code]!=null?g.scores[code]+'%':(g.nameMatches?.[code]||'—'))
        const title=el(tr,'td','','candidateName')
        if(search){title.textContent=code?job.catalog[code]:g.name;cell.after(title)}
        else{
          const d=el(title,'details','')
          el(d,'summary','Показать');el(d,'p',code?job.catalog[code]:g.name)
        }
      }
      cursor+=100
      more.hidden=cursor>=found.length
    }
    const more=button(output,'Ещё 100',chunk)
    chunk()
  }
  if(search)for(const k of fields){
    checks[k]=toggle(filters,labels[k]+' · '+displayValue(query[k]),g.modes[k]!=='ignore')
    checks[k].onchange=draw
  }
  if(virtual)virtual.onchange=draw
  only.onchange=draw;draw()
}
$('compare').onclick=()=>inspect(false)
$('extended').onclick=()=>inspect(true)
$('journal').onclick=async()=>{
  const box=panel('История базы'),entries=await api({action:'history'})
  if(!entries.length)el(box,'p','Здесь появятся следующие обновления базы.')
  for(const r of entries){
    const d=el(box,'details','')
    el(d,'summary',[r.date.replace('T',' '),r.action,r.file,'v'+r.version,'PN — '+(r.codes?.length||0)].filter(Boolean).join(' · '))
    el(d,'p',[r.before!=null?'Было PN '+r.before:'',r.error,r.backup,r.codes?.join(', ')].filter(Boolean).join(' · '))
    for(const change of r.changes||[]){
      for(const key of new Set([...Object.keys(change.before),...Object.keys(change.after)])){
        const a=displayValue(change.before[key]),b=displayValue(change.after[key])
        if(a!==b)el(d,'p',change.pn+' · '+labels[key]+' · '+a+' → '+b)
      }
    }
  }
}

$('coverage').onclick=async()=>{
  const box=panel('Заполненность характеристик')
  const {stats,fields}=await api({action:'analytics'})
  el(box,'p','Нажмите на процент, чтобы открыть позиции без характеристики.')
  for(const [kind,s] of Object.entries(stats)){
    el(box,'h3',kind+' · '+s.total)
    const line=el(box,'div','','tools')
    for(const k of fields[kind])button(line,labels[k]+' · '+((s[k]||0)*100/s.total).toFixed(1)+'%',()=>{
      aux.close();activateTab($('tabCatalog'))
      $('query').value=$('virtual').value=''
      $('kind').value=kind
      filterList.replaceChildren();fillFields()
      $('catalogField').value=k
      filterList.querySelector('.op').value='empty'
      load()
    })
  }
}
$('supply').addEventListener('change',()=>{layout=null;$('layoutTitle').textContent=''})
$('column').addEventListener('input',()=>{layout=null;$('layoutTitle').textContent=''})
$('sheetPicker').onclick=async()=>{
  const file=$('supply').files[0]
  if(!file){$('message').textContent='Сначала выберите файл поставки.';return}
  const box=panel('Лист и столбцы Excel')
  try{
    const sheets=await sendFile('sheets',file)
    const sheet=selectIn(box,'Лист ',Object.keys(sheets).map(k=>[k,k]))
    const region=el(box,'div','')
    function draw(){
      region.replaceChildren()
      const rows=sheets[sheet.value]
      const header=selectIn(region,'Строка заголовков ',rows.map((r,i)=>[i+1,(i+1)+' · '+r.join(' ').slice(0,70)]))
      const detail=el(region,'div','')
      function refresh(){
        detail.replaceChildren()
        const headings=rows[header.value-1].map((v,i)=>[i+1,(i+1)+' · '+v])
        const col=selectIn(detail,'Название ',headings)
        const extra=[[0,'Не использовать'],...headings]
        const model=selectIn(detail,'Маркировка ',extra)
        const maker=selectIn(detail,'Производитель ',extra)
        const qty=selectIn(detail,'Количество ',extra)
        const tb=grid(detail,rows[header.value-1])
        for(const r of rows.slice(+header.value,+header.value+5)){
          const tr=el(tb,'tr','')
          for(const v of r)el(tr,'td',v)
        }
        button(detail,'Применить',()=>{
          const cols=[col,model,maker,qty].map(s=>+s.value).filter(Boolean)
          if(new Set(cols).size!==cols.length)throw Error('Выберите разные столбцы')
          layout={sheet:sheet.value,header:+header.value,col:+col.value,model:+model.value,maker:+maker.value,qty:+qty.value}
          $('layoutTitle').textContent=sheet.value+' · '+col.selectedOptions[0].text
          $('column').value='';$('result').hidden=true;aux.close()
        })
        button(detail,'Автоопределение',()=>{layout=null;$('layoutTitle').textContent='';aux.close()})
      }
      header.onchange=refresh;refresh()
    }
    sheet.onchange=draw;draw()
  }catch(e){el(box,'p',e.message,'warn')}
}
function checks(){
  const sums={none:0,many:0,real:0,low:0,warning:0,invalid:0}
  for(const g of job.groups){
    const {codes,score}=resolved(g),n=g.rows.length
    if(!codes.length)sums.none+=n
    if(codes.length>1)sums.many+=n
    if(codes.some(k=>!Object.hasOwn(job.catalog,k)))sums.invalid+=n
    if(codes.some(outsidePNMode))sums.real+=n
    if(score!=null&&score<80)sums.low+=n
    if(g.warning||g.missing)sums.warning+=n
  }
  return 'Без PN — '+sums.none+' · Несколько — '+sums.many+' · Вне фильтра PN — '+sums.real+' · Полнота ниже 80% — '+sums.low+' · Предупреждения — '+sums.warning+' · Нет в каталоге — '+sums.invalid
}
$('validate').onclick=()=>{
  const box=panel('Проверка перед выгрузкой')
  el(box,'p',checks())
  button(box,'Вернуться к проверке',()=>aux.close())
  button(box,'Скачать как есть',()=>{aux.close();$('download').click()})
}

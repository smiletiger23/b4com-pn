// Правки PN не меняют эталон и применяются к новым поставкам.
function editLink(parent,code){
  button(parent,'Изменить характеристики',()=>editPN(code)).className='primary'
}
function knowledgeChanged(){
  $('modal').close()
  $('side').hidden=true
  load(page)
  if(!$('dbPanel').hidden){loadDiagnostics();loadMemory()}
  if(job)$('message').textContent='Знания обновлены. Для применения к открытой поставке повторите подбор.'
}
async function editPN(code,back){
  const info=await api({action:'edit_info',code})
  const {row,current,suggestion,fields,units}=info
  const box=panel('Правка PN '+code)
  el(box,'h3',row.name)
  el(box,'small','Правка сохранится отдельно от эталона. Пустые поля не участвуют в подборе.')
  const original=row.specs||{}, initial=current.specs||info.effective||original
  const actions=el(box,'div','','tools')
  const kind=selectIn(actions,'Тип компонента ',[['','Выберите тип'],...Object.keys(fields).map(k=>[k,k])])
  const gridBox=el(box,'div','','editFields')
  const note=el(box,'input','')
  note.placeholder='Комментарий к правке'
  note.value=current.note||''
  function populate(spec){
    kind.value=spec.kind||''
    gridBox.replaceChildren()
    for(const key of fields[kind.value]||[]){
      const label=el(gridBox,'label',(info.labels[key]||key).split(',')[0]+(units[key]?' · '+units[key]:''))
      const input=el(label,'input','')
      input.name=key; input.value=spec[key]?.value??spec[key]??''
      el(label,'small','В базе · '+displayValue(original[key]))
    }
  }
  kind.onchange=()=>populate({kind:kind.value})
  populate(initial)
  button(actions,'Из базы',()=>populate(original))
  button(actions,'Повторить разбор',()=>{
    if(!suggestion.kind)throw Error('Не удалось определить тип. Выберите его вручную.')
    populate(suggestion)
  })
  button(actions,'Сбросить ввод',()=>populate(initial))
  async function commit(remove){
    if(remove&&!confirm('Удалить правку PN '+code+' и вернуться к исходным характеристикам?'))return
    const values=Object.fromEntries([...gridBox.querySelectorAll('input')].map(i=>[i.name,i.value]))
    await api({action:'correct',code,revision:current.revision,kind:kind.value,values,note:note.value,remove})
    aux.close();knowledgeChanged();if(back)back()
  }
  const bar=el(box,'div','','tools')
  button(bar,'Сохранить правку',()=>commit(false)).className='primary'
  if(current.specs)button(bar,'Удалить правку',()=>commit(true))
  if(back)button(bar,'Назад к списку',back)
}
$('edits').onclick=async function edits(){
  const box=panel('Ручные правки')
  const data=await api({action:'corrections'})
  const q=el(box,'input','');q.placeholder='Поиск по PN, названию или комментарию'
  const bar=el(box,'div','','tools')
  button(bar,'Открыть PN для правки',()=>editPN(q.value.trim(),edits))
  const table=grid(box,['PN','Наименование','Тип','Комментарий','Изменено',''])
  function draw(){
    table.replaceChildren()
    const rows=Object.entries(data).filter(([k,r])=>termsMatch(q.value,[k,r.name,r.note].join(' ')))
    if(!rows.length)el(el(table,'tr',''),'td','Нет правок. Введите существующий PN или откройте карточку в каталоге.').colSpan=6
    for(const [k,r] of rows){
      const tr=el(table,'tr','')
      for(const v of [k,r.name,r.specs.kind,r.note,r.updated.replace('T',' ')])el(tr,'td',v)
      button(el(tr,'td',''),'Изменить',()=>editPN(k,edits))
    }
  }
  q.oninput=draw;draw()
}

$('dict').onclick=async()=>{
  const box=panel('Словари и распознавание')
  const cfg=await api({action:'dictionary'})
  const editor=el(box,'div','','dictionaryEditor')
  const tabs=el(editor,'div','','tools')
  const hint=el(editor,'p','')
  const listBox=el(editor,'div','','dictionaryRows')
  const records={}
  const types={manufacturers:'Производители',shortcuts:'Сокращения',recognition:'Замены в названии'}
  const bar=el(editor,'div','','tools dictionaryActions')
  let active
  for(const [key,label] of Object.entries(types)){
    records[key]=Object.entries(cfg[key]).map(([k,v])=>[k,Array.isArray(v)?v.join(', '):v])
    button(tabs,label,()=>draw(key))
  }
  function draw(key){
    active=key
    const replace=key==='recognition',short=key==='shortcuts'
    for(const b of tabs.children)b.classList.toggle('primary',b.textContent===types[key])
    hint.textContent=replace?'Точная замена целых слов до разбора. Регистр важен. Исходные названия сохраняются.':'Варианты пишите через запятую. '+(short?'Сокращения распознаются в начале строки.':'Основное название повторять не нужно.')
    listBox.replaceChildren()
    const table=grid(listBox,[replace?'Встречается':short?'Тип компонента':'Производитель',replace?'Читать как':'Варианты написания',''])
    for(const row of records[key]){
      const tr=el(table,'tr','')
      for(let i=0;i<2;i++){
        const td=el(tr,'td','')
        const input=short&&!i?selectIn(td,'',[['','Выберите тип'],...Object.keys(rulesData.fields).map(k=>[k,k])]):el(td,'input','')
        input.value=row[i]
        input.oninput=()=>row[i]=input.value
      }
      button(el(tr,'td',''),'Удалить',()=>{records[key].splice(records[key].indexOf(row),1);draw(key)})
    }
  }
  button(bar,'+ Строка',()=>{
    records[active].unshift(['','']);draw(active);listBox.querySelector('input,select')?.focus()
  })
  button(bar,'Сохранить словари',async()=>{
    const data={action:'dictionary'}
    for(const [key,rows] of Object.entries(records)){
      data[key]=Object.create(null)
      for(const [left,right] of rows){
        const k=left.trim()
        if(!k||!right.trim()||Object.hasOwn(data[key],k))throw Error(types[key]+' · пустая строка или повтор '+k)
        data[key][k]=key==='recognition'?right.trim():right.split(',').map(s=>s.trim())
      }
    }
    await api(data);aux.close();knowledgeChanged()
  }).className='primary'
  draw('manufacturers')
}

$('duplicates').onclick=async()=>{
  const box=panel('Дубли и предпочтительные PN')
  const status=el(box,'p','Сопоставление характеристик…')
  const {groups}=await api({action:'analytics'})
  const bar=el(box,'div','','tools')
  const mode=selectIn(bar,'Сравнить ',[['spec','Одинаковые параметры'],['mixed','Виртуальные и обычные'],['name','Названия'],['mark','Маркировки'],['maker','Без производителя']])
  const kind=selectIn(bar,'Тип ',[['','Все типы'],...[...new Set(groups.map(g=>g.kind).filter(Boolean))].sort().map(k=>[k,k])])
  const slot=selectIn(bar,'Предпочтительный PN ',[['virtual','Виртуальный'],['real','Обычный']])
  const state=selectIn(bar,'Выбор ',[['open','Без предпочтения'],['chosen','Назначено'],['all','Все группы']])
  const q=el(box,'input','');q.placeholder='PN или слова из названия'
  const nav=el(box,'div','','tools'),detail=el(box,'div','')
  let i=0,found=[],saving=false
  const numeric=toggle(nav,'Переходить дальше после выбора',true)
  const prev=button(nav,'← Назад',()=>{i--;draw()})
  const next=button(nav,'Пропустить →',()=>{i++;draw()})
  const jump=el(nav,'input','');jump.type='number';jump.min=1;jump.title='Номер группы'
  jump.onchange=()=>{i=Number(jump.value)-1;draw()}
  const counter=el(nav,'b','')
  function draw(){
    const exact=['spec','mixed'].includes(mode.value)
    state.disabled=slot.disabled=!exact
    const category=code=>/^(24|29)/.test(code)?'virtual':'real'
    const pool=groups.filter(g=>(mode.value==='mixed'?g.mode==='spec'&&new Set(g.items.map(([c])=>/^(24|29)/.test(c))).size>1:g.mode===mode.value)
      &&(!kind.value||g.kind===kind.value)&&(!q.value||g.items.some(row=>termsMatch(q.value,row.join(' ')))))
    const eligible=exact?pool.filter(g=>g.items.some(([code])=>category(code)===slot.value)):pool
    const done=eligible.filter(g=>g.preferred[slot.value]).length
    found=eligible.filter(g=>!exact||state.value==='all'||!!g.preferred[slot.value]===(state.value==='chosen'))
    status.textContent=exact?'Назначено '+done+' из '+eligible.length+' · Осталось '+(eligible.length-done):'Для выбора PN переключитесь на одинаковые параметры.'
    i=Math.max(0,Math.min(Math.trunc(i)||0,found.length-1))
    jump.max=found.length;jump.value=found.length?i+1:''
    counter.textContent='из '+found.length
    prev.disabled=i===0;next.disabled=i>=found.length-1
    detail.replaceChildren()
    if(!found.length){el(detail,'p','Групп нет. Измените фильтры или выберите «Все группы».');return}
    const g=found[i]
    if(exact)el(detail,'p','Виртуальный: '+(g.preferred.virtual||'—')+' · Обычный: '+(g.preferred.real||'—'))
    if(exact)specs(detail,{specs:JSON.parse(g.key)})
    const d=el(detail,'details','');d.open=true
    el(d,'summary','Вариантов · '+g.items.length)
    const table=grid(d,['PN','Наименование','Признак','Предпочтение'])
    for(const [code,name] of g.items.sort((a,b)=>byPN(a[0],b[0]))){
      const type=category(code), chosen=g.preferred[type]===code
      const tr=el(table,'tr','',chosen?'activeRow':'')
      el(tr,'td',code);el(tr,'td',name);el(tr,'td',/^(24|29)/.test(code)?'Виртуальный':'Обычный')
      const cell=el(tr,'td','')
      if(exact&&type===slot.value)button(cell,chosen?'★ Снять':'☆ Выбрать',async()=>{
        if(saving)return
        saving=true;bar.inert=nav.inert=detail.inert=q.inert=true
        try{
          await api({action:'prefer',code,key:g.key,previous:g.preferred[type]||null,remove:chosen})
          const wasChosen=!!g.preferred[type]
          g.preferred[type]=chosen?null:code
          if(!numeric.checked&&state.value!=='all')state.value='all'
          if(state.value==='all'&&!numeric.checked)i=eligible.indexOf(g)
          else if(numeric.checked&&!chosen&&(state.value==='all'||wasChosen))i++
          if(job)$('message').textContent='Предпочтения изменены. Для применения повторите подбор.'
          draw()
        }finally{saving=false;bar.inert=nav.inert=detail.inert=q.inert=false}
      }).className=chosen?'primary':''
    }
  }
  for(const control of [mode,kind,slot,state,q])control.oninput=()=>{i=0;draw()}
  draw()
}

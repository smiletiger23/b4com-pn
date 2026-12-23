// Редактор работает с локальным черновиком до явного сохранения.
const mpnOpen = (() => {
  let db, id, revision, parts=[], active=0, cases=[], dirty=false
  const methods={yageo_rc_value:'Номинал Yageo RC (56R, 4K7, 10K)',literal:'Константа',dictionary:'Словарь',samsung_cl_tolerance:'Допуск Samsung CL (F зависит от ёмкости)',text:'Прямое чтение',
    number:'Число × коэффициент',digits_multiplier:'Цифры и степень десяти',
    decimal:'Буквенная точка (4R7)',ignore:'Пропустить'}
  const formatValue = typeof displayValue === 'function' ? displayValue : value => {
    if(value == null)return '—'
    return typeof value === 'object' ? value.value+' '+value.unit : value
  }
  const pnMode = $('pnMode')
  const request=(op,params={})=>api({action:'decoders',op,...params})
  function error(message){
    $('mpnError').textContent=message
    if(message)$('mpnError').scrollIntoView({block:'nearest'})
  }
  function run(fn){
    return async event=>{
      error('')
      try{await fn(event)}catch(e){error(e.message)}
    }
  }
  function btn(parent,title,fn,cls=''){
    const b=el(parent,'button',title,cls)
    b.type='button'
    b.onclick=run(fn)
    return b
  }
  function options(select,values,value){
    select.replaceChildren()
    for(const [key,title] of Object.entries(values))select.add(new Option(title,key))
    if(value!==undefined)select.value=value
  }
  function view(name){
    for(const b of $('mpnNav').children){
      const selected=b.dataset.view===name
      b.classList.toggle('primary',selected)
      $(b.dataset.view).hidden=!selected
    }
    error('')
  }
  function label(field){
    const unit=db.units[field]
    const title=db.labels[field]||field
    return unit&&!title.includes(',')?title+' · '+unit:title
  }
  function fields(){
    return Object.fromEntries(db.fields[$('mpnKind').value].map(k=>[k,label(k)]))
  }
  function change(){
    dirty=true
    $('mpnChecks').replaceChildren()
  }
  let columns=[], rows=[]
  function drawTable(){
    const lookup=$('mpnMethod').value==='lookup'
    $('mpnSegmentEditor').hidden=lookup
    $('mpnTableEditor').hidden=!lookup
    if(!lookup)return
    const available=Object.entries(fields()).filter(([k])=>!columns.includes(k))
    options($('mpnColumn'),Object.fromEntries(available))
    $('mpnAddColumn').disabled=!available.length
    const table=$('mpnTable')
    table.replaceChildren()
    const head=el(el(table,'thead',''),'tr','')
    el(head,'th','Артикул MPN')
    for(const key of columns){
      const th=el(head,'th',label(key))
      btn(th,'×',()=>{
        if(rows.some(row=>row[key])&&!confirm('Удалить столбец '+label(key)+' со всеми значениями?'))return
        columns=columns.filter(k=>k!==key)
        for(const row of rows)delete row[key]
        change()
        drawTable()
      }).title='Удалить столбец'
    }
    el(head,'th','')
    const body=el(table,'tbody','')
    const keys=['code',...columns]
    rows.forEach((row,i)=>{
      const tr=el(body,'tr','')
      keys.forEach((key,j)=>{
        const input=el(el(tr,'td',''),'input','')
        input.value=row[key]||''
        input.setAttribute('aria-label',(key==='code'?'MPN':label(key))+' · '+(i+1))
        input.oninput=()=>{row[key]=input.value;change()}
        input.onpaste=e=>{
          const value=e.clipboardData.getData('text/plain').replace(/\r/g,'').replace(/\n+$/,'')
          if(!/[\n\t]/.test(value))return
          e.preventDefault()
          const matrix=value.split('\n').map(line=>line.split('\t'))
          if(matrix.some(line=>line.length+j>keys.length))return error('Добавьте недостающие столбцы перед вставкой.')
          if(matrix.some((line,y)=>line.some((_,x)=>rows[i+y]?.[keys[j+x]]))&&!confirm('Заменить заполненные ячейки?'))return
          matrix.forEach((line,y)=>{
            const target=rows[i+y]??={}
            line.forEach((v,x)=>target[keys[j+x]]=v.trim())
          })
          change()
          drawTable()
        }
      })
      btn(el(tr,'td',''),'Удалить',()=>{
        rows.splice(i,1)
        if(!rows.length)rows.push({})
        change()
        drawTable()
      })
    })
  }
  $('mpnMethod').onchange=drawTable
  $('mpnAddColumn').onclick=()=>{
    columns.push($('mpnColumn').value)
    change()
    drawTable()
  }
  $('mpnAddRow').onclick=()=>{
    rows.push({})
    change()
    drawTable()
    $('mpnTable').querySelector('tbody tr:last-child input').focus()
  }
  function library(){
    const box=$('mpnRules')
    box.replaceChildren()
    const filter=$('mpnFilter').value.toLowerCase()
    for(const [key,r] of Object.entries(db.rules)){
      const title=r.manufacturer+' · '+r.series+' · '+r.kind
      if(!title.toLowerCase().includes(filter))continue
      const card=el(box,'div','','panel mpnCard')
      el(card,'h2',title)
      el(card,'p',(r.enabled?'Активно':'Выключено')+' · '+(r.mode==='lookup'?'Словарь · '+Object.keys(r.entries).length+' MPN':r.example)+' · '+(r.source||'Источник не указан'))
      const bar=el(card,'div','','line')
      btn(bar,'Изменить',()=>openRule(r,key))
      btn(bar,'Копировать',()=>openRule({...r,series:r.series+' (копия)',enabled:false}))
      btn(bar,'Экспорт JSON',()=>{
        const link=document.createElement('a')
        link.href=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}))
        link.download=r.manufacturer+'-'+r.series+'.json'
        link.click()
        setTimeout(()=>URL.revokeObjectURL(link.href),30000)
      })
      btn(bar,'Удалить',async()=>{
        if(!confirm('Удалить правило '+title+' из общей библиотеки?'))return
        await request('delete',{id:key,revision:r.revision})
        if(key===id){dirty=false;openRule();view('mpnLibrary')}
        await refresh()
      })
    }
    if(!box.children.length)el(box,'p','Правил по этому запросу пока нет.')
  }
  async function refresh(){
    const first=!db
    db=await request('list')
    if(first){
      options($('mpnKind'),Object.fromEntries(Object.keys(db.fields).map(k=>[k,k])))
      openRule()
      view('mpnLookup')
    }
    const series=$('mpnSeries'), previous=series.value
    series.replaceChildren(new Option('Автоматически — все серии',''))
    const makers=new Set()
    for(const [key,r] of Object.entries(db.rules)){
      makers.add(r.manufacturer)
      if(r.enabled)series.add(new Option(r.manufacturer+' · '+r.series,key))
    }
    if(db.rules[previous]?.enabled)series.value=previous
    $('mpnMakers').replaceChildren(...[...makers].map(m=>new Option(m,m)))
    if(first&&series.options.length===1){
      el($('mpnResults'),'p','Создайте первое правило в конструкторе или импортируйте JSON в библиотеку.')
    }
    library()
  }
  function openRule(rule={},key=''){
    if(dirty&&!confirm('Заменить текущий черновик?'))return
    const r=structuredClone(rule)
    id=key
    revision=r.revision
    $('mpnTitle').textContent=id?'Редактирование правила':'Новое правило'
    $('mpnMaker').value=r.manufacturer||''
    $('mpnFamily').value=r.series||''
    $('mpnSource').value=r.source||''
    $('mpnKind').value=r.kind||'Резистор'
    $('mpnActive').checked=r.enabled??true
    $('mpnMethod').value=r.mode==='lookup'?'lookup':'segments'
    rows=Object.entries(r.entries||{}).map(([code,values])=>({code,...values}))
    columns=[...new Set(rows.flatMap(row=>Object.keys(row).filter(k=>k!=='code')))]
    if(!rows.length)rows.push({})
    drawTable()
    $('mpnExample').value=r.mode==='lookup'?'':r.example||''
    parts=r.segments||[]
    for(const seg of parts){
      if(seg.values)seg.lines=Object.entries(seg.values).map(([k,v])=>k+'='+v).join('\n')
    }
    cases=(r.tests||[]).map(c=>({code:c.code,expected:Object.entries(c.expected)}))
    active=0
    dirty=!!r.example&&!id
    $('mpnChecks').replaceChildren()
    view('mpnEditor')
    draw()
    drawCases()
  }
  const example=()=>$('mpnExample').value.trim().toUpperCase()
  function raw(index){
    const start=parts.slice(0,index).reduce((n,s)=>n+s.length,0)
    return example().slice(start,start+parts[index].length)
  }
  function split(position){
    let start=0
    for(const [i,s] of parts.entries()){
      const end=start+s.length
      if(position===end){
        s.length+=parts[i+1].length
        parts.splice(i+1,1)
      }else if(position<end){
        s.length=position-start
        parts.splice(i+1,0,{type:'literal',length:end-position})
      }else{start=end;continue}
      active=i
      change()
      draw()
      return
    }
  }
  function draw(){
    const cuts=$('mpnCuts'),strip=$('mpnParts'),box=$('mpnProps')
    for(const node of [cuts,strip,box])node.replaceChildren()
    let offset=0
    const edges=parts.map(s=>offset+=s.length)
    Array.from(example()).forEach((char,i)=>{
      if(i){
        const edge=edges.includes(i)
        const b=btn(cuts,edge?'│':'·',()=>split(i))
        b.title=(edge?'Объединить':'Разделить')+' после символа '+i
        b.setAttribute('aria-label',b.title)
        b.setAttribute('aria-pressed',String(edge))
      }
      el(cuts,'span',char)
    })
    parts.forEach((seg,i)=>{
      const b=btn(strip,'',()=>{active=i;draw()},i===active?'selected':'')
      el(b,'strong',raw(i))
      el(b,'small',['literal','ignore'].includes(seg.type)?methods[seg.type]:label(seg.field))
    })
    const s=parts[active]
    if(!s)return
    const grid=el(box,'div','','mpnGrid')
    const method=el(el(grid,'label','Способ чтения'),'select','')
    options(method,methods,s.type)
    method.onchange=()=>{
      s.type=method.value
      s.field=s.field||Object.keys(fields())[0]
      change();draw()
    }
    if(!['literal','ignore'].includes(s.type)){
      const field=el(el(grid,'label','Характеристика'),'select','')
      options(field,fields(),s.field)
      field.onchange=()=>{s.field=field.value;change();draw()}
    }
    if(['number','digits_multiplier','decimal'].includes(s.type)){
      const factor=el(el(grid,'label','Коэффициент к базовой единице'),'input','')
      factor.value=s.factor||'1'
      factor.oninput=()=>{s.factor=factor.value;change()}
      if(s.type==='digits_multiplier')el(box,'p','Последняя цифра задаёт степень десяти. Например, 104 → 10 × 10⁴.')
    }
    if(['dictionary','samsung_cl_tolerance'].includes(s.type)){
      const area=el(el(box,'label','Коды и значения по одному на строку. Формат КОД=ЗНАЧЕНИЕ или две колонки из Excel.'),'textarea','')
      if(s.field==='tolerance' && $('mpnKind').value==='Конденсатор'){
        el(box,'small','Абсолютный допуск укажите в пФ, например B=0.1 pF.')
      }
      area.rows=5
      area.value=s.lines??(raw(active)+'=')
      s.lines=area.value
      area.oninput=()=>{s.lines=area.value;change()}
    }
    const optional=el(el(box,'label','Необязательный суффикс ','check'),'input','')
    optional.type='checkbox'
    optional.checked=!!s.optional
    optional.onchange=()=>{s.optional=optional.checked;change()}
  }
  function drawCases(){
    const box=$('mpnCases')
    box.replaceChildren()
    cases.forEach((c,i)=>{
      const card=el(box,'div','','mpnCase')
      const bar=el(card,'div','','line')
      const code=el(bar,'input','')
      code.value=c.code
      code.placeholder='Проверочный MPN'
      code.oninput=()=>{c.code=code.value;change()}
      btn(bar,'Добавить ожидание',()=>{c.expected.push([Object.keys(fields())[0],'']);change();drawCases()})
      btn(bar,'Удалить пример',()=>{cases.splice(i,1);change();drawCases()})
      c.expected.forEach((pair,j)=>{
        const line=el(card,'div','','line')
        const field=el(line,'select','')
        options(field,fields(),pair[0])
        field.onchange=()=>{pair[0]=field.value;change()}
        const value=el(line,'input','')
        value.placeholder='Ожидаемое значение'
        value.value=pair[1]
        value.oninput=()=>{pair[1]=value.value;change()}
        btn(line,'Убрать',()=>{c.expected.splice(j,1);change();drawCases()})
      })
    })
  }
  function draft(){
    const lookup=$('mpnMethod').value==='lookup'
    const segments=lookup?[]:parts.map((s,i)=>{
      const seg={type:s.type,length:s.length,optional:!!s.optional}
      if(s.type==='literal')seg.value=raw(i)
      else if(s.type!=='ignore')seg.field=s.field
      if(s.factor)seg.factor=s.factor
      if(['dictionary','samsung_cl_tolerance'].includes(s.type)){
        const pairs=s.lines.split(/\r?\n/).filter(line=>line.trim()).map(line=>line.split(/[=\t]/).map(v=>v.trim()))
        if(pairs.some(p=>p.length!==2)||new Set(pairs.map(p=>p[0])).size!==pairs.length)throw Error('Проверьте словарь сегмента '+(i+1))
        seg.values=Object.fromEntries(pairs)
      }
      return seg
    })
    const tests=cases.map(c=>{
      const expected=Object.fromEntries(c.expected)
      if(Object.keys(expected).length!==c.expected.length)throw Error('Повтор поля в проверочном примере')
      return {code:c.code,expected}
    })
    if(lookup){
      const entries=Object.create(null)
      for(const [i,row] of rows.entries()){
        const code=(row.code||'').trim().toUpperCase()
        if(!code||Object.hasOwn(entries,code))throw Error('Строка '+(i+1)+' — пустой или повторяющийся MPN.')
        entries[code]=Object.fromEntries(columns.filter(k=>row[k]?.trim()).map(k=>[k,row[k].trim()]))
      }
      return {mode:'lookup',entries,manufacturer:$('mpnMaker').value,series:$('mpnFamily').value,
        kind:$('mpnKind').value,enabled:$('mpnActive').checked,source:$('mpnSource').value,tests}
    }
    return {manufacturer:$('mpnMaker').value,series:$('mpnFamily').value,kind:$('mpnKind').value,
      example:example(),enabled:$('mpnActive').checked,source:$('mpnSource').value,segments,tests}
  }
  function render(card,result){
    const strip=el(card,'div','','mpnStrip')
    const detail=el(card,'p','')
    result.parts.forEach(part=>{
      const name=part.field?label(part.field):methods[part.type]
      const value=part.error|| (part.field?formatValue(result.specs[part.field]):part.raw)
      const b=btn(strip,'',()=>{
        for(const sibling of strip.children)sibling.classList.toggle('selected',sibling===b)
        detail.textContent=(part.raw||result.code)+' → '+name+' · '+value
      },part.error?'mpnFail':'')
      if(part.raw)el(b,'strong',part.raw)
      el(b,'small',name)
      if(part.field)el(b,'span',value)
    })
  }
  async function check(){
    const rule=draft()
    const checks=await request('check',{rule})
    const box=$('mpnChecks')
    box.replaceChildren()
    for(const c of checks){
      el(box,'strong',c.code+' · '+(c.errors.join(', ')||'Пройдено'),c.errors.length?'mpnFail':'')
      if(c.result)render(box,c.result)
    }
    return rule
  }
  $('mpnForm').onsubmit=run(async event=>{
    event.preventDefault()
    const box=$('mpnResults')
    box.replaceChildren()
    await refresh()
    const results=await request('search',{input:$('mpnInput').value,id:$('mpnSeries').value})
    if(!results.length)el(box,'p','Подходящих активных правил не найдено.')
    if(results.length>1)el(box,'p','Найдено вариантов — '+results.length+'. Выберите подходящую серию.')
    for(const r of results){
      const rule=db.rules[r.id]
      const card=el(box,'div','','panel mpnCard')
      el(card,'h2',r.manufacturer+' · '+r.series+' · '+r.specs.kind)
      el(card,'p',r.code+' · '+(r.lookup?'Точное совпадение по словарю':r.complete?'Полный разбор':'Частичный разбор'))
      if(rule.source)el(card,'small',rule.source)
      render(card,r)
      const bar=el(card,'div','','line')
      const matches=el(card,'div','')
      if(pnMode)btn(bar,'Подобрать PN',async()=>{
        const rows=await request('match',{id:r.id,revision:rule.revision,code:r.code,mode:$('mpnMode').value})
        matches.replaceChildren()
        el(matches,'p','Подходящих PN — '+rows.length)
        for(const [code,name] of rows)el(matches,'p',code+' · '+name)
      },'primary').disabled=!r.complete
      btn(bar,'Открыть правило',()=>openRule(rule,r.id))
    }
  })
  if(pnMode){
    $('mpnMode').replaceChildren(...Array.from(pnMode.options,o=>new Option(o.text,o.value)))
    $('mpnMode').value=pnMode.value
  }else $('mpnMode').hidden=true
  for(const b of $('mpnNav').children)b.onclick=()=>view(b.dataset.view)
  $('mpnRefresh').onclick=run(refresh)
  $('mpnFilter').oninput=library
  $('mpnNew').onclick=()=>openRule()
  $('mpnEditor').oninput=change
  $('mpnKind').onchange=()=>{
    const allowed=Object.keys(fields())
    drawTable()
    for(const seg of parts)if(seg.field&&!allowed.includes(seg.field))seg.field=allowed[0]
    for(const c of cases)for(const pair of c.expected)if(!allowed.includes(pair[0]))pair[0]=allowed[0]
    draw();drawCases()
  }
  $('mpnExample').oninput=()=>{
    const length=example().length
    if(length!==parts.reduce((n,p)=>n+p.length,0)){
      // При исправлении примера сохраняем все границы, попадающие в новую строку.
      let remaining=length
      parts=parts.filter(seg=>{
        if(!remaining)return false
        seg.length=Math.min(seg.length,remaining)
        remaining-=seg.length
        return true
      })
      if(remaining&&parts.length)parts[parts.length-1].length+=remaining
      else if(remaining)parts.push({type:'literal',length})
      active=Math.max(0,Math.min(active,parts.length-1))
    }
    draw()
  }
  $('mpnAddCase').onclick=()=>{cases.push({code:example(),expected:[]});change();drawCases()}
  $('mpnCheck').onclick=run(check)
  $('mpnSave').onclick=run(async()=>{
    const rule=await check()
    const saved=await request('save',{rule,id,revision})
    dirty=false
    $('mpnResults').replaceChildren()
    await refresh()
    openRule(db.rules[saved.id],saved.id)
    view('mpnLibrary')
  })
  $('mpnImport').onclick=()=>$('mpnFile').click()
  $('mpnFile').onchange=run(async()=>{
    const file=$('mpnFile').files[0]
    $('mpnFile').value=''
    if(!file)return
    const rule=JSON.parse(await file.text())
    const checks=await request('check',{rule})
    if(checks[0].result===null)throw Error('Образец должен соответствовать константам и длине сегментов.')
    openRule(rule)
  })
  return run(refresh)
})()

// Решения о сведении независимы от предпочтений автоподбора.
let virtualGroups=[], virtualPage=0, virtualRequest=0
let virtualIgnored=[]
function renderVirtualFields(fields){
  const box=$('vFields')
  box.replaceChildren()
  for(const [key,title] of Object.entries(fields).sort((a,b)=>a[1].localeCompare(b[1],'ru'))){
    const label=el(box,'label','','line')
    const input=el(label,'input','')
    input.type='checkbox'
    input.value=key
    input.checked=!virtualIgnored.includes(key)
    label.append(title)
  }
  $('vReset').disabled=!virtualIgnored.length
}
$('vFields').onchange=()=>{
  virtualIgnored=Array.from($('vFields').querySelectorAll('input:not(:checked)'),i=>i.value)
  virtualPage=0
  loadVirtualGroups()
}
$('vReset').onclick=()=>{
  virtualIgnored=[]
  virtualPage=0
  loadVirtualGroups()
}
async function loadVirtualGroups(){
  virtualGroups=[]
  const request=++virtualRequest
  $('vError').textContent=''
  $('vCount').textContent='Сравниваем виртуальные PN…'
  $('vExport').disabled=true
  $('vList').replaceChildren()
  try{
    const {groups,fields}=await api({action:'virtual_groups',ignored:virtualIgnored,includeFields:true})
    if(request!==virtualRequest)return
    renderVirtualFields(fields)
    virtualGroups=groups
    const kind=$('vKind'), old=kind.value
    kind.replaceChildren(new Option('Все типы',''))
    for(const k of [...new Set(groups.map(g=>g.kind))].sort())kind.add(new Option(k,k))
    kind.value=old
    if(kind.selectedIndex<0)kind.selectedIndex=0
    showVirtual()
  }catch(e){if(request!==virtualRequest)return;$('vCount').textContent='';$('vError').textContent=e.message}
}
function showVirtual(){
  const filter=$('vState').value, kind=$('vKind').value
  const words=$('vSearch').value.toLowerCase().trim().split(/\s+/)
  const chosen=virtualGroups.filter(g=>g.target)
  const count=chosen.reduce((n,g)=>n+g.items.length-1,0)
  $('vCount').textContent='Выбрано групп — '+chosen.length+' из '+virtualGroups.length+' · К переводу — '+count+' PN'
  $('vExport').disabled=!chosen.length
  const found=virtualGroups.filter(g=>(!kind||kind===g.kind)&&(!filter||!!g.target===(filter==='done'))&&
    g.items.some(([code,name])=>words.every(w=>(code+' '+name).toLowerCase().includes(w))))
  const pages=Math.ceil(found.length/10)
  virtualPage=Math.max(0,Math.min(virtualPage,pages-1))
  $('vPrev').disabled=!virtualPage
  $('vNext').disabled=virtualPage+1>=pages
  $('vPage').textContent=pages?'Страница '+(virtualPage+1)+' из '+pages+' · Групп — '+found.length:'Групп не найдено'
  const list=$('vList')
  list.replaceChildren()
  for(const group of found.slice(virtualPage*10,virtualPage*10+10)){
    const card=el(list,'section','','panel vGroup')
    const head=el(card,'div','','line')
    el(head,'strong',group.kind+' · '+group.items.length+' PN')
    el(head,'small','Совпадение по '+(group.reason==='Название'?'названию':'характеристикам'))
    if(group.target)el(head,'span','Оставляем '+group.target,'tag push')
    for(const [code,name] of group.items){
      const row=el(card,'div','','vRow')
      el(row,'strong',code)
      el(row,'span',name)
      const selected=code===group.target
      const actions=el(row,'div','','vActions')
      const edit=el(actions,'button','Править карточку')
      edit.onclick=()=>editPN(code,loadVirtualGroups).catch(e=>$('vError').textContent=e.message)
      const exclude=el(actions,'button','Исключить из дублей')
      exclude.onclick=async()=>{
        if(!confirm('Исключить PN '+code+' из поиска виртуальных дублей? PN останется в каталоге и будет доступен для подбора поставок.'))return
        try{
          await api({action:'exclude_duplicate',ignored:virtualIgnored,key:group.key,code})
          await loadVirtualGroups()
        }catch(e){$('vError').textContent=e.message}
      }
      const button=el(actions,'button',selected?'Отменить выбор':'Перенести на этот PN',selected?'primary':'')
      button.classList.add('vChoose')
      button.setAttribute('aria-label',button.textContent+' PN '+code)
      button.onclick=async()=>{
        $('vError').textContent=''
        card.inert=true
        const target=selected?null:code
        try{
          await api({action:'set_target',ignored:virtualIgnored,key:group.key,code:target,previous:group.target})
          group.target=target
          showVirtual()
        }catch(e){card.inert=false;$('vError').textContent=e.message; $('vError').scrollIntoView({block:'nearest'})}
      }
    }
  }
}
for(const id of ['vState','vKind','vSearch'])$(id).oninput=()=>{virtualPage=0;showVirtual()}
$('vPrev').onclick=()=>{virtualPage--;showVirtual()}
$('vNext').onclick=()=>{virtualPage++;showVirtual()}
$('vReload').onclick=loadVirtualGroups
$('vExport').onclick=async()=>{
  const targets=Object.fromEntries(virtualGroups.filter(g=>g.target).map(g=>[g.key,g.target]))
  try{
    const blob=await sendFile('consolidate',JSON.stringify({targets,ignored:virtualIgnored}))
    const link=document.createElement('a')
    link.href=URL.createObjectURL(blob)
    link.download='Сведение виртуальных PN.xlsx'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),60000)
  }catch(e){$('vError').textContent=e.message}
}

function confirmReplacement(preview){
  const dialog=$('importWarning'), search=$('importSearch')
  $('importCount').textContent='Пропали — '+preview.missing.length+' · Изменились — '+preview.changed.length+
    ' · Новых — '+preview.added+' · В новой базе — '+preview.incoming
  const changes=[...preview.changed,...preview.missing]
  const filter=$('importFilter')
  filter.value='all'
  filter.onchange=()=>search.oninput()
  search.value=''
  search.oninput=()=>{
    const rows=document.createDocumentFragment()
    const q=search.value.trim().toLowerCase()
    const visible=filter.value==='all'?changes:preview[filter.value]
    for(const [code,old,name] of visible){
      if(q&&![code,old,name||''].some(s=>s.toLowerCase().includes(q)))continue
      const tr=el(rows,'tr','')
      el(tr,'td',code)
      el(tr,'td',old)
      el(tr,'td',name===undefined?'Отсутствует':name||'Пустое название',name===undefined?'warn':'')
    }
    if(!rows.childNodes.length)el(el(rows,'tr',''),'td','Нет совпадений').colSpan=3
    $('importRows').replaceChildren(rows)
    dialog.querySelector('.changeList').scrollTop=0
  }
  search.oninput()
  dialog.returnValue=''
  $('importCancel').onclick=()=>dialog.close('cancel')
  $('importAccept').onclick=()=>dialog.close('accept')
  return new Promise(resolve=>{
    dialog.onclose=()=>resolve(dialog.returnValue==='accept')
    dialog.showModal()
  })
}

$('vExcluded').onclick=async function showExcluded(){
  try{
    const entries=await api({action:'duplicate_exclusions'})
    const box=panel('Исключённые из поиска дублей PN')
    if(!Object.keys(entries).length)el(box,'p','Список пуст')
    for(const [code,name] of Object.entries(entries)){
      const row=el(box,'div','','tools')
      el(row,'span',code+' · '+name)
      button(row,'Вернуть в поиск',async()=>{
        await api({action:'restore_duplicate',code})
        await loadVirtualGroups()
        await showExcluded()
      })
    }
  }catch(e){$('vError').textContent=e.message}
}

let page = 0,
  labels = {},
  serial = 0,
  timer

function showMarkingDiff(parent, diff) {
  const box = el(parent, 'div', '', 'markingDiff')
  markingParts(box,diff)
  for (const [side, label] of ['Запрос', 'База'].entries()) {
    el(box, 'span', label)
    const code = el(box, 'code', '')
    for (const part of diff) {
      // При пропуске подсвечиваем символы только с той стороны, где они есть.
      if (!part[side]) continue
      if (part[2]) el(code, 'mark', part[side])
      else code.append(part[side])
    }
  }
}

function specs(parent, item, full = false) {
  if (item.pn) el(parent, 'span', 'PN ' + item.pn, 'tag')
  if (item.virtual) el(parent, 'span', 'Виртуальный', 'tag v')
  if (item.similarity) el(parent, "span", scoreLabel(item.similarity), "tag")
  if (full) el(parent, 'p', item.name)
  for (const name of item.aliases || []) el(parent, 'p', 'Другое название — ' + name)
  for (const [k, v] of Object.entries(item.specs || {})) {
    if (k === 'marking' && item.diff) {
      showMarkingDiff(parent, item.diff)
      continue
    }
    const value = typeof v === 'object' ? engineering(v.value + ' ' + v.unit) : v
    el(parent, full ? 'p' : 'span', (labels[k] || k).split(',')[0] + ' · ' + value, full ? '' : 'tag')
  }
  if (item.unknown) el(parent, 'div', 'Не учтено при подборе — ' + item.unknown, 'warn')
}

function show(item) {
  $('title').textContent = 'Карточка компонента'
  $('detail').replaceChildren();
  specs($('detail'), item, true);
  editLink($('detail'),item.pn)
  for(const [label,text] of [['PN',item.pn],['название',item.name]]){
    const b=el($('detail'),'button','Скопировать '+label)
    b.onclick=async()=>{try{await navigator.clipboard.writeText(text);b.textContent='Скопировано'}catch{b.textContent='Копирование недоступно'}}
  }
  $('modal').showModal()
}
let catalogFields = {}
const filterList = $('filterList')
const filterTemplate = filterList.firstElementChild.cloneNode(true)
const filterRows = () => Array.from(filterList.children)

function clearValue(row) {
  const select = row.querySelectorAll('select')[1]
  select.replaceChildren(new Option('Любое указанное', ''))
  select.disabled = true
}

function fillFields() {
  const kind = $('kind').value
  const keys = kind ? catalogFields[kind] || [] : [...new Set(Object.values(catalogFields).flat())]
  const sorted = [...keys].sort((a,b) => labels[a].localeCompare(labels[b], 'ru'))
  if (!filterList.children.length) filterList.append(filterTemplate.cloneNode(true))
  const used = filterRows().map(row => row.querySelector('select').value)
  for (const [i, row] of filterRows().entries()) {
    const [select,value] = row.querySelectorAll('select')
    select.id = i ? 'catalogField' + i : 'catalogField'
    value.id = i ? 'catalogValue' + i : 'catalogValue'
    const previous = select.value
    select.replaceChildren(new Option('Выберите характеристику', ''))
    for (const key of sorted)
      if (previous === key || !used.includes(key)) select.add(new Option(labels[key], key))
    select.disabled = !keys.length
    if (keys.includes(previous)) select.value = previous
    else clearValue(row)
    row.querySelector('button').disabled = !select.value && used.length === 1
  }
  $('addFilter').disabled = used.includes('') || used.length >= keys.length
}

$('addFilter').onclick = () => {
  const row = filterTemplate.cloneNode(true)
  for (const select of row.querySelectorAll('select')) select.removeAttribute('id')
  row.querySelector('select').value = ''
  clearValue(row)
  filterList.append(row)
  fillFields()
  row.querySelector('select').focus()
}
filterList.onchange = event => {
  const row = event.target.closest('.catalogFilters')
  if (row.querySelector('select') === event.target) clearValue(row)
  fillFields()
  load()
}
filterList.onclick = event => {
  const button = event.target.closest('.removeFilter')
  if (!button) return
  button.closest('.catalogFilters').remove()
  fillFields()
  load()
}

function fillValues(select, values, selected) {
  const entries = Object.entries(values).filter(([key]) => key)
  const total = entries.reduce((n, [,count]) => n + count, 0)
  select.replaceChildren(new Option('Любое указанное · ' + total, ''),
                         new Option('Не указано · ' + (values[''] || 0), '='))
  const collator = new Intl.Collator('ru', {numeric:true})
  entries.sort(([a],[b]) => parseFloat(a) - parseFloat(b) || collator.compare(a,b))
  for (const [value,count] of entries) select.add(new Option(engineering(value) + ' · ' + count, '=' + value))
  if (selected && !(selected.slice(1) in values) && selected !== '=')
    select.add(new Option(selected.slice(1) + ' · 0', selected))
  select.value = selected
  select.disabled = false
}

async function load(n = 0) {
  clearTimeout(timer)
  const id = ++serial
  try {
    const filters = {}
    for (const row of filterRows()) {
      const [key,value] = row.querySelectorAll('select')
      if (key.value) filters[key.value] = condition(row)
    }
    const fields = Object.keys(filters)
    const data = await api({
      filters, sort,desc,limit:Number($('pageSize').value),
      query: $('query').value,
      kind: $('kind').value,
      virtual: $('virtual').value,
      page: n
    })
    if (id !== serial) return
    labels = data.labels
    catalogFields = data.fields
    fillFields()
    for (const row of filterRows()) {
      const [key,value] = row.querySelectorAll('select')
      if(key.value)refreshCondition(row,data.options[key.value])
      else condition(row)
    }
    $('fieldTitle').hidden = !fields.length
    $('fieldTitle').textContent = fields.length === 1 ? labels[fields[0]] : 'Характеристики'
    page = data.page
    if ($('kind').length === 1)
      for (const kind of data.kinds) $('kind').add(new Option(kind, kind))
    catalogTools(fields,data)
    $('parsed').replaceChildren();
    specs($('parsed'), data.parsed)
    $('count').textContent = 'Найдено ' + data.count.toLocaleString('ru')
    $('rows').replaceChildren()
    for (const item of data.items) {
      const tr = el($('rows'), 'tr', '');
      tr.tabIndex = 0
      tr.onclick = () => $('sideMode').checked?sideCard(tr,item):show(item)
      tr.onfocus=()=>{if($('sideMode').checked)sideCard(tr,item)}
      tr.onkeydown = e => {
        if (e.key === 'Enter') tr.click()
        if($('sideMode').checked&&['ArrowUp','ArrowDown'].includes(e.key)){
          e.preventDefault()
          tr[e.key==='ArrowUp'?'previousElementSibling':'nextElementSibling']?.focus()
        }
      }
      el(tr, 'td', item.pn)
      const type = el(tr, 'td', item.specs?.kind || 'Без характеристик')
      if(item.corrected)el(type,'span','Ручная правка','tag')
      if (item.similarity) el(type, 'span', scoreLabel(item.similarity), 'tag')
      const title = el(tr, 'td', item.name)
      highlight(title,$('query').value)
      if (item.diff) showMarkingDiff(title, item.diff)
      else if (item.specs?.marking) el(title, 'div', item.specs.marking, 'tag')
      if (fields.length) {
        const cell = el(tr, 'td', '', 'catalogMeasure')
        for (const key of fields) {
          const prefix = fields.length > 1 ? labels[key].split(',')[0] + ' · ' : ''
          el(cell, 'div', prefix + (engineering(item.catalogValues[key]) || 'Не указано'))
        }
      }
      const td = el(tr, 'td', '')
      if (item.virtual) el(td, 'span', 'Виртуальный', 'tag v');
      else td.textContent = '—'
    }
    if (!data.count) el(el($('rows'), 'tr', ''), 'td', 'Совпадений нет. Проверьте запрос и фильтры.').colSpan = fields.length ? 5 : 4
    $('prev').disabled = !page;
    $('next').disabled = (page + 1) * data.limit >= data.count
    $('page').textContent = data.count ? (page + 1) + ' из ' + Math.ceil(data.count / data.limit) : '0 из 0'
  } catch (e) {
    if (id === serial) {
      $('parsed').textContent = e.message;
      $('rows').replaceChildren();
      $('count').textContent = '';
      $('page').textContent = '';
      $('prev').disabled = $('next').disabled = true
    }
  }
}
$('query').oninput = () => {
  serial++;
  clearTimeout(timer);
  timer = setTimeout(() => load(), 180)
}
$('kind').onchange = () => {
  const keys = catalogFields[$('kind').value] || []
  if ($('kind').value) {
    for (const row of filterRows())
      if (!keys.includes(row.querySelector('select').value)) row.remove()
  }
  fillFields()
  load()
}
$('virtual').onchange = () => load()

function reset(q = '') {
  sort='';desc=false
  $('query').value = q;
  $('kind').value = $('virtual').value = ''
  filterList.replaceChildren()
  fillFields()
  load()
}
$('clear').onclick = () => reset()
$('prev').onclick = () => {
  load(page - 1);
  scrollTo(0, 0)
}
$('next').onclick = () => {
  load(page + 1);
  scrollTo(0, 0)
}
$('close').onclick = () => $('modal').close()

function condition(row){
  const [key,value,op]=row.querySelectorAll('select')
  const [start,end]=row.querySelectorAll('input')
  const mode=op.value
  op.disabled=!key.value
  const bounds=['range','contains','<','>','<=','>='].includes(mode)
  row.querySelector('.bounds').hidden=!bounds
  start.placeholder=mode==='contains'?'Часть текста':'От · '+(labels[key.value]||'').split(', ').at(-1)
  if(mode!=='range'&&mode!=='contains')start.placeholder='Значение · '+(labels[key.value]||'').split(', ').at(-1)
  end.hidden=mode!=='range'
  value.parentElement.hidden=bounds||['set','empty'].includes(mode)
  value.multiple=mode==='in'
  value.title=value.multiple?'Выберите несколько значений с Ctrl или Shift':'Значение характеристики'
  if(mode==='=')return value.value
  const arg=mode==='in'?[...value.selectedOptions].map(x=>x.value.slice(1)).filter(Boolean):bounds?start.value:value.value.slice(1)
  return {op:mode,arg,end:end.value}
}
function refreshCondition(row,values){
  const value=row.querySelectorAll('select')[1]
  const c=condition(row)
  fillValues(value,values,value.value)
  if(c.op==='in'){
    for(const v of c.arg)if(![...value.options].some(o=>o.value==='='+v))value.add(new Option(engineering(v)+' · 0','='+v))
    for(const o of value.options)o.selected=c.arg.includes(o.value.slice(1))
  }
}
function highlight(cell,query){
  const words=query.trim().split(/\s+/).filter(Boolean)
  if(!words.length)return
  const re=new RegExp('('+words.map(w=>w.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&')).join('|')+')','ig')
  const parts=cell.textContent.split(re)
  cell.replaceChildren()
  parts.forEach((p,i)=>i%2?el(cell,'mark',p):cell.append(p))
}
function rememberUI(){
  if(!ready)return
  prefs={dark:$('dark').checked,compact:$('compact').checked,limit:$('pageSize').value,
    kind:$('kind').value,virtual:$('virtual').value,query:$('query').value,sort,desc,
    filters:filterRows().map(row=>[row.querySelector('select').value,condition(row)]).filter(([key])=>key)}
  api({action:'interface',options:prefs}).catch(e=>$('parsed').textContent=e.message)
}
function theme(){
  document.documentElement.classList.toggle('dark',$('dark').checked)
  document.body.classList.toggle('compact',$('compact').checked)
}
function catalogTools(fields,data){
  $('dbInfo').textContent=data.total.toLocaleString('ru')+' PN · '+$('updated').textContent
  $('sortFields').replaceChildren()
  function order(node,key){
    if(!key){node.onclick=null;return}
    node.title='Сортировать по столбцу'
    node.setAttribute('aria-sort',sort!==key?'none':desc?'descending':'ascending')
    node.onclick=()=>{desc=sort===key?!desc:false;sort=key;load()}
  }
  if(fields.length>1)for(const field of fields)order(el($('sortFields'),'button',labels[field]),field)
  const keys=['pn','kind','name',fields.length===1?fields[0]:null,'virtual']
  $('rows').closest('table').querySelectorAll('th').forEach((th,i)=>order(th,keys[i]))
  resizers()
  rememberUI()
}
function resizers(){
  for(const th of document.querySelectorAll('th')){
    if(th.querySelector('.handle'))continue
    const grip=el(th,'span','','handle')
    grip.title='Перетащите границу столбца'
    grip.onclick=e=>e.stopPropagation()
    grip.onpointerdown=e=>{
      e.preventDefault()
      const x=e.clientX,width=th.offsetWidth
      grip.setPointerCapture(e.pointerId)
      grip.onpointermove=ev=>{th.style.width=th.style.minWidth=Math.max(68,width+ev.clientX-x)+'px'}
      grip.onlostpointercapture=()=>grip.onpointermove=null
    }
  }
}
async function initCatalog(){
  try{prefs=await api({action:'interface'})}catch{prefs={}}
  $('dark').checked=!!prefs.dark
  $('compact').checked=!!prefs.compact
  theme()
  $('pageSize').value=prefs.limit||'50'
  $('query').value=prefs.query||''
  $('virtual').value=prefs.virtual||''
  sort=prefs.sort||'';desc=!!prefs.desc
  await load()
  if(prefs.kind||prefs.filters?.length){
    $('kind').value=prefs.kind||''
    for(const [i,[key,rule]] of (prefs.filters||[]).entries()){
      if(i)$('addFilter').click()
      fillFields()
      const row=filterRows().at(-1)
      const [field,value,op]=row.querySelectorAll('select')
      field.value=key;op.value=rule.op||'='
      value.multiple=rule.op==='in'
      const args=rule.op==='in'?rule.arg.map(v=>'='+v):[typeof rule==='string'?rule:'='+(rule.arg||'')]
      for(const v of args)if(v)value.add(new Option(v,v,true,true))
      const [a,b]=row.querySelectorAll('input')
      a.value=rule.arg||'';b.value=rule.end||''
    }
    await load()
  }
  ready=true
}
$('pageSize').onchange=()=>{load();if(job)drawPreview()}
$('dark').onchange=$('compact').onchange=()=>{theme();rememberUI()}

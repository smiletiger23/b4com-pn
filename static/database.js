// Изменения отправляются по PN вместе с токеном проверенного предпросмотра.
let diffRows = [],
  filtered = [],
  marked = new Set(),
  diffPage = 0,
  previewToken

function counted() {
  $('parseApply').disabled = !marked.size
  $('parseApply').textContent = 'Применить выбранные · ' + marked.size
}

function drawDiff(n = 0) {
  const size = 30,
    body = $('parseRows')
  diffPage = n
  body.replaceChildren()
  for (const r of filtered.slice(n * size, (n + 1) * size)) {
    const tr = el(body, 'tr', ''),
      td = el(tr, 'td', '')
    td.style.cssText = 'width:36%;min-width:210px;white-space:normal;overflow-wrap:anywhere'
    const label = el(td, 'label', '', 'check')
    if (!r.error) {
      const cb = el(label, 'input', '')
      cb.type = 'checkbox';
      cb.checked = marked.has(r.pn)
      cb.onchange = () => {
        if (cb.checked) marked.add(r.pn);
        else marked.delete(r.pn);
        counted()
      }
    }
    el(label, 'b', r.pn);
    if (r.partial) el(td, 'span', 'Частично', 'tag')
    el(td, 'small', r.name)
    if (r.error) {
      el(tr, 'td', r.error, 'warn').colSpan = 3;
      continue
    }
    td.rowSpan = r.fields.length
    r.fields.forEach(([field, a, b], i) => {
      const row = i ? el(body, 'tr', '') : tr
      el(row, 'td', field)
      el(row, 'td', a).style.cssText = 'background:#fff2ed;min-width:110px'
      el(row, 'td', b).style.background = '#e3f7f0'
    })
  }
  $('parsePage').textContent = filtered.length ? 'Страница ' + (n + 1) + ' из ' + Math.ceil(filtered.length / size) : 'Нет результатов'
  $('parsePrev').disabled = !n;
  $('parseNext').disabled = (n + 1) * size >= filtered.length
  counted()
}

function filterDiff() {
  const q = $('parseFilter').value.trim().toLowerCase()
  filtered = diffRows.filter(r => [r.pn, r.name, r.fields, r.error].join(' ').toLowerCase().includes(q))
  drawDiff()
}
$('parseFilter').oninput = filterDiff
$('parsePrev').onclick = () => drawDiff(diffPage - 1)
$('parseNext').onclick = () => drawDiff(diffPage + 1)
$('selectPage').onclick = () => {
  for (const r of filtered)
    if (!r.error) marked.add(r.pn);
  drawDiff(diffPage)
}
$('clearPage').onclick = () => {
  marked.clear();
  drawDiff(diffPage)
}
$('parseClose').onclick = () => $('parseDialog').close()

function displayValue(v) {
  return v == null ? '—' : typeof v === 'object' ? engineering(v.value + ' ' + v.unit) : v
}
$('reparse').onclick = async () => {
  $('parseTools').hidden = true;
  $('parseStatus').textContent = 'Сравниваем сохранённые характеристики с результатами парсера…'
  $('parseDialog').showModal();
  $('reparse').disabled = true
  try {
    const p = await api({
      action: 'preview_parse'
    })
    previewToken = p.token;
    marked.clear();
    $('parseFilter').value = ''
    diffRows = [...p.changes, ...p.errors].sort((a, b) => byPN(a.pn, b.pn))
    for (const r of p.changes) {
      r.fields = []

      for (const key of new Set([...Object.keys(r.before), ...Object.keys(r.after)])) {
        const a = displayValue(r.before[key]),
          b = displayValue(r.after[key])
        if (a !== b) r.fields.push([(p.labels[key] || key).split(',')[0], a, b])
      }
    }
    $('parseStatus').textContent = 'Проверено ' + p.total + ' · Изменения у ' + p.changes.length + ' PN · Ошибок ' + p.errors.length + '. База не изменена.'
    $('parseTools').hidden = !diffRows.length;
    filterDiff()
  } catch (e) {
    $('parseStatus').textContent = e.message
  } finally {
    $('reparse').disabled = false
  }
}
$('parseApply').onclick = async () => {
  if (!confirm('Обновить характеристики выбранных PN (' + marked.size + ')? Старая база будет сохранена. Текущий подбор поставки потребуется повторить.')) return
  $('parseDialog').inert = true
  try {
    const r = await api({
      action: 'apply_parse',
      token: previewToken,
      codes: [...marked]
    })
    $('result').hidden = true;
    $('parseTools').hidden = true
    $('message').textContent = ''
    $('dbMessage').textContent = $('parseStatus').textContent = 'Обновлено PN — ' + r.updated + '. Резервная копия — ' + r.backup
    load()
    loadDiagnostics()
  } catch (e) {
    $('parseStatus').textContent = e.message
  } finally {
    $('parseDialog').inert = false
  }
}

const diagGroups = {
  total: ['Всего PN', 'Все компоненты каталога с результатом текущего разбора.'],
  parsed: ['Разобрано', 'Определены тип и основная характеристика или модель. Новые значения можно проверить в сравнении результатов.'],
  partial: ['Частично', 'Извлечены параметры, но нет маркировки или номинала. Частичное совпадение не даёт автоматической подстановки.'],
  errors: ['Ошибки парсинга', 'Парсер попытался разобрать название, но не определил обязательное поле или нашёл противоречие.'],
  possible: ['Возможно распознать', 'Парсер извлёк тип и номинал без надёжного правила. Это подсказка для проверки. В базу автоматически не записывается.'],
  unsupported: ['Не поддерживаются', 'Для этих названий нет подходящего правила разбора. Они доступны для ручного выбора.'],
  empty: ['Без характеристик', 'Записи без сохранённых характеристик. Это срез каталога, он пересекается с другими группами.'],
  missing: ['Строки без PN', 'Строки последнего импорта, которые не попали в каталог. Указаны номера строк Excel.']
}
let diagGroup = 'errors', diagPage = 0, diagRequest = 0, diagTimer
for (const [key,[title]] of Object.entries(diagGroups)) {
  const button = el($('diagCards'), 'button', title)
  button.dataset.group = key
  el(button, 'strong', '—')
  button.onclick = () => {
    diagGroup = key
    $('diagQuery').value = ''
    loadDiagnostics()
  }
}
function diagDetails(row, names) {
  $('title').textContent = row.pn ? 'Диагностика PN ' + row.pn : 'Строка Excel ' + row.row
  const box = $('detail')
  box.replaceChildren()
  el(box, 'p', row.name)
  el(box, 'b', row.reason)
  if(row.pn)editLink(box,row.pn)
  const keys = new Set([...Object.keys(row.saved), ...Object.keys(row.specs)])
  if (keys.size) {
    const table = el(box, 'table', '')
    const head = el(table, 'tr', '')
    for (const label of ['Поле','В базе','Разобрано']) el(head, 'th', label)
    for (const key of keys) {
      const tr = el(table, 'tr', '')
      el(tr, 'td', names[key] || key)
      el(tr, 'td', displayValue(row.saved[key]))
      el(tr, 'td', displayValue(row.specs[key]))
    }
  }
  $('modal').showModal()
}
async function loadDiagnostics(page = 0) {
  clearTimeout(diagTimer)
  const request = ++diagRequest
  $('diagCount').textContent = 'Проверяем…'
  $('diagNote').textContent = diagGroups[diagGroup][1]
  for (const button of $('diagCards').children)
    button.setAttribute('aria-pressed', button.dataset.group === diagGroup)
  $('diagPrev').disabled = $('diagNext').disabled = true
  $('diagRows').replaceChildren()
  $('diagPage').textContent = ''
  try {
    const data = await api({action:'diagnostics', group:diagGroup, query:$('diagQuery').value, page})
    if (request !== diagRequest) return
    for (const button of $('diagCards').children)
      button.lastElementChild.textContent = data.counts[button.dataset.group].toLocaleString('ru')
    $('diagCount').textContent = 'Найдено ' + data.count.toLocaleString('ru')
    for (const row of data.items) {
      const tr = el($('diagRows'), 'tr', '')
      el(tr, 'td', row.pn || 'Строка ' + row.row)
      el(tr, 'td', row.name)
      el(tr, 'td', row.reason)
      el(el(tr, 'td', ''), 'button', 'Подробнее').onclick = () => diagDetails(row, data.labels)
    }
    $('diagRows').closest('div').scrollTop = 0
    diagPage = data.page
    $('diagPage').textContent = data.count ? (diagPage+1) + ' из ' + Math.ceil(data.count/data.limit) : 'Нет записей'
    $('diagPrev').disabled = !diagPage
    $('diagNext').disabled = (diagPage+1)*data.limit >= data.count
  } catch(e) {
    if (request === diagRequest) $('diagCount').textContent = e.message
  }
}
$('diagPrev').onclick = () => loadDiagnostics(diagPage-1)
$('diagNext').onclick = () => loadDiagnostics(diagPage+1)
$('diagRefresh').onclick = () => loadDiagnostics()
$('diagQuery').oninput = () => {
  ++diagRequest
  clearTimeout(diagTimer)
  diagTimer = setTimeout(() => loadDiagnostics(), 180)
}

async function storageStatus(){
  try{
    const {folder}=await api({action:'storage'})
    $('storageStatus').textContent=folder ? 'Общая база · '+folder : 'Локальная база'
  }catch(e){$('storageStatus').textContent=e.message}
}
$('storageOpen').onclick=async()=>{
  const dialog=$('storageDialog')
  $('storageError').textContent=''
  $('storageFolders').hidden=true
  dialog.showModal()
  try{
    const {folder}=await api({action:'storage'})
    $('storagePath').value=folder
  }catch(e){$('storageError').textContent=e.message}
}
$('storageClose').onclick=()=>$('storageDialog').close()
$('storageBrowse').onclick=async()=>{
  const folders=$('storageFolders')
  try{
    const result=await api({action:'storage',browse:$('storagePath').value})
    $('storagePath').value=result.path
    folders.replaceChildren(new Option('Выбрать подпапку',''),new Option('На уровень выше',result.parent))
    const sep=result.path.includes('\\')?'\\':'/'
    for(const name of result.folders){
      const prefix=result.path.endsWith(sep)?result.path:result.path+sep
      folders.add(new Option(name,prefix+name))
    }
    folders.hidden=false
    $('storageError').textContent=''
  }catch(e){folders.hidden=true;$('storageError').textContent=e.message}
}
$('storageFolders').onchange=()=>{
  const value=$('storageFolders').value
  if(!value)return
  $('storagePath').value=value
  $('storageBrowse').click()
}
$('storageSave').onclick=async()=>{
  $('storageSave').disabled=true
  try{
    await api({action:'storage',folder:$('storagePath').value})
    location.reload()
  }catch(e){$('storageError').textContent=e.message}
  finally{$('storageSave').disabled=false}
}

async function storage(fn){
  $('storageStatus').textContent='Обработка…'
  try{await fn();$('storageStatus').textContent='Готово'}
  catch(e){$('storageStatus').textContent=e.message}
}
async function backups(){
  const names=await api({action:'backups'})
  $('backups').replaceChildren(...names.map(name=>new Option(name.slice(0,19).replace('_',' '),name)))
  $('restore').disabled=!names.length
}
$('backup').onclick=()=>storage(async()=>{await api({action:'backup'});await backups()})
$('restore').onclick=()=>storage(async()=>{
  if(!confirm('Заменить базу, решения и настройки выбранной копией? Текущее состояние сохранится в новой копии. Поставку потребуется обработать заново.'))return
  await api({action:'restore',name:$('backups').value})
  location.reload()
})
for(const action of ['export_db','export_memory','export_settings']){
  $(action).onclick=()=>storage(async()=>{
    const data=await api({action})
    const link=document.createElement('a')
    link.download=action+'.json'
    link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),5000)
  })
}
for(const action of ['import_settings','import_memory']){
  $(action).onclick=()=>{
    const file=$('transferFile')
    file.value=''
    file.onchange=()=>storage(async()=>{
      const payload=JSON.parse(await file.files[0].text())
      const box=$('conflicts')
      box.replaceChildren()
      if(action==='import_settings'){
        if(!confirm('Заменить настройки подбора из файла?'))return
        await api({action,payload});rulesData=await getRules();ruleCount();load();await backups()
        return
      }
      const plan=await api({action,payload})
      el(box,'p','Конфликтов — '+plan.conflicts.length+'. Отметьте решения для замены. Остальные конфликты будут пропущены.')
      for(const c of plan.conflicts){
        const label=el(box,'label',c.name+' · '+c.old.join(', ')+' → '+c.new,'check')
        Object.assign(el(label,'input',''),{type:'checkbox',value:c.name})
      }
      el(box,'button','Добавить новые и заменить отмеченные','primary').onclick=()=>storage(async()=>{
        const replace=[...box.querySelectorAll('input:checked')].map(i=>i.value)
        await api({action,payload,replace})
        box.replaceChildren();await loadMemory();await backups()
      })
    })
    file.click()
  }
}
backups().catch(e=>$('storageStatus').textContent=e.message)

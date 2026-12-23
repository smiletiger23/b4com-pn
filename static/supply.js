// Ручные решения относятся к текущей поставке. Сохранение в mappings.json запрашивается отдельно.
let job, choices, list, pos, fileName
async function sendFile(route, data, column = '', confirmation = '') {
  const response = await fetch('/' + route, {
    method: 'POST',
    headers: {
      'X-PN': 'xlsx', 'X-Confirm-Import': confirmation, 'X-Name':encodeURIComponent(data.name || ''),
      'X-Exact-Name': $('exactName').checked ? 'yes' : 'no',
      'X-Virtual': $('pnMode').value,
      'X-Column': encodeURIComponent(column)
    },
    body: data
  })
  if (!response.ok) {
    const result=await response.json()
    if(route==='update' && result.preview)return result
    throw Error(result.error)
  }
  return ['export','consolidate'].includes(route) ? response.blob() : response.json()
}
async function busy(fn, status = 'message') {
  const controls = ['match', 'configure', 'update', 'reparse', 'download', 'many', 'none', 'saved', 'pnMode', 'exactName', 'supply', 'column']
  for (const id of controls) $(id).disabled = true
  $(status).classList.remove('error')
  $(status).textContent = 'Обработка файла…'
  $(status).setAttribute('aria-busy','true')
  const meter=el($(status),'progress','')
  const title=$(status).firstChild
  const polling=setInterval(async()=>{
    try{
      const p=await api({action:'meter'})
      if(!meter.isConnected||!p.title)return
      title.textContent=p.title+(p.total?' · '+p.current+' из '+p.total:'…')
      if(p.total){meter.max=p.total;meter.value=p.current}
      else meter.removeAttribute('value')
    }catch{/* Ошибку основного запроса выведет busy. */}
  },500)
  try {
    await fn()
  } catch (e) {
    $(status).classList.add('error')
    $(status).textContent = e.message
  } finally {
    clearInterval(polling)
    meter.remove()
    $(status).removeAttribute('aria-busy')
    for (const id of controls) $(id).disabled = false
  }
}

function outsidePNMode(code) {
  const mode=$('pnMode').value
  const virtual=/^(24|29)/.test(code)
  return mode==='yes' && !virtual || mode==='real' && virtual
}
function needsWarning(g) {
  return g.saved && outsidePNMode(g.saved) && !Object.hasOwn(choices, g.name)
}

function warningText(g) {
  return 'По вашему прошлому выбору подставлен ' + (/^(24|29)/.test(g.saved) ? 'виртуальный' : 'невиртуальный') + ' PN ' + g.saved + '. ' + (g.rows.length === 1 ? 'Строка ' : 'Строки ') + g.rows.join(', ') + '.'
}

function summary() {
  const box = $('pastWarning'),
    warnings = job.groups.filter(needsWarning)
  box.replaceChildren();
  box.hidden = !warnings.length
  if (warnings.length) {
    el(box, 'strong', 'Сохранённые решения применены вне выбранного фильтра PN.')
    for (const g of warnings) el(box, 'div', warningText(g) + ' ' + g.name)
  }
  drawPreview()
  $('preflight').textContent=checks()
  const s = currentStats()
  $('stats').replaceChildren()
  for(const [label,count] of [
    ['Всего строк',s.total],['Один PN',s.one],['Несколько PN',s.many],
    ['Без совпадений',s.none],['Из памяти',s.remembered]
  ]){
    const cell=el($('stats'),'div',label)
    el(cell,'b',count.toLocaleString('ru'))
  }
  $('manualCount').textContent='Решений вручную — '+Object.keys(choices).length
  $('summary').textContent = 'Строк с названием — ' + s.total + ' · Один PN — ' + s.one + ' (из них по памяти — ' + s.remembered + ') · Несколько — ' + s.many + ' · Без совпадений — ' + s.none + ' · Решений вручную — ' + Object.keys(choices).length
}
// Нативный input остаётся доступен с клавиатуры и принимает перетаскивание.
const dropZone=$('drop')
for(const event of ['dragenter','dragover']){
  dropZone.addEventListener(event,e=>{
    e.preventDefault()
    if(!$('supply').disabled)dropZone.classList.add('dragging')
  })
}
dropZone.addEventListener('dragleave',()=>dropZone.classList.remove('dragging'))
dropZone.addEventListener('drop',e=>{
  e.preventDefault()
  dropZone.classList.remove('dragging')
  if($('supply').disabled)return
  const files=e.dataTransfer.files
  if(files.length!==1||!files[0].name.toLowerCase().endsWith('.xlsx')){
    $('message').textContent='Перетащите один файл XLSX.'
    $('message').classList.add('error')
    return
  }
  $('supply').files=files
  $('supply').dispatchEvent(new Event('change'))
})
$('supply').addEventListener('change',()=>{
  const file=$('supply').files[0]
  $('fileTitle').textContent=file?file.name:'Перетащите таблицу сюда'
  $('fileMeta').textContent=file?Math.max(1,Math.ceil(file.size/1024)).toLocaleString('ru')+' КБ':'Excel · .xlsx · до 32 МБ'
  $('pickLabel').textContent=file?'Заменить файл':'Выбрать файл'
})
$('pnMode').onchange = $('exactName').onchange = $('supply').onchange = $('column').oninput = () => {
  $('result').hidden = true;
  $('message').textContent = ''
}
$('match').onclick = () => busy(async () => {
  const file = $('supply').files[0]
  if (!file) throw Error('Выберите файл поставки.')
  $('result').hidden = true
  await pendingSave
  job = await sendFile('match', file, layout?'@pn:'+JSON.stringify(layout):$('column').value)
  fileName = file.name.replace(/\.xlsx$/i, '') + '_PN.xlsx'
  choices = Object.create(null);
  initPreview()
  $('sessionBox').hidden=true
  $('autosave').textContent='Сессия сохранена. Новый подбор заменит её.'
  summary();
  $('result').hidden = false;
  $('result').scrollIntoView({block: 'nearest'})
  $('message').textContent = ''
})
$('update').onclick = () => $('catalogFile').click()
$('catalogFile').onchange = () => {
  const file = $('catalogFile').files[0];
  $('catalogFile').value = ''
  if (!file || !confirm('Обновить базу из выгрузки «' + file.name + '»? Столбцы PN и названия определяются по заголовкам. Если старые PN изменены или отсутствуют, появится список изменений для проверки. Текущий подбор будет сброшен.')) return
  busy(async () => {
    let r = await sendFile('update', file)
    while(r.preview){
      if(!await confirmReplacement(r.preview)){
        $('dbMessage').textContent='Обновление отменено. База не изменена.'
        return
      }
      r=await sendFile('update', file, '', r.preview.token)
    }
    $('updated').textContent = r.updated
    $('result').hidden = true;
    $('dbMessage').textContent = 'База обновлена. Удалено — '+r.removed+'. Изменено — '+r.renamed+'. Без изменений — ' + r.unchanged + '. Новых PN — ' + r.added + '. В базе ' + r.count + ' PN. Строк без PN — ' + r.no_pn + (r.backup ? '. Резервная копия — ' + r.backup : '. Создана новая база.')
    $('message').textContent = '';
    load(page);
    loadMemory()
    loadDiagnostics()
  }, 'dbMessage')
}
$('download').onclick = () => busy(async () => {
  $('preflight').textContent=checks()
  const blob = await sendFile('export', JSON.stringify({
    token: job.token,
    choices,report:$('report').checked
  }))
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = fileName;
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  $('message').textContent = 'Файл подготовлен.'
})

function scoreLabel(score) {
  return score === 100 ? 'Точное совпадение' : 'Сходство ' + score + '%'
}

function candidateButton(box,code,score){
  const button=el(box,'button','')
  const id=el(button,'div','')
  const number=box.querySelectorAll('button').length
  el(id,'b',(number<=9?number+' · ':'')+code)
  const completeness=list[pos].scores[code]
  if(completeness!=null)el(id,'span',completeness+'% полноты','tag')
  if(/^(24|29)/.test(code))el(id,'div','Виртуальный','tag v')
  const info=el(button,'div','')
  const exact=list[pos].nameMatches?.[code]
  if(exact)el(info,'div',exact,'tag')
  if (score) el(info, 'div', score.common
    ? 'Совпало параметров — ' + score.common + ' из ' + score.total
    : scoreLabel(score.score), 'tag')
  if (score?.diff) showMarkingDiff(info, score.diff)
  el(info,'div',job.catalog[code])
  button.onclick=()=>choose(code)
}
function options() {
  const q = $('manual').value.trim().toLowerCase()
  const hits = q ? Object.keys(job.catalog).filter(k => q.split(/\s+/).every(t => (k + ' ' + job.catalog[k]).toLowerCase().includes(t))).sort(byPN).slice(0, 100) : [...list[pos].hits]
  if (!q && list[pos].saved && !hits.includes(list[pos].saved)) hits.push(list[pos].saved)
  if (!q) hits.sort((a,b)=>(list[pos].scores[b]||0)-(list[pos].scores[a]||0)||byPN(a,b))
  const box = $('options');
  box.replaceChildren();
  box.scrollTop = 0
  if (!q && list[pos].suggestions?.length) {
    el(box, 'div', list[pos].suggestions[0].common
      ? 'Похожие характеристики без точной модели. Проверьте совместимость.'
      : 'Похожие маркировки. Проверьте исполнение перед выбором.', 'warn')
    for (const s of list[pos].suggestions) {
      candidateButton(box,s.pn,s)
    }
    return
  }
  if (!hits.length) el(box, 'small', q ? 'Совпадений нет' : 'Введите номер или часть названия для ручного поиска.')
  for (const pn of hits) {
    candidateButton(box,pn)
  }
}

function showGroup() {
  const g = list[pos]
  renderQueue()
  $('progress').textContent = (pos + 1) + ' из ' + list.length + ' · Строка ' + g.rows[0] + ' · Повторов в таблице ' + g.rows.length
  $('why').open=false
  $('explanation').replaceChildren()
  $('original').textContent = g.name
  $('selection').textContent = Object.hasOwn(choices, g.name) ? 'Решение — ' + (choices[g.name] || 'оставить пустым') : 'Вариантов — ' + g.hits.length
  $('remember').checked = false
  $('saveError').textContent = g.missing ? 'Сохранённый PN ' + g.missing + ' отсутствует в базе. Выберите другой номер.' : ''
  if (needsWarning(g)) $('saveError').textContent = warningText(g)
  if(g.warning)$('saveError').textContent+=' '+g.warning
  if (g.saved && !Object.hasOwn(choices, g.name)) $('selection').textContent = 'Запомненный PN — ' + g.saved
  $('back').disabled = !pos;
  $('manual').value = '';
  options()
  // Старые кнопки удаляются при смене строки. Возвращаем фокус внутрь диалога.
  if (!$('resolve').open) $('resolve').showModal()
  const target = $('options').querySelector('button') || $('original')
  target.focus({preventScroll:true})
  target.scrollIntoView({block:'nearest'})
}

function review(multiple) {
  list = job.groups.filter(g => multiple === 'saved' ? g.saved : !g.saved && (multiple ? g.hits.length>1 : !g.hits.length))
  if (!list.length) {
    $('message').textContent = 'Таких строк нет.';
    return
  }
  reviewMode=multiple
  pos = Math.max(0, list.findIndex(g => !Object.hasOwn(choices, g.name)))
  if(resumePoint?.mode===multiple)pos=Math.min(resumePoint.pos,list.length-1)
  resumePoint={mode:multiple,pos}
  saveProgress(pos)
  showGroup()
}

function advance() {
  saveProgress(pos+1)
  if (pos + 1 >= list.length) $('resolve').close();
  else {
    pos++;
    showGroup()
  }
}
async function choose(code) {
  const g = list[pos]
  if (code && $('remember').checked) {
    const modal = $('resolve')
    modal.inert = true
    try {
      await sendFile('remember', JSON.stringify({
        token: job.token,
        name: g.name,
        pn: code
      }))
      $('message').textContent = 'Запомнено для следующих поставок — ' + code
    } catch (e) {
      $('saveError').textContent = e.message;
      return
    } finally {
      modal.inert = false
    }
  }
  historyStack.push([g.name,choices[g.name]])
  choices[g.name] = code;
  summary();
  advance()
}
$('saved').onclick = () => review('saved')
$('many').onclick = () => review(true);
$('none').onclick = () => review(false)
$('manual').oninput = options;
$('skip').onclick = advance;
$('blank').onclick = () => choose('')
$('back').onclick = () => {
  pos--;
  showGroup()
  saveProgress(pos)
};
$('done').onclick = () => $('resolve').close()
$('undo').onclick = () => {
  delete choices[list[pos].name];
  saveProgress(pos)
  summary();
  showGroup()
}

const byPN = new Intl.Collator('ru', {
  numeric: true
}).compare

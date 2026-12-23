// При возврате из кеша браузера соединение нужно открыть заново.
let tabConnection
window.addEventListener('pageshow', () => { tabConnection = new EventSource('/tab') })
window.addEventListener('pagehide', () => tabConnection?.close())

let rulesData, draft
function ruleCount() {
  $('catalogRules').textContent = 'Сходство от ' + rulesData.minimum + '%'
  const count = Object.values(rulesData.ignored).reduce((n, modes) => n + Object.keys(modes).length, 0)
  $('configure').textContent = 'Настроить совпадения' + (count ? ' · изменений ' + count : '')
}
function renderRules() {
  const kind = $('ruleKind').value
  const fields = rulesData.fields[kind]
  const box = $('ruleFields')
  box.replaceChildren()
  const modes = draft[kind] ??= {}
  for (const field of fields) {
    const label = el(box, 'label', '')
    el(label, 'span', rulesData.labels[field])
    const select = el(label, 'select', '')
    const weight = el(label,'input','')
    Object.assign(weight,{type:'number',min:1,max:100,value:rulesData.weights[kind][field],title:'Вес параметра',required:true})
    weight.setAttribute('aria-label','Вес · '+rulesData.labels[field])
    weight.oninput=()=>{rulesData.weights[kind][field]=weight.valueAsNumber}
    const required=el(label,'input','')
    required.type='checkbox'
    required.title='Обязательно для автоподбора'
    required.checked=(mandatory[kind]||[]).includes(field)
    required.onchange=()=>{
      mandatory[kind]=fields.filter((f,i)=>box.querySelectorAll('input[type=checkbox]')[i].checked)
      if(required.checked&&select.value==='ignore'){select.value='strict';modes[field]='strict'}
    }
    select.name = field
    select.add(new Option('Сравнивать', 'strict'))
    select.add(new Option('Не сравнивать, если нет в базе', 'missing'))
    select.add(new Option('Всегда игнорировать', 'ignore'))
    select.value = modes[field] || 'missing'
    select.onchange = () => { modes[field] = select.value; if(select.value==='ignore'){required.checked=false;required.onchange()} }
  }
  $('ruleHint').textContent = fields.includes('marking')
    ? 'Без маркировки нет других характеристик для сравнения. Используйте ручной выбор или память.'
    : 'Если в поставке нет значения, оно не участвует в сравнении. Для автоподбора должно совпасть хотя бы одно значение.'
}
function getRules() { return api({action:'preferences'}) }
getRules().then(data => { rulesData = data; ruleCount() }).catch(e => $('message').textContent = e.message)
$('configure').onclick = async () => {
  try {
    mandatory=(await api({action:'dictionary'})).required
    rulesData = await getRules()
    for (const [mode, value] of Object.entries(rulesData.preference_policy)) $('prefer-'+mode).value=value
    $('minSimilarity').value = rulesData.minimum
    $('defaultSimilarity').textContent = 'Сбросить до ' + rulesData.defaultMinimum + '%'
    draft = structuredClone(rulesData.ignored)
    const select = $('ruleKind')
    const last = select.value
    select.replaceChildren()
    for (const kind of Object.keys(rulesData.fields)) select.add(new Option(kind, kind))
    if (last) select.value = last
    $('ruleError').textContent = ''
    renderRules()
    $('rules').showModal()
  } catch(e) { $('message').textContent = e.message }
}
$('catalogRules').onclick = $('configure').onclick
$('defaultSimilarity').onclick = () => { $('minSimilarity').value = rulesData.defaultMinimum }
$('ruleKind').onchange = renderRules
$('resetRules').onclick = () => { const k=$('ruleKind').value; draft[k]={};mandatory[k]=[]; rulesData.weights[k]={...rulesData.defaultWeights[k]}; renderRules() }
$('cancelRules').onclick = () => $('rules').close()
$('saveRules').onclick = async () => {
  try {
    if (![...$('rules').querySelectorAll('input')].every(i=>i.reportValidity())) return
    await api({action:'dictionary',required:mandatory})
    const preference_policy=Object.fromEntries(['all','virtual','real'].map(mode=>[mode,$('prefer-'+mode).value]))
    rulesData = await api({action:'preferences', preference_policy, ignored:draft, weights:rulesData.weights, minimum:$('minSimilarity').valueAsNumber})
    load(0)
    ruleCount()
    $('rules').close()
    $('message').textContent = 'Настройки сохранены. Они применятся при следующем подборе.'
  } catch(e) { $('ruleError').textContent = e.message }
}

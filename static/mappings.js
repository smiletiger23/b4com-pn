// Постоянные решения оператора. При редактировании передаём и прежнюю привязку.
let memory = [],
  directory = new Map(),
  memPage = 0,
  editing, revision = 0
async function loadMemory(notice = '') {
  const id = ++revision
  $('memoryStatus').textContent = 'Загрузка…'
  try {
    const data = await api({
      action: 'list_mappings'
    })
    if (id !== revision) return
    memory = data.entries.sort((a, b) => byPN(a.pn, b.pn))
    directory = new Map(Object.entries(data.catalog))
    $('memoryStatus').textContent = notice
    renderMemory(memPage)
  } catch (e) {
    $('memoryStatus').textContent = e.message
  }
}

function termsMatch(query, text) {
  return query.toLowerCase().trim().split(/\s+/).every(t => text.toLowerCase().includes(t))
}

function renderMemory(n = 0) {
  const body = $('memoryRows'),
    query = $('memoryQuery').value
  const found = memory.filter(r => termsMatch(query, [r.name, r.pn, directory.get(r.pn)].join(' ')))
  const pages = Math.ceil(found.length / 25)
  memPage = Math.max(0, Math.min(n, pages - 1))
  $('memoryCount').textContent = found.length + ' из ' + memory.length
  $('memoryNav').hidden = pages < 2
  $('memPage').textContent = (memPage + 1) + ' из ' + pages
  $('memPrev').disabled = !memPage;
  $('memNext').disabled = memPage + 1 >= pages
  body.replaceChildren()
  if (!found.length) el(el(body, 'tr', ''), 'td', memory.length ? 'Нет совпадений' : 'Пока нет запомненных решений').colSpan = 5
  for (const r of found.slice(memPage * 25, memPage * 25 + 25)) {
    const tr = el(body, 'tr', '')
    tr.style.cursor = 'default'
    el(tr, 'td', r.name).style.cssText = 'font:inherit;color:inherit;overflow-wrap:anywhere;min-width:180px'
    const code = el(tr, 'td', r.pn)
    if (/^(24|29)/.test(r.pn)) el(code, 'span', 'Виртуальный', 'tag v')
    const usage=el(tr,'td','','usage')
    el(usage,'small','Применений — '+(r.uses||0))
    if(r.last)el(usage,'small','Последний раз '+r.last.replace('T',' '))
    else el(usage,'small','Ещё не применялось')
    el(usage,'span',r.status,r.status==='Проверено'?'tag':'warn')
    el(tr, 'td', directory.get(r.pn) || 'PN отсутствует в базе', directory.has(r.pn) ? '' : 'warn')
    const actions = el(tr, 'td', '')
    el(actions, 'button', 'Изменить').onclick = () => openMemory(r)
    const del = el(actions, 'button', 'Удалить', 'warn')
    del.onclick = async () => {
      if (!confirm('Удалить решение для «' + r.name + '» → PN ' + r.pn + '? Компонент останется в каталоге.')) return
      try {
        await api({
          action: 'delete_mapping',
          original: r.name,
          previous: r.pn
        })
        await loadMemory('Решение удалено.')
      } catch (e) {
        $('memoryStatus').textContent = e.message
      }
    }
  }
}

function openMemory(r = null) {
  editing = r
  $('memTitle').textContent = r ? 'Изменить решение' : 'Добавить решение'
  $('memName').value = r?.name || '';
  $('memCode').value = r?.pn || ''
  $('memError').textContent = '';
  memMatches();
  $('memoryDialog').showModal()
}
$('newMemory').onclick = () => openMemory()

function memMatches() {
  const q = $('memCode').value.trim(),
    box = $('memMatches')
  box.replaceChildren()
  if (directory.has(q)) {
    el(box, 'strong', directory.get(q));
    return
  }
  if (!q) return
  let count = 0
  for (const [code, name] of directory) {
    if (!termsMatch(q, code + ' ' + name)) continue
    const button = el(box, 'button', code + ' — ' + name)
    button.style.cssText = 'width:100%;text-align:left;margin:2px 0'
    button.onclick = () => {
      $('memCode').value = code;
      memMatches()
    }
    if (++count === 40) break
  }
  if (!count) el(box, 'small', 'PN не найден. Укажите другой номер или название.')
}
$('memCode').oninput = memMatches
$('memCancel').onclick = () => $('memoryDialog').close()
$('memSave').onclick = async () => {
  $('memSave').disabled = true
  try {
    await api({
      action: editing ? 'edit_mapping' : 'create_mapping',
      original: editing?.name,
      previous: editing?.pn,
      name: $('memName').value,
      pn: $('memCode').value
    })
    if (!editing) {
      $('memoryQuery').value = $('memCode').value.trim();
      memPage = 0
    }
    $('memoryDialog').close();
    await loadMemory('Решение сохранено.')
  } catch (e) {
    $('memError').textContent = e.message
  } finally {
    $('memSave').disabled = false
  }
}
$('refreshMemory').onclick = () => loadMemory()
$('memoryQuery').oninput = () => renderMemory()
$('memPrev').onclick = () => renderMemory(memPage - 1)
$('memNext').onclick = () => renderMemory(memPage + 1)

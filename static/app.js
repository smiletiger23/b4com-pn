// Общие функции интерфейса, вкладки и запросы к серверу.

const $ = id => document.getElementById(id)
const appTitle = document.title
const tabs = Array.from(document.querySelectorAll('[role=tab]'))

function activateTab(active) {
  $('side').hidden=true
  if (active.id === "tabMPN") mpnOpen()
  if (active.id === "tabVirtual") loadVirtualGroups()
  if (active.id === "tabDB") { storageStatus(); loadMemory(); loadDiagnostics() }
  for (const tab of tabs) {
    const selected = tab === active
    tab.setAttribute('aria-selected', String(selected))
    tab.tabIndex = selected ? 0 : -1
    $(tab.getAttribute('aria-controls')).hidden = !selected
  }
  document.title = appTitle + ' · ' + active.textContent.trim()
}
tabs.forEach((tab, i) => {
  tab.onclick = () => activateTab(tab)
  tab.onkeydown = e => {
    const next = {
      ArrowLeft: (i + tabs.length - 1) % tabs.length,
      ArrowRight: (i + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1
    } [e.key]
    if (next === undefined) return
    e.preventDefault();
    activateTab(tabs[next]);
    tabs[next].focus()
  }
})
function el(parent, tag, text, cls = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  parent.append(node);
  return node
}
async function api(data) {
  const response = await fetch('/api', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(data)
  })
  const obj = await response.json()
  if (!response.ok) throw Error(obj.error)
  return obj
}

let prefs={}, sort='', desc=false, ready=false

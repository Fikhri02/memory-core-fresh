// Reads ChatGPT chats from a signed-in chatgpt.com tab and turns them into short digests.
// Paste the whole file into the page, then use window.learnChat (log-chatgpt mode has the steps).
// It only sends GET requests, only to the addresses `allowed` accepts. The access token stays in here.
(() => {
  const HOST = 'https://chatgpt.com'
  // How ChatGPT lists Projects and the chats in one ({id} is the Project). Empty means not known:
  // list() then answers projects: "unknown", so the person can be told Project chats were not checked.
  const PROJECT_PATHS = { projects: '', chats: '' }
  const CAPS = { code: 1200, answer: 2500, chat: 8000 }
  const PAGE = 100
  const PROJECT_ID = /^g-p-[\w-]+$/

  // ── what it may ask for ──
  function allowed(url, method, paths = PROJECT_PATHS) {
    if (method !== 'GET') return false
    let u
    try { u = new URL(url, HOST) } catch { return false }
    if (u.origin !== HOST) return false
    if (['/api/auth/session', '/backend-api/conversations'].includes(u.pathname)) return true
    if (/^\/backend-api\/conversation\/[0-9a-f]{8}(-[0-9a-f]{4,12}){4}$/.test(u.pathname)) return true
    if (paths.projects && u.pathname === new URL(paths.projects, HOST).pathname) return true
    const [before, after] = paths.chats ? new URL(paths.chats, HOST).pathname.replace('%7Bid%7D', '{id}').split('{id}') : []
    return after !== undefined && u.pathname.startsWith(before) && u.pathname.endsWith(after) &&
      PROJECT_ID.test(u.pathname.slice(before.length, u.pathname.length - after.length))
  }

  // ── times: whole seconds, UTC ──
  const iso = (ms) => new Date(Math.floor(ms / 1000) * 1000).toISOString().replace('.000Z', 'Z')
  const when = (v) => (typeof v === 'number' ? v * 1000 : Date.parse(v))
  const second = (v) => Math.floor(when(v) / 1000)

  // ── one chat ──
  function branch(conv) {
    const map = conv.mapping || {}
    const path = []
    const visited = new Set()
    for (let id = conv.current_node; id && map[id] && !visited.has(id); id = map[id].parent) {
      visited.add(id)
      path.unshift(map[id])
    }
    const out = []
    let at = conv.create_time || 0
    for (const { id, message: m } of path) {
      if (m?.create_time) at = m.create_time
      const role = m?.author?.role
      const c = m?.content || {}
      if (role !== 'user' && role !== 'assistant') continue
      if (m.metadata?.is_visually_hidden_from_conversation) continue
      if (role === 'assistant' && (m.recipient || 'all') !== 'all') continue
      if (c.content_type !== 'text' && c.content_type !== 'multimodal_text') continue
      const text = (c.parts || []).filter((p) => typeof p === 'string').join('\n').trim()
      if (text) out.push({ id, role, text, at: iso(at * 1000) })
    }
    return out
  }

  function strip(text) {
    const kept = []
    const keep = (s) => `\u0000${kept.push(s) - 1}\u0000`
    let t = text.replace(/^[ \t]*(```|~~~)[\s\S]*?(?:^[ \t]*\1[ \t]*$|$(?![\s\S]))/gm, keep).replace(/`[^`\n]+`/g, keep)
    t = t.replace(/[^]*/g, '')
    t = t.replace(/<svg[\s>][\s\S]*?<\/svg>/g, '\n[diagram]\n').replace(/\{[#/:][^}]*\}/g, '')
    const grid = /<grid(?=[\s>])([^>]*)>((?:(?!<grid[\s>])[\s\S])*?)<\/grid>/
    while (grid.test(t)) t = t.replace(grid, (_, attrs, inner) => table(inner, Number((attrs.match(/columns\D*(\d+)/) || [])[1]) || 2))
    const box = /<box(?=[\s>])[^>]*>((?:(?!<box[\s>])[\s\S])*?)<\/box>/
    while (box.test(t)) t = t.replace(box, (_, inner) => `\n${lines(tagless(inner)).map((l) => `> ${l}`).join('\n')}\n`)
    t = tagless(t).replace(/\n{3,}/g, '\n\n').trim()
    while (/\u0000\d+\u0000/.test(t)) t = t.replace(/\u0000(\d+)\u0000/g, (_, n) => kept[n])
    return t
  }
  // An opening tag right after a word is C#, such as Task<int>, so it stays.
  const tagless = (s) => s.replace(/<\/[a-z][a-z-]*>/g, '').replace(/(^|[^\w`])<[a-z][a-z-]*(?:\s[^<>]*)?\/?>/g, '$1')
  const lines = (s) => s.split('\n').map((l) => l.trim()).filter(Boolean)
  function table(inner, columns) {
    const cells = inner.split(/<grid-item[^>]*>/).slice(1).map((c) => lines(tagless(c)).join(' ').replace(/\|/g, '/'))
    const rows = []
    for (let i = 0; i < cells.length; i += columns) rows.push(`| ${cells.slice(i, i + columns).join(' | ')} |`)
    if (rows.length) rows.splice(1, 0, `|${'---|'.repeat(columns)}`)
    return `\n${rows.join('\n')}\n`
  }

  // Headings always stay. Then, until the caps are reached: definitions, analogies, code, the rest.
  const KINDS = ['definition', 'analogy', 'code', 'text']
  function blocks(text) {
    const out = []
    let open = null
    for (const line of [...text.split('\n'), '']) {
      const fence = /^\s*(```|~~~)/.test(line)
      if (open?.kind === 'code') {
        open.text += `\n${line}`
        if (fence) open = null
      } else if (fence) out.push((open = { kind: 'code', text: line }))
      else if (/^#{1,6}\s/.test(line)) { out.push({ kind: 'heading', text: line }); open = null }
      else if (!line.trim()) open = null
      else if (open) open.text += `\n${line}`
      else out.push((open = { kind: 'text', text: line }))
    }
    for (const b of out) {
      if (b.kind !== 'text') continue
      if (/^(?:[-*] |\d+\. |> )?\*\*/.test(b.text)) b.kind = 'definition'
      else if (/\b(like an?|imagine|think of|analogy)\b/i.test(b.text)) b.kind = 'analogy'
    }
    return out
  }

  function digest(conv, afterIso, caps = CAPS) {
    const all = branch(conv)
    const fresh = afterIso ? all.filter((m) => second(m.at) > second(afterIso)) : all
    const id = conv.conversation_id || conv.id || null
    const last = all.length ? all[all.length - 1].at : null
    const base = { id, title: conv.title || 'Untitled', newMessages: fresh.length, last }
    if (!fresh.length) return { ...base, text: '', cut: false }
    const parts = fresh.map((m) => (m.role === 'user'
      ? { label: `[${m.at}] HE ASKED`, blocks: [{ kind: 'prompt', text: m.text }] }
      : { label: `[${m.at}] ANSWER`, blocks: blocks(strip(m.text)), left: caps.answer, code: caps.code }))
    const fixed = (b) => b.kind === 'prompt' || b.kind === 'heading'
    let room = caps.chat - 40                                   // the closing "[cut: …]" line
    for (const p of parts) {
      room -= p.label.length + 2
      for (const b of p.blocks.filter(fixed)) {
        b.take = b.text
        room -= b.text.length + 2
        if (b.kind === 'heading') p.left -= b.text.length + 2
      }
    }
    let dropped = 0
    for (const kind of KINDS) {
      for (const p of parts) {
        for (const b of p.blocks.filter((x) => x.kind === kind)) {
          const limit = Math.min(room, p.left, kind === 'code' ? p.code : Infinity) - 2
          if (b.text.length > limit) dropped++
          if (b.text.length > limit && limit < 120) continue
          b.take = b.text.length > limit ? `${b.text.slice(0, limit - 2)} …` : b.text
          room -= b.take.length + 2
          p.left -= b.take.length + 2
          if (kind === 'code') p.code -= b.take.length + 2
        }
      }
    }
    const text = parts.map((p) => [p.label, ...p.blocks.filter((b) => b.take).map((b) => b.take)].join('\n\n')).join('\n\n')
    return { ...base, text: dropped ? `${text}\n\n[cut: ${dropped} more sections]` : text, cut: dropped > 0 }
  }

  // ── reading from the page ──
  function client(fetchImpl, paths = PROJECT_PATHS) {
    let token = null
    async function read(url) {
      if (!allowed(url, 'GET', paths)) throw new Error(`not an address this script may read: ${url}`)
      const path = new URL(url, HOST).pathname
      let body
      try {
        const r = await fetchImpl(url, { method: 'GET', credentials: 'include', headers: token ? { Authorization: `Bearer ${token}` } : {} })
        if (!r.ok) return Promise.reject(new Error(`${path} answered ${r.status}`))
        body = await r.json()
      } catch {
        throw new Error(`${path} could not be read`)            // never the original error: it may quote the request
      }
      return body
    }
    async function signIn() {
      if (token) return
      token = (await read('/api/auth/session')).accessToken || null
      if (!token) throw new Error('not signed in to ChatGPT in this browser')
    }
    async function one(id, afterIso) {
      try {
        await signIn()
        return digest({ conversation_id: id, ...(await read(`/backend-api/conversation/${id}`)) }, afterIso)
      } catch (e) {
        return { id, error: e.message }
      }
    }
    const item = (c, project) => ({ id: c.id, title: c.title || 'Untitled', update_time: iso(when(c.update_time)), project })
    async function projectChats(since) {
      if (!paths.projects || !paths.chats) return null
      try {
        const found = new Map()
        const walk = (v) => {
          if (!v || typeof v !== 'object') return
          if (typeof v.id === 'string' && PROJECT_ID.test(v.id)) found.set(v.id, v.display?.name || v.name || v.id)
          Object.values(v).forEach(walk)
        }
        walk(await read(paths.projects))
        const out = []
        for (const [id, name] of found) {
          for (const c of (await read(paths.chats.replace('{id}', id))).items || []) {
            if (second(c.update_time) > second(since)) out.push(item(c, name))
          }
        }
        return out
      } catch {
        return null
      }
    }
    // Chats with something new since the last listing. A chat read before counts only if it has new messages.
    async function list({ since, marks = {} }) {
      if (!since || Number.isNaN(when(since))) throw new Error('list needs a since date')
      const at = iso(Date.now())
      await signIn()
      const chats = new Map()
      for (let offset = 0, more = true; more; offset += PAGE) {
        const { items = [] } = await read(`/backend-api/conversations?offset=${offset}&limit=${PAGE}&order=updated`)
        const newer = items.filter((c) => second(c.update_time) > second(since))
        newer.forEach((c) => chats.set(c.id, item(c, null)))
        more = items.length === PAGE && newer.length === PAGE
      }
      const inProjects = await projectChats(since)
      inProjects?.forEach((c) => chats.set(c.id, c))
      const out = []
      for (const c of chats.values()) {
        const mark = marks[c.id]
        if (!mark) { out.push(c); continue }
        if (second(c.update_time) <= second(mark)) continue
        const d = await one(c.id, mark)
        if (d.error) out.push({ ...c, error: d.error })
        else if (d.newMessages) out.push({ ...c, newMessages: d.newMessages })
      }
      return { at, projects: inProjects ? 'listed' : 'unknown', chats: out }
    }
    return { list, digest: one }
  }

  // Puts a value on the page as plain text, to be read with a page-text tool.
  function show(value) {
    const pre = document.createElement('pre')
    const { text, ...rest } = typeof value === 'object' && value ? value : { text: String(value) }
    pre.textContent = typeof text === 'string' ? `${JSON.stringify(rest)}\n\n${text}` : JSON.stringify(value, null, 1)
    const article = document.createElement('article')
    article.append(pre)
    document.body.replaceChildren(article)
  }

  const api = { branch, strip, digest, client, show, allowed }
  if (typeof module !== 'undefined' && module.exports) module.exports = api
  else window.learnChat = api
})()

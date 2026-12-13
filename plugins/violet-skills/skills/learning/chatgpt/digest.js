// Reads ChatGPT chats from a signed-in chatgpt.com tab and turns them into short digests.
// Paste the whole file into the page, then use window.learnChat (log-chatgpt mode has the steps).
// It is typed into the page, so it stays plain ASCII; check() says whether it arrived whole.
// It only sends GET requests, only to the addresses `allowed` accepts. The access token stays in here.
(() => {
  const HOST = 'https://chatgpt.com'
  // How ChatGPT lists Projects and the chats in one ({id} is the Project). Empty means not known:
  // list() then answers projects: "unknown", so the person can be told Project chats were not checked.
  const PROJECT_PATHS = { projects: '', chats: '' }
  const CAPS = { code: 1200, answer: 2500, chat: 8000 }
  const PAGE = 100
  const PROJECT_ID = /^g-p-[\w-]+$/

  // -- what it may ask for --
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

  // -- times: whole seconds, UTC --
  const iso = (ms) => new Date(Math.floor(ms / 1000) * 1000).toISOString().replace('.000Z', 'Z')
  const when = (v) => (typeof v === 'number' ? v * 1000 : Date.parse(v))
  const second = (v) => Math.floor(when(v) / 1000)

  // -- one chat --
  // A part of a message as text. What can't be read becomes a short label, so it is never silently missing.
  function words(part) {
    if (typeof part === 'string') return [part, 0]
    const type = part?.content_type || 'unknown'
    if (type === 'audio_transcription') return [part.text || '', 0]
    if (/audio/.test(type)) return ['', 0]                        // the recording itself; its words come beside it
    return [`[${type === 'image_asset_pointer' ? 'image' : type}]`, 1]
  }
  // A document written in the side panel goes to its own tool, not into the reply.
  function canvas(m) {
    if (m.recipient !== 'canmore.create_textdoc') return ['[canvas edit]', 1]
    try {
      const doc = JSON.parse(m.content.text ?? m.content.parts.join(''))
      const code = /^code/.test(doc.type || '')
      return [`[canvas: ${doc.name}]\n\n${code ? `\`\`\`\n${doc.content}\n\`\`\`` : doc.content}`, 0]
    } catch {
      return ['[canvas]', 1]
    }
  }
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
      let got
      if (role === 'assistant' && /^canmore\./.test(m.recipient || '')) got = [canvas(m)]
      else if (role === 'assistant' && (m.recipient || 'all') !== 'all') continue
      else if (c.content_type !== 'text' && c.content_type !== 'multimodal_text') continue
      else got = (c.parts || []).map(words)
      const text = got.map(([t]) => t).filter(Boolean).join('\n').trim()
      if (text) out.push({ id, role, text, at: iso(at * 1000), unread: got.reduce((n, [, u]) => n + u, 0) })
    }
    return out
  }

  // ChatGPT's own inline markers: a citation shows nothing on the page, a named thing shows its name.
  function marker(_, inside) {
    const [kind, body = ''] = inside.split('\uE202')
    if (['cite', 'filecite', 'navlist'].includes(kind)) return ''
    if (kind === 'entity') {
      try { return String(JSON.parse(body)[1] || '[entity]') } catch { /* fall through to the label */ }
    }
    return `[${kind}]`
  }

  function strip(text) {
    const kept = []
    const keep = (s) => `\u0000${kept.push(s) - 1}\u0000`
    let t = text.replace(/^[ \t]*(`{3,}|~{3,})[\s\S]*?(?:^[ \t]*\1[ \t]*$|$(?![\s\S]))/gm, keep).replace(/`[^`\n]+`/g, keep)
    t = t.replace(/\uE200([^\uE201]*)\uE201/g, marker)
    t = t.replace(/<svg[\s>][\s\S]*?<\/svg>/g, '\n[diagram]\n').replace(/\{[#/:][^}]*\}/g, '')
    const grid = /<grid(?=[\s>])([^>]*)>((?:(?!<grid[\s>])[\s\S])*?)<\/grid>/
    // Code inside a table cell goes on one line, or it would break the table.
    const flat = (cell) => cell.replace(/\u0000(\d+)\u0000/g, (held, n) => (/^\s*(```|~~~)/.test(kept[n])
      ? keep(`\`${lines(kept[n]).slice(1, -1).join(' ').replace(/\|/g, '\\|')}\``) : held))
    while (grid.test(t)) t = t.replace(grid, (_, attrs, inner) => table(inner, Number((attrs.match(/columns\D*(\d+)/) || [])[1]) || 2, flat))
    const box = /<box(?=[\s>])[^>]*>((?:(?!<box[\s>])[\s\S])*?)<\/box>/
    while (box.test(t)) t = t.replace(box, (_, inner) => `\n${lines(tagless(inner)).map((l) => `> ${l}`).join('\n')}\n`)
    t = tagless(t).replace(/\n{3,}/g, '\n\n').trim()
    while (/\u0000\d+\u0000/.test(t)) {
      t = t.replace(/^((?:> )+)?\u0000(\d+)\u0000/gm, (_, quote, n) => (quote ? quote + kept[n].trim().split('\n').join(`\n${quote}`) : kept[n]))
        .replace(/\u0000(\d+)\u0000/g, (_, n) => kept[n])
    }
    return t
  }
  // An opening tag right after a word is C#, such as Task<int>, so it stays.
  const tagless = (s) => s.replace(/<\/[a-z][a-z-]*>/g, '').replace(/(^|[^\w`])<[a-z][a-z-]*(?:\s[^<>]*)?\/?>/g, '$1')
  const lines = (s) => s.split('\n').map((l) => l.trim()).filter(Boolean)
  function table(inner, columns, flat) {
    const cells = inner.split(/<grid-item[^>]*>/).slice(1).map((c) => flat(lines(tagless(c)).join(' ').replace(/\|/g, '/')))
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
      const [, fence, after] = line.match(/^(?:> )*\s*(`{3,}|~{3,})(.*)$/) || []
      if (open?.kind === 'code') {
        open.text += `\n${line}`
        if (fence?.startsWith(open.fence) && !after.trim()) open = null
      } else if (fence) out.push((open = { kind: 'code', text: line, fence }))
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

  function localDay(at) {
    const d = new Date(when(at))
    return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
  }

  function digest(conv, afterIso, caps = CAPS) {
    const all = branch(conv)
    const fresh = afterIso ? all.filter((m) => second(m.at) > second(afterIso)) : all
    const id = conv.conversation_id || conv.id || null
    const last = all.length ? all.map((m) => m.at).sort().pop() : null
    const unread = fresh.reduce((n, m) => n + m.unread, 0)
    const base = { id, title: conv.title || 'Untitled', newMessages: fresh.length, last, day: last && localDay(last), unread }
    if (!fresh.length) return { ...base, text: '', cut: false }
    const parts = fresh.map((m) => (m.role === 'user'
      ? { label: `[${m.at}] HE ASKED`, blocks: [{ kind: 'prompt', text: m.text }] }
      : { label: `[${m.at}] ANSWER`, blocks: blocks(strip(m.text)), left: caps.answer, code: caps.code }))
    const fixed = (b) => b.kind === 'prompt' || b.kind === 'heading'
    let room = caps.chat - 40                                   // the closing "[cut: ...]" line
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
          b.take = b.text.length > limit ? `${b.text.slice(0, limit - 2)} \u2026` : b.text
          room -= b.take.length + 2
          p.left -= b.take.length + 2
          if (kind === 'code') p.code -= b.take.length + 2
        }
      }
    }
    const text = parts.map((p) => [p.label, ...p.blocks.filter((b) => b.take).map((b) => b.take)].join('\n\n')).join('\n\n')
    return { ...base, text: dropped ? `${text}\n\n[cut: ${dropped} more sections]` : text, cut: dropped > 0 }
  }

  // -- reading from the page --
  const STRANGE = 'came back in a shape this script does not know'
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
        const path = `/backend-api/conversation/${id}`
        const conv = await read(path)
        if (!conv?.mapping || !conv.current_node) throw new Error(`${path} ${STRANGE}`)
        return digest({ conversation_id: id, ...conv }, afterIso)
      } catch (e) {
        return { id, error: e.message }
      }
    }
    // A chat with no readable time counts as changed just now, so it is offered rather than lost.
    const changed = (c, at) => [c.update_time, c.create_time].find((t) => t && !Number.isNaN(when(t))) || at
    const item = (c, at, project) => ({ id: c.id, title: c.title || 'Untitled', update_time: iso(when(changed(c, at))), project })
    async function items(url) {
      const body = await read(url)
      if (!Array.isArray(body?.items)) throw new Error(`${new URL(url, HOST).pathname} ${STRANGE}`)
      return body.items
    }
    async function projectChats(since, at) {
      if (!paths.projects || !paths.chats) return null
      try {
        const found = new Map()
        const walk = (v) => {
          if (!v || typeof v !== 'object') return
          if (typeof v.id === 'string' && PROJECT_ID.test(v.id)) found.set(v.id, v.display?.name || v.name || v.id)
          Object.values(v).forEach(walk)
        }
        const listing = await read(paths.projects)
        walk(listing)
        if (!found.size && !Array.isArray(listing?.items)) return null
        const out = []
        for (const [id, name] of found) {
          for (const c of await items(paths.chats.replace('{id}', id))) {
            if (second(changed(c, at)) > second(since)) out.push(item(c, at, name))
          }
        }
        return out
      } catch {
        return null
      }
    }
    // Chats with something new since the last listing. A chat read before counts only if it has new messages.
    // Project chats have their own date: while they can't be listed it stands still, so none is skipped for good.
    async function list({ since, projectsSince = null, marks = {} }) {
      if (!since || Number.isNaN(when(since))) throw new Error('list needs a since date')
      const at = iso(Date.now())
      await signIn()
      const chats = new Map()
      const met = new Set()
      for (let offset = 0; ;) {
        const page = await items(`/backend-api/conversations?offset=${offset}&limit=${PAGE}&order=updated`)
        const before = met.size
        for (const c of page) {
          met.add(c.id)
          if (second(changed(c, at)) > second(since)) chats.set(c.id, item(c, at, null))
        }
        offset += page.length
        // Newest first, so an old chat at the end of a page means the rest are older still.
        if (met.size === before || second(changed(page[page.length - 1], at)) <= second(since)) break
      }
      const from = projectsSince || since
      const inProjects = await projectChats(from, at)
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
      return { at, projectsAt: inProjects ? at : iso(when(from)), projects: inProjects ? 'listed' : 'unknown', chats: out }
    }
    return { list, digest: one }
  }

  // Puts a value on the page as plain text, to be read with a page-text tool.
  function show(value) {
    const pre = document.createElement('pre')
    const { text, ...rest } = Object(value)
    pre.textContent = typeof value === 'string' ? value : typeof text === 'string' ? `${JSON.stringify(rest)}\n\n${text}` : JSON.stringify(value, null, 1)
    const article = document.createElement('article')
    article.append(pre)
    document.body.replaceChildren(article)
  }

  // "ok", or what went wrong when the file was typed into the page.
  function check() {
    const chat = { current_node: 'b', mapping: {
      a: { id: 'a', message: { author: { role: 'user' }, create_time: 1, content: { content_type: 'text', parts: ['q'] } } },
      b: { id: 'b', parent: 'a', message: { author: { role: 'assistant' }, create_time: 2, content: { content_type: 'text', parts: ['## H\n\n**A** is b.'] } } } } }
    const wrong = Object.entries({
      markers: strip('A\uE200cite\uE202x\uE201 b') === 'A b',
      markup: strip('<box>\none\n</box>\n\n`<b>` Task<int>') === '> one\n\n`<b>` Task<int>',
      addresses: allowed('/api/auth/session', 'GET') && !allowed('/api/auth/session', 'POST') && !allowed('/backend-api/memories', 'GET'),
      digest: digest(chat, null).text.endsWith('ANSWER\n\n## H\n\n**A** is b.') && digest(chat, '1970-01-01T00:00:02Z').newMessages === 0,
    }).filter(([, ok]) => !ok).map(([name]) => name)
    return wrong.length ? `typed wrongly: ${wrong.join(', ')}` : 'ok'
  }

  const api = { branch, strip, digest, client, show, allowed, check }
  if (typeof module !== 'undefined' && module.exports) module.exports = api
  else window.learnChat = api
})()

import { useEffect, useMemo, useRef, useState } from 'react'

function getSessionId() {
  let id = localStorage.getItem('shopmate_session_id')
  if (!id) {
    id = `sess_${crypto.randomUUID()}`
    localStorage.setItem('shopmate_session_id', id)
  }
  return id
}
const SESSION_ID = getSessionId()
const suggestions = [
  'Compare between Samsung phone and Apple phone',
  'Find a Samsung refrigerator under AED 2,500 that is in stock',
  'Show full details of Apple iPhone 15',
  'Show my cart'
]

function ProductCard({ product, onAdd }) {
  return <article className="product-card">
    <div className="product-icon">▣</div>
    <div className="product-info">
      <div className="product-top">
        <span className="brand">{product.brand}</span>
        <span className={product.stock > 0 ? 'stock in' : 'stock out'}>
          {product.stock > 0 ? `${product.stock} in stock` : 'Out of stock'}
        </span>
      </div>
      <h3>{product.name}</h3>
      <p className="description">{product.description}</p>
      <div className="features">{(product.features || []).slice(0, 3).map(f => <span key={f}>{f}</span>)}</div>
      <div className="product-bottom">
        <strong>{product.currency || 'AED'} {Number(product.price).toLocaleString()}</strong>
        <span>★ {product.rating} ({product.review_count})</span>
        <button disabled={!product.stock} onClick={() => onAdd(product)}>Add to cart</button>
      </div>
    </div>
  </article>
}

export default function App() {
  const [messages, setMessages] = useState([{
    role: 'assistant',
    text: 'Hi! I’m ShopMate AI. I can search the catalogue, compare products, check stock and manage your cart. What are you looking for?'
  }])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [cart, setCart] = useState({ items: [], item_count: 0, subtotal: 0 })
  const [cartOpen, setCartOpen] = useState(false)
  const [apiStatus, setApiStatus] = useState('checking')
  const bottomRef = useRef(null)

  async function refreshCart() {
    try {
      const r = await fetch('/api/cart', { headers: { 'X-Session-ID': SESSION_ID } })
      if (r.ok) setCart(await r.json())
    } catch {}
  }

  useEffect(() => {
    fetch('/api/health')
      .then(r => { if (!r.ok) throw new Error(); setApiStatus('online') })
      .catch(() => setApiStatus('offline'))
    refreshCart()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy])

  async function sendMessage(raw = input) {
    const message = raw.trim()
    if (!message || busy) return
    setInput('')

    // Collect recent conversation history for multi-turn context
    const history = messages
      .filter(m => m.text && !m.isStreaming)
      .slice(-8)
      .map(m => ({ role: m.role, content: m.text }))

    // Append user message and streaming assistant placeholder
    setMessages(prev => [
      ...prev,
      { role: 'user', text: message },
      { role: 'assistant', text: '', trace: [], status: 'Analyzing request...', isStreaming: true }
    ])
    setBusy(true)

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, session_id: SESSION_ID, stream: true, history })
      })

      if (!response.ok) {
        let errDetail = 'Request failed'
        try {
          const errData = await response.json()
          errDetail = errData.detail || errDetail
        } catch {}
        throw new Error(errDetail)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let accumulatedText = ''
      let accumulatedTrace = []

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          const trimmed = line.trim()
          if (!trimmed.startsWith('data:')) continue
          const jsonStr = trimmed.slice(5).trim()
          if (!jsonStr) continue

          try {
            const event = JSON.parse(jsonStr)

            if (event.type === 'reset_content') {
              accumulatedText = ''
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === 'assistant') {
                  next[next.length - 1] = {
                    ...last,
                    text: '',
                    status: 'Executing recovered tool...'
                  }
                }
                return next
              })
            } else if (event.type === 'token') {
              accumulatedText += event.content
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === 'assistant') {
                  next[next.length - 1] = {
                    ...last,
                    text: accumulatedText,
                    status: '',
                    isStreaming: true
                  }
                }
                return next
              })
            } else if (event.type === 'tool_start') {
              const friendlyTool = event.tool.replace(/_/g, ' ')
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === 'assistant') {
                  next[next.length - 1] = {
                    ...last,
                    status: `Calling tool: ${friendlyTool}...`
                  }
                }
                return next
              })
            } else if (event.type === 'tool_end') {
              accumulatedTrace = [
                ...accumulatedTrace,
                { tool: event.tool, arguments: event.arguments, result: event.result }
              ]
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === 'assistant') {
                  next[next.length - 1] = {
                    ...last,
                    trace: accumulatedTrace,
                    status: 'Processing tool results...'
                  }
                }
                return next
              })
            } else if (event.type === 'done') {
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === 'assistant') {
                  next[next.length - 1] = {
                    ...last,
                    text: event.answer || accumulatedText,
                    trace: event.tool_trace || accumulatedTrace,
                    model: event.model,
                    iterations: event.iterations,
                    status: '',
                    isStreaming: false
                  }
                }
                return next
              })
            } else if (event.type === 'error') {
              throw new Error(event.error)
            }
          } catch (parseErr) {
            console.error('SSE line error:', parseErr)
          }
        }
      }

      await refreshCart()
    } catch (e) {
      setMessages(prev => {
        const next = [...prev]
        const last = next[next.length - 1]
        if (last && last.role === 'assistant') {
          next[next.length - 1] = {
            ...last,
            text: `Request failed: ${e.message}. Check that API, database and Ollama are running.`,
            status: '',
            isStreaming: false
          }
        }
        return next
      })
    } finally {
      setBusy(false)
    }
  }

  async function addProduct(product) {
    try {
      const r = await fetch('/api/cart/items', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Session-ID': SESSION_ID },
        body: JSON.stringify({ product_id: product.id, quantity: 1 })
      })
      const data = await r.json()
      if (!r.ok) throw new Error(data.detail || 'Could not add item')
      await refreshCart()
      setMessages(prev => [...prev, { role: 'assistant', text: data.message }])
    } catch (e) {
      setMessages(prev => [...prev, { role: 'assistant', text: e.message }])
    }
  }

  async function removeProduct(id) {
    await fetch(`/api/cart/items/${id}`, { method: 'DELETE', headers: { 'X-Session-ID': SESSION_ID } })
    await refreshCart()
  }

  const latestProducts = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      const trace = messages[i].trace || []
      for (let j = trace.length - 1; j >= 0; j--) {
        const result = trace[j].result
        if (result?.products?.length) return result.products
        if (result?.product?.id) return [result.product]
        if (result?.id && result?.name) return [result]
      }
    }
    return []
  }, [messages])

  return <div className="app-shell">
    <header className="topbar">
      <div className="brand-lockup">
        <div className="logo">✦</div>
        <div>
          <strong>ShopMate AI</strong>
          <small>Ollama streaming tool-calling shopping agent</small>
        </div>
      </div>
      <div className="top-actions">
        <span className={`api-pill ${apiStatus}`}><i /> API {apiStatus}</span>
        <button className="cart-button" onClick={() => setCartOpen(!cartOpen)}>Cart <b>{cart.item_count}</b></button>
      </div>
    </header>
    <main className="layout">
      <section className="chat-panel">
        <div className="chat-heading">
          <div>
            <p className="eyebrow">PERSONAL SHOPPING AGENT</p>
            <h1>What are we shopping for?</h1>
            <p>The model chooses tools; your backend safely executes them with real-time streaming.</p>
          </div>
          <div className="bot-avatar">✦</div>
        </div>
        <div className="conversation">
          {messages.map((m, i) => <div className={`message-row ${m.role}`} key={i}>
            {m.role === 'assistant' && <div className="mini-avatar">✦</div>}
            <div className="bubble">
              {m.status && <div className="streaming-status"><i /> {m.status}</div>}
              {m.text && <div className="message-text">{m.text}</div>}
              {m.role === 'assistant' && !busy && /add (this|it|them|to) .*cart\?/i.test(m.text) && (
                <button className="quick-add-btn" onClick={() => sendMessage("yes add to cart")}>
                  🛒 Yes, add to cart
                </button>
              )}
              {m.isStreaming && !m.text && !m.status && <div className="typing"><span/><span/><span/></div>}
              {m.trace?.length > 0 && <details className="tool-details">
                <summary>Tool calls ({m.trace.length}) · {m.iterations || m.trace.length} model step(s)</summary>
                {m.trace.map((t, j) => <div className="tool-call" key={j}>
                  <b>{t.tool}</b>
                  <code>{JSON.stringify(t.arguments)}</code>
                  <pre>{JSON.stringify(t.result, null, 2)}</pre>
                </div>)}
              </details>}
              {m.model && <div className="message-meta">Ollama · {m.model}</div>}
            </div>
          </div>)}
          <div ref={bottomRef}/>
        </div>
        <div className="composer-area">
          <div className="suggestions">
            {suggestions.map(s => <button key={s} onClick={() => sendMessage(s)}>{s}</button>)}
          </div>
          <form className="composer" onSubmit={e => { e.preventDefault(); sendMessage() }}>
            <input
              value={input}
              onChange={e => setInput(e.target.value)}
              placeholder="Ask to search, compare, check stock or manage cart..."
            />
            <button type="submit" disabled={!input.trim() || busy}>➤</button>
          </form>
          <p className="disclaimer">Local LLM · Real-time streaming · PostgreSQL/SQLite catalog · Demo data</p>
        </div>
      </section>
      <aside className="results-panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">DISCOVER</p>
            <h2>Product matches</h2>
          </div>
          <span className="count">{latestProducts.length}</span>
        </div>
        {latestProducts.length ? (
          <div className="product-list">
            {latestProducts.map(p => <ProductCard key={p.id} product={p} onAdd={addProduct}/>)}
          </div>
        ) : (
          <div className="empty-discover">
            <div className="empty-icon">⌕</div>
            <h3>Your results will appear here</h3>
            <p>Ask for a product by brand, category, budget or feature. The assistant will call catalogue tools.</p>
          </div>
        )}
        <div className="catalog-note">
          <strong>Demo catalogue</strong>
          <p>Seed data includes refrigerators, laptops, smartphones, and headphones.</p>
        </div>
      </aside>
    </main>
    {cartOpen && <div className="drawer-backdrop" onClick={() => setCartOpen(false)}>
      <aside className="cart-drawer" onClick={e => e.stopPropagation()}>
        <div className="drawer-head">
          <div>
            <p className="eyebrow">YOUR SELECTION</p>
            <h2>Shopping cart</h2>
          </div>
          <button className="close" onClick={() => setCartOpen(false)}>×</button>
        </div>
        {!cart.items.length ? (
          <div className="cart-empty">Your cart is empty. Ask the assistant to find something.</div>
        ) : (
          <div className="cart-lines">
            {cart.items.map(item => <div className="cart-line" key={item.id}>
              <div>
                <strong>{item.name}</strong>
                <small>Qty {item.quantity} · AED {item.price.toLocaleString()} each</small>
              </div>
              <div className="line-end">
                <b>AED {item.line_total.toLocaleString()}</b>
                <button onClick={() => removeProduct(item.id)}>Remove</button>
              </div>
            </div>)}
          </div>
        )}
        <div className="cart-total">
          <span>Subtotal</span>
          <strong>AED {Number(cart.subtotal).toLocaleString()}</strong>
        </div>
        <p className="cart-footnote">Cart persists for this browser session. Checkout is not enabled.</p>
      </aside>
    </div>}
  </div>
}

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
const FALLBACK_PRODUCT_IMAGE = `data:image/svg+xml,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#24140d"/><stop offset="1" stop-color="#0e0b09"/></linearGradient></defs><rect width="640" height="360" fill="url(#g)"/><circle cx="320" cy="170" r="104" fill="#f97316" fill-opacity=".08"/><path d="M0 285h640M0 310h640" stroke="#f97316" stroke-opacity=".15"/><text x="320" y="188" text-anchor="middle" fill="#f8a15d" font-family="Arial,sans-serif" font-size="25" letter-spacing="8">SHOPMATE</text></svg>'
)}`

const suggestions = [
  'i want to make entire work from home office setup under 100000',
  'Compare between Samsung phone and Apple phone',
  'Add Artisan Sourdough Bread to cart',
  'Find a Samsung refrigerator under AED 2,500 that is in stock',
  'Show full details of Apple iPhone 15',
  'Show my cart'
]

function getProductIcon(category = '', name = '') {
  const c = (category || '').toLowerCase()
  const n = (name || '').toLowerCase()
  if (c.includes('grocery') || n.includes('bread')) return '🥖'
  if (n.includes('butter')) return '🧈'
  if (n.includes('jam')) return '🍓'
  if (n.includes('sofa') || n.includes('couch')) return '🛋️'
  if (n.includes('tv') || c.includes('television')) return '📺'
  if (n.includes('table') || n.includes('dining')) return '🪑'
  if (n.includes('frame') || c.includes('decor')) return '🖼️'
  if (n.includes('kurta') || n.includes('sherwani') || c.includes('ethnic')) return '👔'
  if (n.includes('shoe') || n.includes('mojri') || n.includes('jutti') || c.includes('footwear')) return '👞'
  if (n.includes('watch') || c.includes('watches')) return '⌚'
  if (n.includes('perfume') || n.includes('fragrance')) return '🧴'
  if (n.includes('turban') || n.includes('pagdi') || n.includes('safa')) return '👑'
  if (c.includes('furniture') || n.includes('desk')) return '🪵'
  if (n.includes('chair')) return '🪑'
  if (c.includes('monitor') || n.includes('monitor')) return '🖥️'
  if (n.includes('printer')) return '🖨️'
  if (n.includes('mouse') || n.includes('keyboard')) return '⌨️'
  if (c.includes('phone') || n.includes('phone') || n.includes('iphone') || n.includes('galaxy')) return '📱'
  if (c.includes('laptop') || n.includes('macbook') || n.includes('xps') || n.includes('thinkpad')) return '💻'
  if (c.includes('refrigerator') || n.includes('refrigerator') || n.includes('fridge')) return '❄️'
  if (c.includes('audio') || n.includes('headphone') || n.includes('earbuds') || n.includes('airpods')) return '🎧'
  if (n.includes('dock') || n.includes('hub')) return '🔌'
  return '📦'
}

function ProductCard({ product, onAdd, isRecommended = false }) {
  const icon = getProductIcon(product.category, product.name)
  return (
    <article className={`inline-product-card ${isRecommended ? 'is-recommended' : ''}`}>
      {isRecommended && (
        <div className="rec-badge">
          <span>✨ Frequently Bought Together</span>
        </div>
      )}
      <div className="product-image-wrap">
        <img
          className="product-image"
          src={product.image_url || product.image || FALLBACK_PRODUCT_IMAGE}
          alt={product.name}
          onError={event => {
            if (!event.currentTarget.dataset.fallback) {
              event.currentTarget.dataset.fallback = 'true'
              event.currentTarget.src = FALLBACK_PRODUCT_IMAGE
            }
          }}
        />
        <span className="image-category">{product.category}</span>
        <button className="image-add-btn" disabled={!product.stock} onClick={() => onAdd(product)}>
          + Cart
        </button>
        <span className="image-product-icon" aria-hidden="true">{icon}</span>
      </div>
      <div className="inline-product-meta">
        <div className="brand-badge-row">
          <span className="brand">{product.brand}</span>
          <span className="dot">·</span>
          <span className="pid">SKU {product.id}</span>
        </div>
        <h4 className="title">{product.name}</h4>
        <div className="rating-row">
          <span className="stars">★ {product.rating}</span>
          <span className="reviews">({product.review_count} ratings)</span>
        </div>
      </div>
      <p className="desc">{product.description}</p>
      {product.features?.length > 0 && (
        <div className="features">
          {product.features.slice(0, 3).map((f, idx) => (
            <span key={idx}>{f}</span>
          ))}
        </div>
      )}
      <div className="inline-card-bottom">
        <div className="price-block">
          <span className="currency">{product.currency || 'AED'} price</span>
          <strong className="amount">{product.currency === 'INR' ? '₹' : 'AED '}{Number(product.price).toLocaleString()}</strong>
        </div>
        <div className="stock-info">
          {product.stock > 0 ? (
            <span className="stock in">✓ In Stock ({product.stock})</span>
          ) : (
            <span className="stock out">✕ Out of stock</span>
          )}
        </div>
      </div>
    </article>
  )
}

function ProductShelf({ products, onAdd, title = 'From the catalog' }) {
  if (!products?.length) return null
  return (
    <section className="product-shelf">
      <div className="shelf-heading">
        <div>
          <span className="eyebrow">CURATED FOR YOU</span>
          <h2>{title}</h2>
        </div>
        <span className="shelf-count">{products.length} items</span>
      </div>
      <div className="inline-product-grid">
        {products.map(product => <ProductCard key={product.id} product={product} onAdd={onAdd} />)}
      </div>
    </section>
  )
}

function ComparisonTable({ products, onAdd }) {
  if (!products || products.length < 2) return null
  return (
    <div className="comparison-container">
      <div className="comparison-header">
        <div className="comp-title-group">
          <span className="comp-icon">⚖️</span>
          <strong>Side-by-Side Comparison</strong>
        </div>
        <span className="comp-count">{products.length} Products Compared</span>
      </div>
      <div className="table-responsive">
        <table className="comparison-table">
          <thead>
            <tr>
              <th className="feature-th">Feature</th>
              {products.map(p => (
                <th key={p.id} className="prod-th">
                  <div className="comp-th-content">
                    <span className="comp-th-icon">{getProductIcon(p.category, p.name)}</span>
                    <strong className="comp-th-title">{p.name}</strong>
                    <span className="comp-th-brand">{p.brand} ({p.id})</span>
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="row-label">Price</td>
              {products.map(p => (
                <td key={p.id} className="comp-price">
                  <strong>{p.currency || 'AED'} {Number(p.price).toLocaleString()}</strong>
                </td>
              ))}
            </tr>
            <tr>
              <td className="row-label">Customer Rating</td>
              {products.map(p => (
                <td key={p.id}>
                  <span className="rating-badge">★ {p.rating}</span>
                  <small className="rev-count"> ({p.review_count} reviews)</small>
                </td>
              ))}
            </tr>
            <tr>
              <td className="row-label">Stock Status</td>
              {products.map(p => (
                <td key={p.id}>
                  <span className={p.stock > 0 ? 'stock in' : 'stock out'}>
                    {p.stock > 0 ? `✓ In Stock (${p.stock})` : '✕ Out of stock'}
                  </span>
                </td>
              ))}
            </tr>
            <tr>
              <td className="row-label">Key Specifications</td>
              {products.map(p => (
                <td key={p.id} className="comp-features">
                  <ul>
                    {(p.features || []).slice(0, 4).map((f, idx) => (
                      <li key={idx}>{f}</li>
                    ))}
                  </ul>
                </td>
              ))}
            </tr>
            <tr>
              <td className="row-label">1-Click Action</td>
              {products.map(p => (
                <td key={p.id} className="comp-action">
                  <button
                    className="comp-add-btn"
                    disabled={!p.stock}
                    onClick={() => onAdd(p)}
                  >
                    Add {p.brand} to Cart
                  </button>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}

function MessageProducts({ trace, products, onAdd, verifiedProductsOnly = false }) {
  const { comparisonProducts, allProducts, recommendation } = useMemo(() => {
    if (!trace?.length && !products?.length) return { comparisonProducts: [], allProducts: [], recommendation: null }
    if (verifiedProductsOnly) {
      return {
        comparisonProducts: [],
        allProducts: Array.isArray(products) ? products : [],
        recommendation: null
      }
    }
    const addCalls = (trace || []).filter(t => t.tool === 'add_to_cart')
    if (addCalls.length) {
      const recs = addCalls
        .filter(t => t.result?.success)
        .map(t => t.result.recommendation)
        .filter((product, index, list) => product?.id && list.findIndex(item => item?.id === product.id) === index)
      return {
        comparisonProducts: [],
        allProducts: recs,
        recommendation: recs[0] || null
      }
    }

    let compProds = []
    let rec = null
    const seen = new Set()
    const prods = []

    if (trace?.length) {
      for (const t of trace) {
        const res = t.result
        if (!res) continue
        if (t.tool === 'compare_products' && res.products?.length >= 2) {
          compProds = res.products
        }
        if (res.recommendation) {
          rec = res.recommendation
        }
        const candidates = res.products || (res.product ? [res.product] : (res.id && res.name ? [res] : []))
        if (Array.isArray(candidates)) {
          for (const c of candidates) {
            if (c?.id && !seen.has(c.id)) {
              seen.add(c.id)
              prods.push(c)
            }
          }
        }
      }
    }

    if (Array.isArray(products)) {
      for (const c of products) {
        if (c?.id && !seen.has(c.id)) {
          seen.add(c.id)
          prods.push(c)
        }
      }
    }

    return { comparisonProducts: compProds, allProducts: prods.slice(0, 5), recommendation: rec }
  }, [trace, products, verifiedProductsOnly])

  if (!allProducts.length && !comparisonProducts.length) return null

  return (
    <div className="message-products-section">
      {comparisonProducts.length >= 2 && (
        <>
          <ComparisonTable products={comparisonProducts} onAdd={onAdd} />
          <div className="section-divider">
            <span>Product Details & Quick Add</span>
          </div>
        </>
      )}

      <div className="inline-product-grid">
        {allProducts.map(product => (
          <ProductCard key={product.id} product={product} onAdd={onAdd} isRecommended={recommendation?.id === product.id} />
        ))}
      </div>
    </div>
  )
}

export default function App() {
  const [messages, setMessages] = useState([{
    role: 'assistant',
    text: 'Hi! I’m ShopMate AI. I can search our catalog, compare products side-by-side, check stock availability, and manage your cart. What can I help you find today?'
  }])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [cart, setCart] = useState({ items: [], item_count: 0, subtotal: 0 })
  const [cartOpen, setCartOpen] = useState(false)
  const [apiStatus, setApiStatus] = useState('checking')
  const [cartError, setCartError] = useState('')
  const [featuredProducts, setFeaturedProducts] = useState([])
  const [loginOpen, setLoginOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [defaultBudget, setDefaultBudget] = useState(() => localStorage.getItem('shopmate_default_budget') || '')
  const [budgetDraft, setBudgetDraft] = useState(defaultBudget)
  const [loginNotice, setLoginNotice] = useState('')
  const bottomRef = useRef(null)

  async function refreshCart() {
    let response
    try {
      response = await fetch('/api/cart', { headers: { 'X-Session-ID': SESSION_ID } })
    } catch (error) {
      setCartError(`Could not load your cart: ${error.message || 'network error'}`)
      return false
    }
    if (!response.ok) {
      let detail = `HTTP ${response.status}`
      try {
        const body = await response.json()
        detail = body.detail || detail
      } catch {
        detail = `HTTP ${response.status}`
      }
      setCartError(`Could not load your cart: ${detail}`)
      return false
    }
    try {
      setCart(await response.json())
      setCartError('')
      return true
    } catch {
      setCartError('Could not read the cart response. Please retry.')
      return false
    }
  }

  useEffect(() => {
    fetch('/api/health')
      .then(r => { if (!r.ok) throw new Error(); setApiStatus('online') })
      .catch(() => setApiStatus('offline'))
    refreshCart()
    fetch('/api/products?in_stock=true')
      .then(async response => {
        if (!response.ok) throw new Error(`Catalog request failed with HTTP ${response.status}`)
        const data = await response.json()
        setFeaturedProducts(data.items || [])
      })
      .catch(error => console.error('Could not load featured products:', error))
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

          let event
          try {
            event = JSON.parse(jsonStr)
          } catch (parseErr) {
            console.error('SSE line error:', parseErr)
            continue
          }

          if (event.type === 'reset_content') {
            accumulatedText = ''
            setMessages(prev => {
              const next = [...prev]
              const last = next[next.length - 1]
              if (last && last.role === 'assistant') {
                next[next.length - 1] = {
                  ...last,
                  text: '',
                  status: 'Executing catalog tool...'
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
                  products: event.products || [],
                  bundle_verified: event.bundle_verified || false,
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
      let data
      try {
        data = await r.json()
      } catch {
        throw new Error('The server returned an unreadable cart response.')
      }
      if (!r.ok || data.success === false) {
        throw new Error(data.detail || data.message || `Could not add item (HTTP ${r.status})`)
      }
      if (data.cart) {
        setCart(data.cart)
        setCartError('')
      } else {
        await refreshCart()
      }
      const answer = `Added ${product.name} to your cart.${data.recommendation ? ` Would you also like to add ${data.recommendation.name}?` : ''}`
      setMessages(prev => [...prev, {
        role: 'assistant',
        text: answer,
        trace: [{ tool: 'add_to_cart', arguments: { product_id: product.id }, result: data }]
      }])
    } catch (error) {
      setCartError(`Could not add ${product.name}: ${error.message}`)
    }
  }

  async function removeProduct(id) {
    try {
      const response = await fetch(`/api/cart/items/${id}`, {
        method: 'DELETE',
        headers: { 'X-Session-ID': SESSION_ID }
      })
      let data
      try {
        data = await response.json()
      } catch {
        throw new Error('The server returned an unreadable cart response.')
      }
      if (!response.ok || data.success === false) {
        throw new Error(data.detail || data.message || `Could not remove item (HTTP ${response.status})`)
      }
      if (data.cart) {
        setCart(data.cart)
        setCartError('')
      } else {
        await refreshCart()
      }
    } catch (error) {
      setCartError(`Could not remove item: ${error.message}`)
    }
  }

  const hasStartedChat = messages.some(message => message.role === 'user')

  return (
    <div className="app-shell">
      <div className="ambient-scene" aria-hidden="true">
        <div className="ambient-beam" />
        <div className="ambient-horizon" />
        <div className="circuit-field" />
        <div className="ai-node"><span>AI</span></div>
      </div>
      <header className="topbar">
        <div className="brand-lockup">
          <div className="logo">✦</div>
          <div>
            <strong>ShopMate AI</strong>
            <small>Intelligent commerce, grounded in catalog</small>
          </div>
        </div>
        <div className="top-actions">
          <span className={`api-pill ${apiStatus}`}><i /> {apiStatus === 'online' ? 'System online' : `API ${apiStatus}`}</span>
          <button className="cart-button" onClick={() => setCartOpen(!cartOpen)}>
            <span aria-hidden="true">▣</span> Cart <b>{cart.item_count}</b>
          </button>
          <button className="login-button" onClick={() => { setLoginNotice(''); setLoginOpen(true) }}>Login <span>↗</span></button>
        </div>
      </header>

      <div className="app-body">
        <aside className="left-rail">
          <div className="rail-mark" title="ShopMate AI">✦</div>
          <div className="rail-spacer" />
          <button className="rail-settings" onClick={() => { setBudgetDraft(defaultBudget); setSettingsOpen(true) }}>
            <span aria-hidden="true">⚙</span><span>Settings</span>
          </button>
        </aside>

        <main className="workspace">
          {cartError && (
            <div className="cart-error-banner" role="alert">
              <span>{cartError}</span>
              <button onClick={() => setCartError('')} aria-label="Dismiss cart error">×</button>
            </div>
          )}
          <section className={`chat-panel ${hasStartedChat ? 'has-messages' : 'is-empty'}`}>
            <div className="conversation">
              {!hasStartedChat ? (
                <section className="hero-empty">
                  <div className="hero-copy">
                    <span className="hero-pill"><i /> LOCAL AI · REAL CATALOG</span>
                    <h1>Shopping<br /><span>at the Edge.</span></h1>
                    <p>Intelligent commerce, grounded in real products.<br />Explore, compare, and find your next favorite.</p>
                    <div className="hero-prompts">
                      {['Find a chair', 'Compare Samsung vs Apple phones', 'Living room setup under AED 10,000'].map(prompt => (
                        <button key={prompt} onClick={() => sendMessage(prompt)}>{prompt}<span>↗</span></button>
                      ))}
                    </div>
                  </div>
                  <ProductShelf products={featuredProducts} onAdd={addProduct} title="Explore the catalog" />
                </section>
              ) : (
                <div className="conversation-thread">
                  {messages.map((m, i) => (
                    <div className={`message-row ${m.role}`} key={i}>
                      {m.role === 'assistant' && <div className="mini-avatar">✦</div>}
                      <div className="bubble-wrapper">
                        <div className="bubble">
                          {m.status && <div className="streaming-status"><i /> {m.status}</div>}
                          {m.isStreaming && !m.text && (
                            <div className="thinking-loader" aria-label="ShopMate is thinking">
                              <span /><span /><span />
                            </div>
                          )}
                          {m.text && <div className="message-text">{m.text}</div>}
                          {m.role === 'assistant' && !busy && /add (this|it|them|to) .*cart\?/i.test(m.text) && (
                            <button className="quick-add-btn" onClick={() => sendMessage("yes add to cart")}>+ Yes, add to cart</button>
                          )}
                          {m.trace?.length > 0 && (
                            <details className="tool-details">
                              <summary>Tool calls ({m.trace.length}) · {m.iterations || m.trace.length} step(s)</summary>
                              {m.trace.map((t, j) => (
                                <div className="tool-call" key={j}>
                                  <b>{t.tool}</b><code>{JSON.stringify(t.arguments)}</code>
                                  <pre>{JSON.stringify(t.result, null, 2)}</pre>
                                </div>
                              ))}
                            </details>
                          )}
                          {m.model && <div className="message-meta">Ollama · {m.model}</div>}
                        </div>
                        {m.role === 'assistant' && <MessageProducts trace={m.trace} products={m.products} onAdd={addProduct} verifiedProductsOnly={m.bundle_verified} />}
                      </div>
                    </div>
                  ))}
                  <div ref={bottomRef} />
                </div>
              )}

            </div>

            <div className="composer-dock">
              {hasStartedChat && (
                <div className="suggestions">
                  {suggestions.slice(0, 3).map(s => <button key={s} onClick={() => sendMessage(s)}>{s}</button>)}
                </div>
              )}
              <form className="composer" onSubmit={e => { e.preventDefault(); sendMessage() }}>
                <span className="composer-spark">✦</span>
                <input value={input} onChange={e => setInput(e.target.value)} placeholder="Ask ShopMate anything..." aria-label="Message ShopMate" />
                <button className="send-button" type="submit" disabled={!input.trim() || busy} aria-label="Send message">↑</button>
              </form>
              <p className="disclaimer">Local inference · Real-time catalog search · Your session stays in this browser</p>
            </div>
          </section>
        </main>
      </div>

      {cartOpen && (
        <div className="drawer-backdrop" onClick={() => setCartOpen(false)}>
          <aside className="cart-drawer" onClick={e => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <p className="eyebrow">YOUR SELECTION · {cart.item_count} ITEMS</p>
                <h2>Shopping cart</h2>
              </div>
              <button className="close" onClick={() => setCartOpen(false)}>×</button>
            </div>
            {!cart.items.length ? (
              <div className="cart-empty">Your cart is empty. Ask the assistant to find something.</div>
            ) : (
              <div className="cart-lines">
                {cart.items.map(item => (
                  <div className="cart-line" key={item.id}>
                    <div>
                      <strong>{item.name}</strong>
                      <small>Qty {item.quantity} · AED {item.price.toLocaleString()} each</small>
                    </div>
                    <div className="line-end">
                      <b>AED {item.line_total.toLocaleString()}</b>
                      <button onClick={() => removeProduct(item.id)}>Remove</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
            <div className="cart-total">
              <span>Subtotal</span>
              <strong>AED {Number(cart.subtotal).toLocaleString()}</strong>
            </div>
            <p className="cart-footnote">Cart persists for this browser session. Checkout is simulated.</p>
          </aside>
        </div>
      )}
    </div>
  )
}

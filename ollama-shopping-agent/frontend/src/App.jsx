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
const isComparisonPrompt = message => /\b(compare|comparison|versus|vs\.?|between)\b/i.test(message)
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

function ProductCard({ product, onAdd, onOpen, isRecommended = false }) {
  const icon = getProductIcon(product.category, product.name)
  return (
    <article className={`inline-product-card ${isRecommended ? 'is-recommended' : ''}`}>
      <button className="product-card-open" onClick={() => onOpen?.(product)} aria-label={`View details for ${product.name}`} />
      {isRecommended && (
        <div className="rec-badge">
          <span>✨ Frequently Bought Together</span>
        </div>
      )}
      <div className="product-image-wrap">
        <button className="product-image-open" onClick={() => onOpen?.(product)} aria-label={`View details for ${product.name}`}>
          <img
            className="product-image"
            src={product.image_url || product.image || FALLBACK_PRODUCT_IMAGE}
            alt=""
            onError={event => {
              if (!event.currentTarget.dataset.fallback) {
                event.currentTarget.dataset.fallback = 'true'
                event.currentTarget.src = FALLBACK_PRODUCT_IMAGE
              }
            }}
          />
          <span className="image-category">{product.category}</span>
          <span className="image-product-icon" aria-hidden="true">{icon}</span>
        </button>
        <button className="image-add-btn" disabled={!product.stock} onClick={() => onAdd(product)}>
          + Cart
        </button>
      </div>
      <div className="inline-product-meta">
        <div className="brand-badge-row">
          <span className="brand">{product.brand}</span>
          <span className="dot">·</span>
          <span className="pid">SKU {product.id}</span>
        </div>
        <button className="title product-title-open" onClick={() => onOpen?.(product)}>{product.name}</button>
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

function ProductShelf({ products, onAdd, onOpen, title = 'From the catalog' }) {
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
        {products.map(product => <ProductCard key={product.id} product={product} onAdd={onAdd} onOpen={onOpen} />)}
      </div>
    </section>
  )
}

function renderInlineText(text, keyPrefix) {
  return text.split(/\*\*(.+?)\*\*/g).map((part, index) => (
    index % 2 === 1
      ? <strong key={`${keyPrefix}-${index}`}>{part}</strong>
      : part
  ))
}

function AssistantMessageText({ text }) {
  const suggestionMatch = text.match(/Would you also like to add\s+(.+?)\?/i)
  const suggestion = suggestionMatch?.[1]
  const body = suggestionMatch
    ? text.replace(suggestionMatch[0], '').trim()
    : text
  const lines = body.split('\n')
  const content = []
  let listItems = []

  function flushList() {
    if (!listItems.length) return
    content.push(<ul key={`list-${content.length}`}>{listItems}</ul>)
    listItems = []
  }

  lines.forEach((line, index) => {
    const trimmed = line.trim()
    const bullet = trimmed.match(/^[-*]\s+(.+)$/)
    if (bullet) {
      listItems.push(<li key={`item-${index}`}>{renderInlineText(bullet[1], `line-${index}`)}</li>)
      return
    }

    flushList()
    if (trimmed) {
      content.push(<p key={`line-${index}`}>{renderInlineText(trimmed, `line-${index}`)}</p>)
    }
  })
  flushList()

  return (
    <div className="assistant-message-content">
      {content}
      {suggestion && (
        <div className="assistant-suggestion">
          <span className="suggestion-icon">✦</span>
          <span><strong>Suggested add-on</strong><span>Would you also like to add <b>{suggestion}</b>?</span></span>
        </div>
      )}
    </div>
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

function MessageProducts({ trace, products, onAdd, onOpen, verifiedProductsOnly = false, comparisonAllowed = true }) {
  const { comparisonProducts, allProducts, recommendation } = useMemo(() => {
    if (!trace?.length && !products?.length) return { comparisonProducts: [], allProducts: [], recommendation: null }
    if (!comparisonAllowed && trace.some(t => t.tool === 'compare_products')) {
      return { comparisonProducts: [], allProducts: [], recommendation: null }
    }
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
        if (comparisonAllowed && t.tool === 'compare_products' && res.products?.length >= 2) {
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
  }, [trace, products, verifiedProductsOnly, comparisonAllowed])

  if (!allProducts.length && !comparisonProducts.length) return null

  if (comparisonProducts.length >= 2) {
    return <ComparisonTable products={comparisonProducts} onAdd={onAdd} />
  }

  return (
    <div className="message-products-section">
      <div className="inline-product-grid">
        {allProducts.map(product => (
          <ProductCard key={product.id} product={product} onAdd={onAdd} onOpen={onOpen} isRecommended={recommendation?.id === product.id} />
        ))}
      </div>
    </div>
  )
}

function catalogImage(product) {
  return product?.image_url || product?.images?.[0] || FALLBACK_PRODUCT_IMAGE
}

function CatalogCard({ product, onOpen }) {
  return (
    <button className="catalog-card" onClick={() => onOpen(product)} aria-label={`View ${product.name}`}>
      <span className="catalog-card-image">
        <img src={catalogImage(product)} alt={product.name} onError={event => {
          event.currentTarget.onerror = null
          event.currentTarget.src = FALLBACK_PRODUCT_IMAGE
        }} />
      </span>
      <span className="catalog-card-bottom">
        <strong>{product.currency === 'INR' ? '₹' : `${product.currency || 'AED'} `}{Number(product.price).toLocaleString()}</strong>
        <span className="catalog-rating">★ {Number(product.rating || 0).toFixed(1)}</span>
      </span>
    </button>
  )
}

function ProductDetail({ product, onBack, onAdd, onBuyNow, isWishlisted, onToggleWishlist, onAskAI }) {
  const [quantity, setQuantity] = useState(1)
  const [tab, setTab] = useState('Description')
  const [activeImage, setActiveImage] = useState(0)
  const [question, setQuestion] = useState('')
  const images = [...new Set([...(product.images || []), product.image_url].filter(Boolean))]
  const displayedImage = images[activeImage] || catalogImage(product)
  const features = Array.isArray(product.features) ? product.features : []
  const currency = product.currency || 'AED'

  function askAboutProduct(event) {
    event.preventDefault()
    const trimmed = question.trim()
    if (!trimmed) return
    onAskAI(`About ${product.name} (${product.id}): ${trimmed}`)
    setQuestion('')
  }

  return (
    <main className="detail-page">
      <button className="back-button" onClick={onBack}>← Back to shop</button>
      <div className="breadcrumbs">Store <span>/</span> {product.category} <span>/</span> <b>{product.name}</b></div>
      <div className="detail-grid">
        <section className="detail-gallery">
          <div className="detail-main-image">
            <img src={displayedImage} alt={product.name} onError={event => {
              event.currentTarget.onerror = null
              event.currentTarget.src = FALLBACK_PRODUCT_IMAGE
            }} />
          </div>
          {images.length > 1 && (
            <div className="thumbnail-row">
              {images.map((image, index) => (
                <button className={index === activeImage ? 'active' : ''} key={image} onClick={() => setActiveImage(index)}>
                  <img src={image} alt={`${product.name} view ${index + 1}`} />
                </button>
              ))}
            </div>
          )}
        </section>
        <section className="detail-info">
          <div className="detail-brand-row">
            <span>{product.brand}</span><span className="detail-category">{product.category}</span>
          </div>
          <h1>{product.name}</h1>
          <div className="detail-rating"><span>★ {Number(product.rating || 0).toFixed(1)}</span> <span>{Number(product.review_count || 0).toLocaleString()} ratings</span></div>
          <div className="detail-price">{currency === 'INR' ? '₹' : `${currency} `}{Number(product.price).toLocaleString()}</div>
          <p className="detail-description">{product.description || 'Product details are not available.'}</p>
          {features.length > 0 && <div className="detail-features">{features.map(feature => <span key={feature}>{feature}</span>)}</div>}
          <p className={`detail-stock ${product.stock > 0 ? 'available' : 'unavailable'}`}>
            {product.stock > 0 ? `✓ In Stock (${product.stock} available)` : 'Currently out of stock'}
          </p>
          <div className="purchase-row">
            <div className="quantity-picker" aria-label="Quantity">
              <button onClick={() => setQuantity(value => Math.max(1, value - 1))} aria-label="Decrease quantity">−</button>
              <span>{quantity}</span>
              <button onClick={() => setQuantity(value => Math.min(Math.max(1, product.stock || 1), value + 1))} aria-label="Increase quantity">+</button>
            </div>
            <button className="primary-button" disabled={!product.stock} onClick={() => onAdd(product, quantity)}>Add to Cart</button>
            <button className="secondary-button" disabled={!product.stock} onClick={() => onBuyNow(product, quantity)}>Buy Now</button>
          </div>
          <div className="detail-actions">
            <button onClick={() => onToggleWishlist(product.id)}>{isWishlisted ? '♥ Saved to wishlist' : '♡ Add to wishlist'}</button>
            <button onClick={() => onAskAI(`Tell me about ${product.name} (${product.id}). What should I know before buying it?`)}>Ask ShopMate AI ↗</button>
          </div>
        </section>
      </div>

      <section className="product-information">
        <div className="detail-tabs" role="tablist">
          {['Description', 'Specifications', 'Reviews'].map(name => (
            <button role="tab" aria-selected={tab === name} className={tab === name ? 'active' : ''} key={name} onClick={() => setTab(name)}>{name}</button>
          ))}
        </div>
        {tab === 'Description' && <p>{product.description || 'No description provided.'}</p>}
        {tab === 'Specifications' && (
          features.length ? <ul className="specification-list">{features.map(feature => <li key={feature}>{feature}</li>)}</ul> : <p>No specifications provided for this item.</p>
        )}
        {tab === 'Reviews' && (
          <div className="reviews-summary">
            <div className="review-score"><strong>{Number(product.rating || 0).toFixed(1)}</strong><span>★ Overall rating</span><small>{Number(product.review_count || 0).toLocaleString()} ratings in catalog</small></div>
            <div className="rating-bars">
              {[5, 4, 3, 2, 1].map(stars => (
                <div className="rating-bar-row" key={stars}><span>{stars} ★</span><div><i style={{ width: '0%' }} /></div></div>
              ))}
              <small>Detailed review breakdown is not provided by the catalog.</small>
            </div>
          </div>
        )}
      </section>

      <section className="embedded-assistant">
        <div className="embedded-heading"><span className="assistant-mark">✦</span><div><strong>Ask ShopMate about this item</strong><small>Product context is included automatically</small></div></div>
        <form className="embedded-form" onSubmit={askAboutProduct}>
          <input value={question} onChange={event => setQuestion(event.target.value)} placeholder={`Ask about ${product.name}...`} aria-label="Ask about this product" />
          <button type="submit" disabled={!question.trim()}>Ask AI</button>
        </form>
      </section>
    </main>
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
  const [chatOpen, setChatOpen] = useState(false)
  const [catalogProducts, setCatalogProducts] = useState([])
  const [catalogError, setCatalogError] = useState('')
  const [selectedProduct, setSelectedProduct] = useState(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [activeCategory, setActiveCategory] = useState('All Products')
  const [showWishlist, setShowWishlist] = useState(false)
  const [wishlist, setWishlist] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('shopmate_wishlist') || '[]')
    } catch {
      return []
    }
  })
  const [apiStatus, setApiStatus] = useState('checking')
  const [ollamaStatus, setOllamaStatus] = useState('checking')
  const [modelName, setModelName] = useState('qwen2.5:7b')
  const [cartError, setCartError] = useState('')
  const [loginOpen, setLoginOpen] = useState(false)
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
      .then(async response => {
        if (!response.ok) throw new Error()
        const health = await response.json()
        setApiStatus('online')
        if (health.model) setModelName(health.model)
        setOllamaStatus(health.ollama?.status || 'unknown')
      })
      .catch(() => {
        setApiStatus('offline')
        setOllamaStatus('unknown')
      })
    refreshCart()
    fetch('/api/products')
      .then(async response => {
        if (!response.ok) throw new Error(`Catalog request failed with HTTP ${response.status}`)
        const data = await response.json()
        setCatalogProducts(data.items || [])
        setCatalogError('')
      })
      .catch(error => setCatalogError(`Could not load products: ${error.message}`))
  }, [])

  useEffect(() => {
    localStorage.setItem('shopmate_wishlist', JSON.stringify(wishlist))
  }, [wishlist])

  useEffect(() => {
    if (!selectedProduct) return
    let active = true
    fetch(`/api/products/${encodeURIComponent(selectedProduct.id)}`)
      .then(async response => {
        if (!response.ok) throw new Error(`Product request failed with HTTP ${response.status}`)
        const product = await response.json()
        if (active) setSelectedProduct(current => current?.id === product.id ? { ...current, ...product } : current)
      })
      .catch(error => {
        if (active) setCatalogError(`Could not load product details: ${error.message}`)
      })
    return () => { active = false }
  }, [selectedProduct?.id])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy, chatOpen])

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
      { role: 'assistant', text: '', trace: [], status: 'Analyzing request...', isStreaming: true, comparisonRequest: isComparisonPrompt(message) }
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

      if (!response.body) throw new Error('The API returned no chat stream.')
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let accumulatedText = ''
      let accumulatedTrace = []
      let completed = false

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
            if (event.result?.cart) {
              setCart(event.result.cart)
              setCartError('')
            }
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
          } else if (event.type === 'cart') {
            setCart(event.cart || event.data || { items: [], item_count: 0, subtotal: 0 })
            setCartError('')
          } else if (event.type === 'status') {
            setMessages(prev => {
              const next = [...prev]
              const last = next[next.length - 1]
              if (last && last.role === 'assistant') next[next.length - 1] = { ...last, status: event.message || event.status || 'Working...' }
              return next
            })
          } else if (event.type === 'done') {
            completed = true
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

      if (!completed) throw new Error('The chat stream ended before the assistant finished. Check the API logs and retry.')
      await refreshCart()
    } catch (e) {
      const errorMessage = e instanceof Error ? e.message : String(e)
      const apiUnavailable = e instanceof TypeError && /fetch/i.test(errorMessage)
      const ollamaUnavailable = /connecterror|connecttimeout|connection refused|all connection attempts failed|ollama.*unavailable/i.test(errorMessage)
      if (apiUnavailable) setApiStatus('offline')
      if (ollamaUnavailable) setOllamaStatus('offline')
      const userMessage = apiUnavailable
        ? 'Could not reach the ShopMate API. Start the backend and confirm it is available at http://localhost:8000, then retry.'
        : ollamaUnavailable
          ? `The ShopMate API is running, but Ollama is unreachable. Start Ollama at its configured address and retry. (${errorMessage})`
          : `Request failed: ${errorMessage}`
      setMessages(prev => {
        const next = [...prev]
        const last = next[next.length - 1]
        if (last && last.role === 'assistant') {
          next[next.length - 1] = {
            ...last,
            text: userMessage,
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

  async function addProduct(product, quantity = 1) {
    try {
      const r = await fetch('/api/cart/items', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Session-ID': SESSION_ID },
        body: JSON.stringify({ product_id: product.id, quantity })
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

  const categories = ['All Products', 'Laptops', 'Phones', 'Audio', 'Appliances', ...new Set(catalogProducts.map(product => product.category).filter(Boolean))]
  const normalizedCategory = value => value.toLowerCase()
  const visibleProducts = catalogProducts.filter(product => {
    const category = normalizedCategory(product.category || '')
    const active = normalizedCategory(activeCategory)
    const categoryMatches = activeCategory === 'All Products'
      || (activeCategory === 'Phones' && /phone|mobile/i.test(category))
      || (activeCategory === 'Audio' && /audio|headphone|earbud/i.test(category))
      || (activeCategory === 'Appliances' && /appliance|refrigerator|fridge/i.test(category))
      || (activeCategory !== 'Phones' && activeCategory !== 'Audio' && activeCategory !== 'Appliances' && (active === category || (activeCategory === 'Laptops' && /laptop/i.test(category))))
    const query = searchQuery.trim().toLowerCase()
    const textMatches = !query || [product.name, product.brand, product.category, product.description].some(value => String(value || '').toLowerCase().includes(query))
    return categoryMatches && textMatches && (!showWishlist || wishlist.includes(product.id))
  })
  const featuredProduct = catalogProducts.find(product => /samsung galaxy s24 ultra/i.test(product.name)) || catalogProducts.find(product => /samsung/i.test(product.brand)) || catalogProducts[0]
  const serviceLabel = apiStatus !== 'online'
    ? `API ${apiStatus}`
    : ollamaStatus === 'online'
      ? 'Live'
      : `API online · Ollama ${ollamaStatus === 'model_missing' ? 'model missing' : ollamaStatus}`

  function toggleWishlist(productId) {
    setWishlist(current => current.includes(productId) ? current.filter(id => id !== productId) : [...current, productId])
  }

  function openChat(prompt) {
    setChatOpen(true)
    if (prompt) sendMessage(prompt)
  }

  function openProduct(product) {
    setSelectedProduct(product)
    setChatOpen(false)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function startNewChat() {
    setMessages([{
      role: 'assistant',
      text: 'Hi! I’m ShopMate AI. I can search our catalog, compare products side-by-side, check stock availability, and manage your cart. What can I help you find today?'
    }])
    setInput('')
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="brand-lockup" onClick={() => { setSelectedProduct(null); setActiveCategory('All Products'); setShowWishlist(false) }} aria-label="ShopMate AI home">
          <span className="logo">✦</span>
          <span className="brand-copy"><strong>ShopMate AI</strong><small>Intelligent shopping, real catalog</small></span>
        </button>
        <form className="header-search" onSubmit={event => { event.preventDefault(); setSelectedProduct(null) }}>
          <span aria-hidden="true">⌕</span>
          <input value={searchQuery} onChange={event => { setSearchQuery(event.target.value); setSelectedProduct(null) }} placeholder="Search products, brands, categories..." aria-label="Search products" />
          {searchQuery && <button type="button" onClick={() => setSearchQuery('')} aria-label="Clear search">×</button>}
        </form>
        <div className="top-actions">
          <span className={`api-pill ${apiStatus === 'online' && ollamaStatus !== 'online' ? 'degraded' : apiStatus}`} title={`API ${apiStatus}; Ollama ${ollamaStatus}`}><i /> <span>{serviceLabel}</span></span>
          <button className={`header-icon-button ${showWishlist ? 'selected' : ''}`} onClick={() => { setShowWishlist(value => !value); setSelectedProduct(null) }} aria-label={`Wishlist, ${wishlist.length} items`}>
            <span>♡</span><small>Wishlist</small><b>{wishlist.length}</b>
          </button>
          <button className="header-icon-button" onClick={() => setCartOpen(true)} aria-label={`Shopping cart, ${cart.item_count} items`}>
            <span>▢</span><small>Cart</small><b>{cart.item_count}</b>
          </button>
          <button className="login-button" onClick={() => setLoginOpen(true)}>Login</button>
          <button className="header-ai-button" onClick={() => openChat()}>＋ Ask AI</button>
        </div>
      </header>

      {cartError && <div className="global-error" role="alert"><span>{cartError}</span><button onClick={() => setCartError('')} aria-label="Dismiss error">×</button></div>}
      {catalogError && <div className="global-error catalog-error" role="alert"><span>{catalogError}</span><button onClick={() => setCatalogError('')} aria-label="Dismiss error">×</button></div>}

      {selectedProduct ? (
        <ProductDetail
          product={selectedProduct}
          onBack={() => setSelectedProduct(null)}
          onAdd={addProduct}
          onBuyNow={async (product, quantity) => { await addProduct(product, quantity); setCartOpen(true) }}
          isWishlisted={wishlist.includes(selectedProduct.id)}
          onToggleWishlist={toggleWishlist}
          onAskAI={openChat}
        />
      ) : (
        <main className="storefront">
          <section className="hero-section">
            <div className="hero-copy">
              <span className="hero-pill"><i /> AI-POWERED SHOPPING</span>
              <h1>Shop Smarter,<br /><span>Not Harder.</span></h1>
              <p>Discover the right products with your local AI shopping assistant. Real catalog, grounded recommendations, and a cart that stays in sync.</p>
              <div className="hero-actions">
                <button className="primary-button" onClick={() => document.getElementById('catalog')?.scrollIntoView({ behavior: 'smooth' })}>Shop Now <span>↓</span></button>
                <button className="secondary-button" onClick={() => openChat('Help me find the right product from the catalog')}>＋ Browse with AI</button>
              </div>
              <div className="hero-trust"><span>✦ Local AI discovery</span><span>✓ Catalog-grounded answers</span></div>
            </div>
            {featuredProduct && (
              <button className="featured-showcase" onClick={() => setSelectedProduct(featuredProduct)} aria-label={`View featured product ${featuredProduct.name}`}>
                <span className="featured-label">FEATURED FIND <i>↗</i></span>
                <img src={catalogImage(featuredProduct)} alt={featuredProduct.name} onError={event => { event.currentTarget.onerror = null; event.currentTarget.src = FALLBACK_PRODUCT_IMAGE }} />
                <span className="featured-meta"><span><small>{featuredProduct.brand}</small><strong>{featuredProduct.name}</strong></span><b>★ {Number(featuredProduct.rating || 0).toFixed(1)}</b></span>
                <span className="featured-price">{featuredProduct.currency === 'INR' ? '₹' : `${featuredProduct.currency || 'AED'} `}{Number(featuredProduct.price).toLocaleString()}</span>
              </button>
            )}
          </section>

          <section className="catalog-section" id="catalog">
            <div className="catalog-heading">
              <div><span className="section-kicker">SHOP THE CATALOG</span><h2>{showWishlist ? 'Your wishlist' : searchQuery ? 'Search results' : 'Find your next favorite'}</h2></div>
              <span className="catalog-count">{visibleProducts.length} {visibleProducts.length === 1 ? 'product' : 'products'}</span>
            </div>
            <nav className="category-strip" aria-label="Product categories">
              {[...new Set(categories)].map(category => (
                <button key={category} className={activeCategory === category ? 'active' : ''} onClick={() => { setActiveCategory(category); setShowWishlist(false) }}>{category}</button>
              ))}
            </nav>
            {visibleProducts.length ? (
              <div className="catalog-grid">
                {visibleProducts.map(product => <CatalogCard key={product.id} product={product} onOpen={setSelectedProduct} />)}
              </div>
            ) : (
              <div className="empty-catalog">
                <span>⌕</span>
                <h3>{catalogProducts.length ? 'No matching products found' : 'Your catalog is getting ready'}</h3>
                <p>{catalogProducts.length ? 'Try another search or choose a different category.' : 'Make sure the API and database are running, then try again.'}</p>
                {!catalogProducts.length && <button className="secondary-button" onClick={() => window.location.reload()}>Retry</button>}
              </div>
            )}
          </section>
        </main>
      )}

      <button className="floating-ai-button" onClick={() => openChat()}>✦ <span>Ask ShopMate AI</span></button>

      {chatOpen && (
        <div className="drawer-backdrop chat-backdrop" onClick={() => setChatOpen(false)}>
          <aside className="chat-drawer" onClick={event => event.stopPropagation()}>
            <div className="chat-drawer-header">
              <div className="chat-drawer-brand"><span className="assistant-mark">✦</span><span><strong>ShopMate AI</strong><small><i className={`health-dot ${apiStatus === 'online' && ollamaStatus === 'online' ? 'online' : 'offline'}`} /> {serviceLabel} · Ollama {modelName}</small></span></div>
              <div className="drawer-header-actions">
                <button onClick={startNewChat}>New Chat</button>
                <button className="close" onClick={() => setChatOpen(false)} aria-label="Close chat">×</button>
              </div>
            </div>
            <div className="chat-messages">
              {messages.map((message, index) => {
                const comparisonOnly = message.role === 'assistant' && message.trace?.some(
                  trace => message.comparisonRequest && trace.tool === 'compare_products' && trace.result?.products?.length >= 2
                )
                return (
                  <div className={`message-row ${message.role}`} key={index}>
                    {message.role === 'assistant' && !comparisonOnly && <div className="mini-avatar">✦</div>}
                    {comparisonOnly ? (
                      <MessageProducts trace={message.trace} products={message.products} onAdd={addProduct} onOpen={openProduct} comparisonAllowed={message.comparisonRequest} />
                    ) : (
                      <div className="bubble-wrapper">
                        <div className="bubble">
                          {message.status && <div className="streaming-status"><i />{message.status}</div>}
                          {message.isStreaming && !message.text && <div className="thinking-loader" aria-label="ShopMate is thinking"><span /><span /><span /></div>}
                          {message.text && <div className="message-text"><AssistantMessageText text={message.text} /></div>}
                          {message.trace?.length > 0 && <details className="tool-details">
                            <summary>Tool calls ({message.trace.length}) · {message.iterations || message.trace.length} step(s)</summary>
                            {message.trace.map((trace, traceIndex) => <div className="tool-call" key={traceIndex}><b>{trace.tool}</b><code>{JSON.stringify(trace.arguments)}</code><pre>{JSON.stringify(trace.result, null, 2)}</pre></div>)}
                          </details>}
                          {message.model && <div className="message-meta">Assistant · {message.model}</div>}
                        </div>
                        {message.role === 'assistant' && <MessageProducts trace={message.trace} products={message.products} onAdd={addProduct} onOpen={openProduct} verifiedProductsOnly={message.bundle_verified} comparisonAllowed={message.comparisonRequest} />}
                      </div>
                    )}
                  </div>
                )
              })}
              <div ref={bottomRef} />
            </div>
            <div className="chat-composer-area">
              <div className="suggestions">
                {suggestions.slice(0, 4).map(suggestion => <button key={suggestion} onClick={() => sendMessage(suggestion)}>{suggestion}</button>)}
              </div>
              <form className="composer" onSubmit={event => { event.preventDefault(); sendMessage() }}>
                <input value={input} onChange={event => setInput(event.target.value)} placeholder="Ask ShopMate anything..." aria-label="Message ShopMate" />
                <button className="send-button" type="submit" disabled={!input.trim() || busy} aria-label="Send message">↑</button>
              </form>
              <p className="disclaimer">Catalog-grounded answers · Your session stays in this browser</p>
            </div>
          </aside>
        </div>
      )}

      {cartOpen && (
        <div className="drawer-backdrop" onClick={() => setCartOpen(false)}>
          <aside className="cart-drawer" onClick={event => event.stopPropagation()}>
            <div className="drawer-head"><div><p className="eyebrow">YOUR SELECTION · {cart.item_count} ITEMS</p><h2>Shopping cart</h2></div><button className="close" onClick={() => setCartOpen(false)} aria-label="Close cart">×</button></div>
            {!cart.items.length ? <div className="cart-empty"><span>▢</span><strong>Your cart is empty</strong><p>Explore the catalog or ask ShopMate to find something.</p></div> : (
              <div className="cart-lines">
                {cart.items.map(item => (
                  <div className="cart-line" key={item.id}>
                    <div className="cart-line-image"><img src={catalogImage(item)} alt="" onError={event => { event.currentTarget.onerror = null; event.currentTarget.src = FALLBACK_PRODUCT_IMAGE }} /></div>
                    <div className="cart-line-info"><strong>{item.name}</strong><small>Qty {item.quantity} · {item.currency || 'AED'} {Number(item.price).toLocaleString()} each</small><b>{item.currency || 'AED'} {Number(item.line_total).toLocaleString()}</b></div>
                    <button className="remove-button" onClick={() => removeProduct(item.id)}>Remove</button>
                  </div>
                ))}
              </div>
            )}
            <div className="cart-total"><span>Subtotal</span><strong>{cart.currency || 'AED'} {Number(cart.subtotal).toLocaleString()}</strong></div>
            <p className="cart-footnote">Cart stays in sync with ShopMate AI. Checkout is not enabled yet.</p>
          </aside>
        </div>
      )}

      {loginOpen && (
        <div className="modal-backdrop" onClick={() => setLoginOpen(false)}>
          <section className="login-modal" onClick={event => event.stopPropagation()}>
            <button className="close" onClick={() => setLoginOpen(false)} aria-label="Close sign-in information">×</button>
            <span className="assistant-mark">✦</span><h2>Welcome to ShopMate</h2>
            <p>Sign-in is not configured in this local demo. Your cart and wishlist are saved in this browser.</p>
            <button className="primary-button" onClick={() => setLoginOpen(false)}>Continue shopping</button>
          </section>
        </div>
      )}
    </div>
  )
}

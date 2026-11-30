import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Boxes, Check, ChevronRight, Edit3, Mic,
  Minus, Plus, Search, Sparkles, Trash2, Volume2, X, AudioLines,
  LayoutDashboard, Store, MessageSquare, ArrowUpRight, Wheat, Milk, Coffee, CookingPot, ShoppingBag, CalendarDays, ShieldCheck,
} from 'lucide-react';
import { RejectedUpdate, confirmInventory, fetchProducts, interpretTranscript, speakWithGemini, serverTranscriptionAvailable, transcribeClip } from './api';

import { listen, recordClip, recordingFormat } from './voice';

type Screen = 'home' | 'assistant' | 'confirm' | 'inventory' | 'manual';
type Mode = 'update' | 'question';
type Stage = 'ready' | 'listening' | 'opening-mic' | 'transcribing' | 'transcript' | 'processing' | 'answer' | 'success' | 'error';
type Unit = 'packets' | 'kg' | 'pieces' | 'bottles' | 'boxes' | 'litres';
type Product = { id: string; name: string; sku: string; quantity: number; unit: Unit };
type Operation = { id: string; productId: string; action: 'increase' | 'decrease'; quantity: number };

function createId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export function App() {
  const initialRoute = window.location.hash.replace('#/', '');
  const [screen, setScreen] = useState<Screen>(initialRoute === 'inventory' ? 'inventory' : initialRoute === 'manual' ? 'manual' : initialRoute === 'voice' || initialRoute === 'ask' ? 'assistant' : 'home');
  const [mode, setMode] = useState<Mode>(initialRoute === 'ask' ? 'question' : 'update');
  const [source, setSource] = useState<'voice' | 'manual'>('voice');
  const [stage, setStage] = useState<Stage>('ready');
  const [products, setProducts] = useState<Product[]>([]);
  const [connectionError, setConnectionError] = useState('');
  const [loading, setLoading] = useState(true);
  const [transcript, setTranscript] = useState('');
  const [operations, setOperations] = useState<Operation[]>([]);
  const [answer, setAnswer] = useState('');
  const [choices, setChoices] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [requestId, setRequestId] = useState(() => createId());
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [uncertainCommit, setUncertainCommit] = useState(false);
  const [updated, setUpdated] = useState<Product[]>([]);
  const voiceSession = useRef<AbortController | null>(null);
  const stopRecording = useRef<(() => void) | null>(null);
  const [serverMic, setServerMic] = useState(false);
  const cancelVoice = () => {
    voiceSession.current?.abort();
    stopRecording.current = null;
  };

  const refreshProducts = async () => {
    const remote = await fetchProducts();
    const rows = remote.map(product => ({ ...product, quantity: Number(product.quantity) }));
    setProducts(rows);
    return rows;
  };

  const connect = async () => {
    setLoading(true); setConnectionError('');
    try { await refreshProducts(); }
    catch (cause) { setConnectionError(cause instanceof Error ? cause.message : 'Could not connect to inventory.'); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    void connect();
    if (recordingFormat()) void serverTranscriptionAvailable().then(setServerMic).catch(() => {});
    return cancelVoice;
  }, []);

  useEffect(() => {
    const onBack = () => {
      cancelVoice();
      const route = window.location.hash.replace('#/', '');
      if (route === 'inventory') setScreen('inventory');
      else if (route === 'manual') setScreen('manual');
      else if (route === 'voice' || route === 'ask') {
        setStage(screen === 'confirm' ? 'transcript' : 'ready');
        setMode(route === 'ask' ? 'question' : 'update');
        setScreen('assistant');
      } else setScreen('home');
    };
    window.addEventListener('popstate', onBack);
    return () => window.removeEventListener('popstate', onBack);
  }, [screen]);

  const goHome = () => { cancelVoice(); window.history.pushState(null, '', '#/home'); setScreen('home'); };
  const goInventory = () => { cancelVoice(); window.history.pushState(null, '', '#/inventory'); setScreen('inventory'); };

  const openAssistant = (nextMode: Mode) => {
    cancelVoice();
    setChoices([]);
    window.history.pushState(null, '', nextMode === 'question' ? '#/ask' : '#/voice');
    setSource('voice');
    setMode(nextMode); setScreen('assistant'); setStage('ready');
    setTranscript(''); setAnswer(''); setError(''); setOperations([]);
  };

  const openManual = () => {
    cancelVoice();
    window.history.pushState(null, '', '#/manual');
    setSource('manual');
    setScreen('manual'); setStage('ready'); setOperations([]); setError(''); setRequestId(createId());
  };

  const prepareManualUpdate = (productId: string, action: 'increase' | 'decrease', quantity: number) => {
    setRequestId(createId());
    setSource('manual');
    setMode('update');
    setOperations([{ id: createId(), productId, action, quantity }]);
    window.history.pushState(null, '', '#/confirm');
    setScreen('confirm');
  };

  const parseTranscript = async (words: string, intentMode: Mode) => {
    cancelVoice();
    const session = new AbortController();
    voiceSession.current = session;
    setChoices([]); setError(''); setStage('processing');
    try {
      const result = await interpretTranscript(words.trim(), intentMode, session.signal);
      if (session.signal.aborted) return;
      if (result.kind === 'clarification') {
        setChoices(result.choices?.map(product => product.name) ?? []);
        setError(result.message); setStage('transcript'); return;
      }
      if (result.kind === 'answer') { setAnswer(result.message); setStage('answer'); return; }
      if (result.operations.some(op => !products.some(p => p.id === op.productId))) {
        const current = await refreshProducts();
        if (session.signal.aborted) return;
        if (result.operations.some(op => !current.some(p => p.id === op.productId))) {
          throw new Error('The catalog changed. Check the product name and try again.');
        }
        setConnectionError('');
      }
      setRequestId(createId());
      setOperations(result.operations.map(op => ({ ...op, id: createId() })));
      window.history.pushState(null, '', '#/confirm');
      setScreen('confirm'); setStage('ready');
    } catch (cause) {
      if (session.signal.aborted) return;
      setError(cause instanceof Error ? cause.message : 'Could not process your words. Try again.');
      setStage('transcript');
    }
  };

  const beginListening = async (intentMode: Mode, useServer = false) => {
    cancelVoice();
    const session = new AbortController();
    voiceSession.current = session;
    setChoices([]); setError('');
    const fail = (message: string) => { setError(message); setStage('transcript'); };
    const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (Recognizer && !useServer) {
      setStage('listening');
      stopRecording.current = listen(new Recognizer(), session.signal, setTranscript,
        words => { setTranscript(words); setStage('transcript'); }, fail);
      return;
    }
    const format = recordingFormat();
    if (!serverMic || !format) {
      fail('Speech recognition is unavailable here. Use your keyboard microphone or type your words below.');
      return;
    }
    try {
      setStage('opening-mic');
      const clip = await recordClip(format, session.signal, stop => {
        stopRecording.current = stop; setStage('listening');
      });
      if (session.signal.aborted) return;
      setStage('transcribing');
      const words = await transcribeClip(clip, session.signal);
      if (session.signal.aborted) return;
      setTranscript(words);
      setStage('transcript');
    } catch (cause) {
      if (!session.signal.aborted) fail(cause instanceof Error ? cause.message : 'Please record again.');
    }
  };

  const updateOperation = (id: string, delta: number) => {
    setOperations(items => items.map(item => item.id === id ? { ...item, quantity: Math.max(1, item.quantity + delta) } : item));
  };

  const confirm = async () => {
    if (isSubmitting) return;
    try {
      setError(''); setIsSubmitting(true);
      const result = await confirmInventory(requestId, operations);
      const balances = new Map(result.movements.map(m => [m.product_id, Number(m.new_quantity)]));
      const affected = products.filter(p => balances.has(p.id)).map(p => ({ ...p, quantity: balances.get(p.id)! }));
      setProducts(current => current.map(p => balances.has(p.id) ? { ...p, quantity: balances.get(p.id)! } : p));
      setUpdated(affected);
      setOperations([]);
      window.history.replaceState(null, '', '#/voice');
      setScreen('assistant'); setStage('success');
    } catch (cause) {
      const uncertain = !(cause instanceof RejectedUpdate);
      setUncertainCommit(uncertain);
      setError(uncertain ? 'The server could not confirm the outcome. Retry this same update to check its status.' : cause.message);
      window.history.pushState(null, '', '#/voice');
      setScreen('assistant'); setStage('error');
    } finally {
      setIsSubmitting(false);
    }
  };

  const speak = async (text: string) => {
    setError('');
    try {
      await speakWithGemini(text);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Spoken feedback is unavailable.');
    }
  };

  const title = screen === 'home' ? 'Counter overview' : screen === 'inventory' ? 'Inventory' : screen === 'manual' ? 'Manual update' : screen === 'confirm' ? 'Review changes' : mode === 'update' ? 'Voice update' : 'Ask stock';
  useEffect(() => {
    document.title = title + ' · Invento Voice';
    document.getElementById('main-content')?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [title]);

  const chooseProduct = (name: string) => {
    const unclear = error.match(/‘(.+?)’/)?.[1];
    if (mode === 'question') {
      const question = 'How much ' + name + ' is left?';
      setTranscript(question);
      void parseTranscript(question, 'question');
      return;
    }
    else if (unclear && transcript.toLowerCase().includes(unclear.toLowerCase())) {
      const offset = transcript.toLowerCase().indexOf(unclear.toLowerCase());
      setTranscript(transcript.slice(0, offset) + name + transcript.slice(offset + unclear.length));
    } else {
      setError('Use ' + name + ' in your transcript and check the quantity.');
      setChoices([]);
      return;
    }
    setError('');
    setChoices([]);
  };

  const inventoryStatus = loading ? 'Connecting' : connectionError ? 'Inventory unavailable' : 'Live inventory';
  const editPendingUpdate = () => {
    if (source === 'manual') { window.history.pushState(null, '', '#/manual'); setScreen('manual'); }
    else { window.history.pushState(null, '', '#/voice'); setScreen('assistant'); setStage('transcript'); }
  };

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>Skip to content</a>
      <header className="masthead">
        <button className="brand" onClick={goHome} aria-label="Invento Voice home"><AudioLines aria-hidden="true" /> Invento <span>Voice</span></button>
        <span className="shop"><Store size={17} /> Shop workspace</span>
        <span className="connection" role="status"><i className={loading || connectionError ? 'unavailable' : ''} />{inventoryStatus}</span>
      </header>
      <nav className="rail" aria-label="Workspace">
        <NavItem active={screen === 'home'} label="Overview" icon={<LayoutDashboard />} onClick={goHome} />
        <NavItem active={screen === 'inventory'} label="Inventory" icon={<Boxes />} onClick={goInventory} />
        <NavItem active={(screen === 'assistant' && mode === 'update' && source === 'voice') || (screen === 'confirm' && source === 'voice')} label="Voice update" icon={<Mic />} onClick={() => openAssistant('update')} />
        <NavItem active={screen === 'assistant' && mode === 'question'} label="Ask stock" icon={<MessageSquare />} onClick={() => openAssistant('question')} />
        <NavItem active={screen === 'manual' || (screen === 'confirm' && source === 'manual')} label="Manual entry" icon={<Edit3 />} onClick={openManual} />
      </nav>
      <main id="main-content" className={'workspace workspace-' + screen} tabIndex={-1}>
        <div className="page-heading"><h1>{title}</h1><time><CalendarDays size={16} />{new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date())}</time></div>
        {screen === 'home' && <Home products={products} available={!loading && !connectionError}
          onUpdate={() => { openAssistant('update'); void beginListening('update'); }}
          onQuestion={() => openAssistant('question')} onManual={openManual} onInventory={goInventory} />}
        {(loading || connectionError) && <div className="connection-notice" role="status"><p>{loading ? 'Opening your stock ledger…' : connectionError}</p>{!loading && <button className="ghost-button" onClick={connect}>Retry connection</button>}</div>}
        {screen === 'assistant' && <Assistant mode={mode} stage={stage} choices={choices} onChoose={chooseProduct} transcript={transcript} setTranscript={setTranscript} answer={answer} error={error} updated={updated} canRetryCommit={uncertainCommit && operations.length > 0} submitting={isSubmitting} source={source} onListen={() => beginListening(mode)} onServerListen={serverMic ? () => beginListening(mode, true) : undefined} onStop={() => stopRecording.current?.()} onType={() => { setStage('transcript'); setError(''); }} onParse={() => parseTranscript(transcript, mode)} onEdit={editPendingUpdate} onCommitRetry={confirm} onHome={goHome} onFollowUp={() => { setStage('ready'); setTranscript(''); setAnswer(''); }} onSpeak={speak} />}
        {!loading && !connectionError && screen === 'confirm' && <Confirmation transcript={source === 'voice' ? transcript : ''} products={products} operations={operations} submitting={isSubmitting} onAdjust={updateOperation} onRemove={(id: string) => setOperations(ops => ops.filter(op => op.id !== id))} onEdit={editPendingUpdate} onConfirm={confirm} />}
        {!loading && !connectionError && screen === 'inventory' && <Inventory products={products} query={query} setQuery={setQuery} onUpdate={() => openAssistant('update')} onManual={openManual} />}
        {!loading && !connectionError && screen === 'manual' && (products.length ? <ManualUpdate products={products} initial={source === 'manual' ? operations[0] : undefined} onContinue={prepareManualUpdate} /> : <div className="empty-state"><h2>Your catalog is empty</h2><p>Add products to your catalog before recording stock movements.</p></div>)}
      </main>
    </div>
  );
}

function Home({ available, products, onUpdate, onQuestion, onManual, onInventory }: { available: boolean; products: Product[]; onUpdate: () => void; onQuestion: () => void; onManual: () => void; onInventory: () => void }) {
  const featuredIds = ['maggi70', 'sugar', 'rice', 'toordal', 'milk'];
  const featured = featuredIds.flatMap(id => products.filter(product => product.id === id));
  return <div className="home-screen">
    <section className="voice-banner">
      <div className="banner-copy">
        <span className="voice-caption"><AudioLines size={18} /> Voice assistant</span>
        <h2>Speak it. Stock it.<br />Know it.</h2>
        <p>Record sales and deliveries in your own words.</p>
        <span className="banner-note"><ShieldCheck size={16} aria-hidden="true" /> Review every change before saving</span>
      </div>
      <div className="signal-art" aria-hidden="true">
        {Array.from({length: 65}, (_, i) => {
          const envelope = Math.sin(Math.PI * i / 64);
          const wave = Math.abs(Math.sin(i * .19) * Math.cos(i * .064));
          return <i key={i} style={{height: (3 + envelope * (10 + 84 * wave)) + '%'}} />;
        })}
      </div>
      <button className="mic-action" onClick={onUpdate}><Mic size={44} aria-hidden="true" /><span>Speak to update</span><small>Tap to start</small></button>
    </section>
    <div className="quick-actions">
      <button onClick={onQuestion}><span className="tile-icon"><MessageSquare /></span><span><strong>Ask about stock</strong><small>“How much sugar is left?”</small></span><ArrowUpRight /></button>
      <button onClick={onManual}><span className="tile-icon sand"><Edit3 /></span><span><strong>Manual entry</strong><small>Choose a product and quantity</small></span><ArrowUpRight /></button>
    </div>
    {available && <section className="shelf">
      <div className="section-heading"><h2>On the shelf</h2><button className="text-button" onClick={onInventory}>View inventory <ChevronRight size={16} /></button></div>
      <Ledger products={featured.length ? featured : products.slice(0,5)} />
    </section>}
  </div>;
}

function Ledger({ products }: { products: Product[] }) {
  return <table className="ledger">
    <thead><tr><th scope="col">Product</th><th scope="col" className="sku-col">SKU</th><th scope="col">On hand</th></tr></thead>
    <tbody>{products.map(product => {
      const Icon = /rice|dal|atta/i.test(product.name) ? Wheat : /maggi/i.test(product.name) ? CookingPot : /milk/i.test(product.name) ? Milk : /coffee|tea/i.test(product.name) ? Coffee : ShoppingBag;
      return <tr key={product.id}>
        <th scope="row"><span className="product-cell"><span className={'product-mark tone-' + (product.name.length % 4)}><Icon size={19} /></span><span>{product.name}<small className="mobile-sku">{product.sku}</small></span></span></th>
        <td className="sku-col">{product.sku}</td><td><b>{product.quantity.toLocaleString('en-IN')}</b> <span>{product.unit}</span></td>
      </tr>;
    })}</tbody>
  </table>;
}

function Assistant({ mode, stage, choices, onChoose, transcript, setTranscript, answer, error, updated, canRetryCommit, submitting, source, onListen, onServerListen, onStop, onType, onParse, onEdit, onCommitRetry, onHome, onFollowUp, onSpeak }: any) {
  const listening = stage === 'listening';
  return <div className="screen assistant-screen">
    {(stage === 'ready' || listening) && <section className={`listen-stage ${listening ? 'is-listening' : ''}`}>
      <h2 role="status">{listening ? 'Listening…' : mode === 'update' ? 'Record a stock update' : 'Ask about any product'}</h2>
      <p id="voice-hint">{listening ? 'Speak naturally, then tap to finish.' : mode === 'update' ? 'Tell us what sold or what arrived.' : 'Say a product name and ask what’s left.'}</p>
      <button className="giant-mic" onClick={listening ? onStop : onListen} aria-label={listening ? 'Stop listening' : 'Tap to speak'} aria-describedby="voice-hint">
        {listening ? <span className="stop-recording" aria-hidden="true" /> : <Mic size={48} aria-hidden="true" />}
        <span>{listening ? 'Tap to finish' : 'Tap to speak'}</span>
        <span className="ring r1" aria-hidden="true" /><span className="ring r2" aria-hidden="true" />
      </button>
      <div className="waveform" aria-hidden="true">{Array.from({ length: 24 }, (_, i) => <i key={i} style={{ animationDelay: `${(i % 9) * 0.06}s`, height: listening ? `${18 + ((i * 17) % 65)}%` : '12%' }} />)}</div>
      {!listening && <p className="voice-example">{mode === 'update' ? '“5 Maggi packets sold, add 10 kg sugar.”' : '“How much sugar is left?”'}</p>}
      {listening && transcript && <blockquote>{transcript}</blockquote>}
      {!listening && <button className="ghost-button type-instead" onClick={onType}><Edit3 size={18} aria-hidden="true" /> Type instead</button>}
    </section>}
    {(stage === 'opening-mic' || stage === 'transcribing') && <section className="processing" role="status"><Mic /><h2>{stage === 'opening-mic' ? 'Opening microphone…' : 'Transcribing recording…'}</h2></section>}
    {stage === 'transcript' && <section className="transcript-stage">
      <div className="transcript-heading"><h2>Review your words</h2><p>Correct any product or number before continuing.</p>{error && <p className="inline-error" role="alert">{error}</p>}{choices.length > 0 && <div className="match-choices">{choices.map((name: string) => <button key={name} className="ghost-button" onClick={() => onChoose(name)}>{name}</button>)}</div>}</div>
      <div className="transcript-card">
        <div className="card-label"><Edit3 size={15} /> Transcript</div>
        <textarea maxLength={2000} aria-label="Recognized transcript" placeholder={mode === 'update' ? 'Example: Five Maggi packets were sold, add 50 kg sugar.' : 'Example: How much sugar is left?'} value={transcript} onChange={e => setTranscript(e.target.value)} spellCheck="true" />
      </div>
      <div className="transcript-actions"><button className="ghost-button" onClick={onListen}>Record again</button>{onServerListen && <button className="ghost-button" onClick={onServerListen}>Record with Gemini</button>}<button className="primary-button" disabled={!transcript.trim()} onClick={onParse}>Continue <ChevronRight size={19} /></button></div>
    </section>}
    {stage === 'processing' && <section className="processing" role="status"><div className="scanner"><Sparkles size={32} /></div><h2>Understanding command</h2><p>Matching products, quantities and stock actions…</p></section>}
    {stage === 'answer' && <section className="result-panel"><div className="result-icon"><Check /></div><span className="eyebrow">Stock answer</span><h2>{answer}</h2><p>Current quantity in your ledger.</p>{error && <p className="inline-error" role="alert">{error}</p>}<div className="result-actions"><button className="ghost-button" onClick={() => onSpeak(answer)}><Volume2 size={18} /> Listen</button><button className="primary-button" onClick={onFollowUp}><Mic size={19} /> Ask a follow-up</button></div></section>}
    {stage === 'success' && <section className="result-panel"><div className="result-icon"><Check /></div><h2>Inventory updated successfully.</h2><div className="updated-list">{updated.map((p: Product) => <div key={p.id}><span>{p.name}</span><strong>{p.quantity} {p.unit}</strong></div>)}</div>{error && <p className="inline-error" role="alert">{error}</p>}<div className="result-actions"><button className="ghost-button" onClick={() => onSpeak('Inventory updated successfully.')}><Volume2 size={18} /> Speak</button><button className="primary-button" onClick={onHome}>Done</button></div></section>}
    {stage === 'error' && <section className="result-panel error-panel"><div className="result-icon"><X /></div><h2>{error}</h2><p>{canRetryCommit ? 'The retry uses the same request ID to prevent a duplicate stock movement.' : 'Your update is saved for editing.'}</p><div className="result-actions">{canRetryCommit ? <button className="primary-button" disabled={submitting} onClick={onCommitRetry}>{submitting ? 'Checking…' : 'Retry same update'}</button> : <button className="ghost-button" onClick={onEdit}>Edit {source === 'manual' ? 'update' : 'transcript'}</button>}</div></section>}
  </div>;
}

function Confirmation({ transcript, products, operations, submitting, onAdjust, onRemove, onEdit, onConfirm }: any) {
  return <div className="screen confirm-screen">
    <div className="confirm-intro"><h2>Here’s what I understood.</h2><p>Check every product and quantity. Nothing changes until you confirm.</p>{transcript && <blockquote aria-label="Recognized transcript">{transcript}</blockquote>}</div>
    <div className="operation-list">{operations.map((op: Operation) => {
      const p = products.find((item: Product) => item.id === op.productId)!;
      const next = p.quantity + (op.action === 'increase' ? op.quantity : -op.quantity);
      return <article key={op.id} className={`operation-card ${op.action}`}>
        <div className="op-main"><span className="delta">{op.action === 'increase' ? '+' : '−'}{op.quantity} <small>{p.unit.toUpperCase()}</small></span><div><h3>{p.name}</h3><span className="sku">{p.sku}</span></div><button className="remove-op" disabled={submitting} aria-label={`Remove ${p.name} from this update`} onClick={() => onRemove(op.id)}><Trash2 size={17} /></button></div>
        <div className="op-footer"><div className="quantity-shift"><span>On hand {p.quantity}</span><ChevronRight size={16} /><strong className="changed-quantity" key={next}>{next} {p.unit}</strong></div><div className="nudges"><button disabled={submitting || op.quantity <= 1} aria-label={`Decrease ${p.name} change by one`} onClick={() => onAdjust(op.id, -1)}><Minus size={16} /></button><span>Quantity</span><button disabled={submitting} aria-label={`Increase ${p.name} change by one`} onClick={() => onAdjust(op.id, 1)}><Plus size={16} /></button></div></div>
      </article>;
    })}</div>
    <div className="safety-note"><ShieldCheck size={18} /><span>{operations.length === 0 ? "All changes removed. Edit your update to continue." : operations.length === 1 ? "1 change ready to review" : operations.length + " changes ready to review"}</span></div>
    <div className="sticky-actions"><button className="ghost-button" disabled={submitting} onClick={onEdit}><Edit3 size={18} /> Edit</button><button className="primary-button" disabled={!operations.length || submitting} onClick={onConfirm}>{submitting ? <Sparkles size={19} /> : <Check size={19} />} {submitting ? 'Saving…' : 'Confirm changes'}</button></div>
  </div>;
}

function Inventory({ products, query, setQuery, onUpdate, onManual }: { products: Product[]; query: string; setQuery: (v: string) => void; onUpdate: () => void; onManual: () => void }) {
  const visible = useMemo(() => products.filter(p => `${p.name} ${p.sku}`.toLowerCase().includes(query.toLowerCase())), [products, query]);
  return <div className="screen inventory-screen">
    
    <div className="inventory-toolbar"><label className="search-box"><span className="sr-only">Search product or SKU</span><Search size={20} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search product or SKU" />{query && <button aria-label="Clear search" onClick={() => setQuery('')}><X size={18} /></button>}</label><div className="inventory-action-dock"><button className="ghost-button" onClick={onManual}><Edit3 size={18} /><span>Type update</span></button><button className="primary-button" onClick={onUpdate}><Mic size={20} /><span>Speak update</span></button></div></div>
    <div className="catalog-count" role="status">Showing {visible.length} of {products.length} products</div>
    <Ledger products={visible} />
    {!visible.length && <div className="empty-state"><Search size={28} /><h3>No matching products</h3><p>Try another product name or SKU.</p><button className="ghost-button" onClick={() => setQuery('')}>Clear search</button></div>}
  </div>;
}

function ManualUpdate({ products, initial, onContinue }: { products: Product[]; initial?: Operation; onContinue: (productId: string, action: 'increase' | 'decrease', quantity: number) => void }) {
  const [productId, setProductId] = useState(initial?.productId ?? products[0].id);
  const [action, setAction] = useState<'increase' | 'decrease'>(initial?.action ?? 'increase');
  const [quantity, setQuantity] = useState(initial ? String(initial.quantity) : '');
  const selected = products.find(p => p.id === productId)!;
  const amount = Number(quantity);
  const overdrawn = action === 'decrease' && amount > selected.quantity;
  const valid = Number.isFinite(amount) && amount > 0 && !overdrawn;
  return <div className="screen manual-screen">
    
    <form className="manual-form" onSubmit={e => { e.preventDefault(); if (valid) onContinue(productId, action, amount); }}>
      <label><span>Product</span><select value={productId} onChange={e => setProductId(e.target.value)}>{products.map(p => <option key={p.id} value={p.id}>{p.name} — {p.quantity} {p.unit}</option>)}</select></label>
      <fieldset><legend>Stock movement</legend><div className="action-toggle"><button type="button" aria-pressed={action === 'increase'} className={action === 'increase' ? 'selected add' : ''} onClick={() => setAction('increase')}><Plus size={19} /> Received</button><button type="button" aria-pressed={action === 'decrease'} className={action === 'decrease' ? 'selected remove' : ''} onClick={() => setAction('decrease')}><Minus size={19} /> Sold</button></div></fieldset>
      <label><span>Quantity ({selected.unit.toUpperCase()})</span><input type="number" min="0.001" step="0.001" inputMode="decimal" value={quantity} onChange={e => setQuantity(e.target.value)} placeholder="Enter quantity" /></label>
      <div className="manual-preview" aria-live="polite"><span>{valid ? 'Stock after confirmation' : 'Current stock'}</span><strong className="changed-quantity" key={productId + action + quantity}>{valid ? Number((selected.quantity + (action === 'increase' ? amount : -amount)).toFixed(3)) : selected.quantity} <small>{selected.unit}</small></strong></div>
      {overdrawn && <p className="inline-error" role="alert">Only {selected.quantity} {selected.unit} of {selected.name} are available.</p>}
      <button className="primary-button full" disabled={!valid} type="submit">Review update <ChevronRight size={19} /></button>
    </form>
  </div>;
}

function NavItem({ active, label, icon, onClick }: any) { return <button className={active ? 'active' : ''} aria-current={active ? 'page' : undefined} onClick={onClick}>{icon}<span>{label}</span></button>; }

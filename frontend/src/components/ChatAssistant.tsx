import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ArrowUp, Boxes, Check, ChevronRight, Database, Loader2, MessageCircle, Plus, ShieldCheck, Sparkles, Truck, X } from "lucide-react";
import { api } from "@/lib/api";
import type { AssistantReply } from "@/types/api";

interface Message { role: "user" | "assistant"; content: string; reply?: AssistantReply }
const STARTERS = [
  { icon: Truck, title: "Find reliable suppliers", question: "Which suppliers need attention and why?", hint: "Delivery performance & risk" },
  { icon: Boxes, title: "Spot potential excess", question: "Where do we have potential excess stock?", hint: "Stock, demand & safety buffers" },
  { icon: ShieldCheck, title: "See shortage risks", question: "Which medicines face a shortage?", hint: "What needs attention first" },
  { icon: Database, title: "Understand the platform", question: "Explain this project and what each page does", hint: "Data, pages & MLOps" },
];

// Render a deliberately small, safe Markdown subset. No HTML or model-generated links.
function Answer({ text }: { text: string }) {
  return <div className="space-y-2.5 break-words text-[13px] leading-relaxed">{text.split(/\n\s*\n/).map((paragraph, i) => (
    <p key={i} className="whitespace-pre-line">{paragraph.split(/(\*\*[^*]+\*\*)/g).map((part, j) =>
      part.startsWith("**") ? <strong key={j} className="font-semibold">{part.slice(2, -2)}</strong> : part
    )}</p>
  ))}</div>;
}

export function ChatAssistant() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState("");
  const launcher = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController>();
  const location = useLocation();
  const { data: capabilities, isError: capabilitiesError } = useQuery({ queryKey: ["assistant-capabilities"], queryFn: api.assistantCapabilities, enabled: open, retry: false, staleTime: 60_000 });
  const latest = [...messages].reverse().find(m => m.reply)?.reply;
  const engine = latest?.engine ?? capabilities?.engine;

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => { if (open && messages.length > 0) end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [messages, busy, open]);
  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => composer.current?.focus(), 50);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
      if (event.key === "Tab") {
        const focusable = panel.current?.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], textarea');
        if (!focusable?.length) return;
        const first = focusable[0], last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { clearTimeout(timer); document.body.style.overflow = previousOverflow; document.removeEventListener("keydown", onKey); launcher.current?.focus(); };
  }, [open]);

  async function send(question: string, isRetry = false) {
    const text = question.trim();
    if (!text || busy) return;
    const history = (isRetry ? messages.slice(0, -1) : messages).slice(-8).map(({ role, content }) => ({ role, content: content.slice(0, 2000) }));
    if (!isRetry) setMessages(old => [...old, { role: "user" as const, content: text }].slice(-30));
    setDraft(""); setBusy(true); setError(""); setRetry(text);
    abort.current = new AbortController();
    try {
      const reply = await api.assistantChat(text, history, location.pathname, abort.current.signal);
      setMessages(old => [...old, { role: "assistant" as const, content: reply.answer, reply }].slice(-30));
      setRetry("");
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) setError(err instanceof Error ? err.message : "Unable to connect. Please try again.");
    } finally { setBusy(false); }
  }

  return <>
    <button ref={launcher} onClick={() => setOpen(true)} aria-label="Open PharmaShield Assistant" aria-haspopup="dialog" aria-expanded={open}
      className="fixed bottom-5 right-5 z-40 flex items-center gap-2.5 rounded-full border border-teal-400/40 bg-navy-900 py-3.5 pl-4 pr-5 text-white shadow-[0_8px_32px_rgba(11,31,58,0.25)] transition hover:-translate-y-1 hover:bg-navy-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-teal-500 motion-reduce:transform-none sm:bottom-6 sm:right-6">
      <span className="relative"><MessageCircle className="h-5 w-5 text-teal-300" /><span className="absolute -right-1 -top-1 h-2 w-2 rounded-full border-2 border-navy-900 bg-teal-400" /></span>
      <span className="text-sm font-semibold">Ask PharmaShield</span><Sparkles className="h-3.5 w-3.5 text-teal-300" />
    </button>
    {open && <div className="fixed inset-0 z-[70] bg-navy-950/25 backdrop-blur-[2px]" onMouseDown={event => { if (event.target === event.currentTarget) setOpen(false); }}>
      <section ref={panel} role="dialog" aria-modal="true" aria-labelledby="assistant-title" className="absolute inset-x-2 bottom-2 flex h-[min(760px,calc(100dvh-16px))] flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-2xl sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[460px] sm:rounded-3xl">
        <header className="relative shrink-0 overflow-hidden bg-navy-900 px-5 pb-5 pt-5 text-white">
          <div className="pointer-events-none absolute -right-12 -top-20 h-48 w-48 rounded-full bg-teal-500/10 blur-2xl" />
          <div className="relative flex items-center gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-teal-300/20 bg-teal-500/15"><Sparkles className="h-5 w-5 text-teal-300" /></div>
            <div className="flex-1"><h2 id="assistant-title" className="text-base font-semibold tracking-tight">PharmaShield Assistant</h2><p className="mt-0.5 text-[11px] text-slate-300">Your supply chain, explained.</p></div>
            <button aria-label="Start new chat" title="Start new chat" disabled={busy} onClick={() => { setMessages([]); setError(""); setRetry(""); composer.current?.focus(); }} className="rounded-lg p-2 text-slate-300 hover:bg-white/10 hover:text-white disabled:opacity-40"><Plus className="h-4 w-4" /></button>
            <button aria-label="Close assistant" onClick={() => setOpen(false)} className="rounded-lg p-2 text-slate-300 hover:bg-white/10 hover:text-white"><X className="h-4 w-4" /></button>
          </div>
          <div className="relative mt-4 flex items-center gap-2 text-[10px] font-medium"><span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-2.5 py-1"><span className="h-1.5 w-1.5 rounded-full bg-teal-300" />{engine === "openai" ? latest ? "OpenAI connected" : "OpenAI enabled" : engine === "local" ? "Local data guide" : "Checking connection…"}</span><span className="text-slate-400">Read-only • Evidence included</span></div>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-5 sm:px-5" aria-label="Chat messages">
          {messages.length === 0 && <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-teal-700 dark:text-teal-300">A little clarity goes a long way</p>
            <h3 className="mt-2 text-[25px] font-semibold leading-tight tracking-tight">Know what matters.<br /><span className="text-muted-foreground">Ask your data.</span></h3>
            <p className="mt-3 text-[13px] leading-relaxed text-muted-foreground">Explore suppliers, find stock imbalances, or understand the platform. Ask in English or Hinglish using a medicine ID, supplier ID, or topic.</p>
            <div className="mt-5 grid grid-cols-2 gap-2.5">{STARTERS.map(({ icon: Icon, title, question, hint }) => <button key={title} disabled={busy} onClick={() => void send(question)} className="group rounded-xl border border-border bg-background p-3 text-left transition hover:border-teal-500/60 hover:bg-teal-500/5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-500">
              <Icon className="mb-3 h-4 w-4 text-teal-700 dark:text-teal-300" /><span className="block text-xs font-semibold leading-snug">{title}</span><span className="mt-1 block text-[10px] leading-relaxed text-muted-foreground">{hint}</span><ArrowRight className="mt-3 h-3.5 w-3.5 text-muted-foreground transition group-hover:translate-x-1 group-hover:text-teal-600" />
            </button>)}</div>
            <p className="mt-5 rounded-xl border border-dashed border-border p-3 text-[11px] leading-relaxed text-muted-foreground"><span className="font-semibold text-foreground">Try being specific</span><br />“SUP-001 acha supplier hai?” or “MED-003 ka excess stock kahan hai?”</p>
          </div>}

          <div className="space-y-5">{messages.map((message, i) => message.role === "user" ?
            <div key={i} className="ml-9 flex justify-end"><div className="max-w-full whitespace-pre-wrap break-words rounded-2xl rounded-br-sm bg-navy-900 px-4 py-3 text-[13px] leading-relaxed text-white dark:bg-teal-700">{message.content}</div></div> :
            <article key={i} className="min-w-0">
              <div className="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground"><Sparkles className="h-3 w-3 text-teal-600" />{message.reply?.engine === "openai" ? "PharmaShield AI" : "Local data guide"}</div>
              <Answer text={message.content} />
              {message.reply && <>
                {message.reply.evidence.length > 0 && <details className="mt-3 rounded-xl border border-border bg-background"><summary className="cursor-pointer px-3 py-2.5 text-[11px] font-semibold text-teal-700 dark:text-teal-300">View supporting data ({message.reply.evidence.length})</summary><div className="space-y-2 px-3 pb-3">{message.reply.evidence.map((item, j) => <div key={j} className="rounded-lg border border-border bg-card p-2.5"><p className="text-[10px] text-muted-foreground">{item.label}</p><p className="mt-0.5 text-xs font-semibold">{item.value}</p><p className="mt-1 text-[10px] leading-relaxed text-muted-foreground">{item.detail}</p></div>)}</div></details>}
                <div className="mt-3 flex flex-wrap gap-1.5">{message.reply.sources.map(source => <Link key={source.href} to={source.href} onClick={() => setOpen(false)} className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-1 text-[10px] text-muted-foreground hover:border-teal-600 hover:text-teal-700 dark:hover:text-teal-300">{source.label}<ChevronRight className="h-3 w-3" /></Link>)}</div>
                <p className="mt-2 text-[10px] text-muted-foreground">{message.reply.mode === "snapshot" ? "Databricks snapshot" : message.reply.mode === "demo" ? "Generated demo" : "Project guide"}{message.reply.reference_date && ` · Ref ${message.reply.reference_date}`} · Synthetic prototype</p>
                {message.reply.exported_at && <p className="mt-1 text-[10px] text-muted-foreground">Exported {message.reply.exported_at.slice(0, 10)} · Refresh requires a new export</p>}
                {message.reply.warnings.length > 0 && <div className="mt-2 space-y-1 border-l-2 border-amber-400/60 pl-2.5">{message.reply.warnings.map((warning, j) => <p key={j} className="text-[10px] leading-relaxed text-muted-foreground">{warning}</p>)}</div>}
              </>}
            </article>
          )}</div>
          {busy && <div role="status" className="mt-5 flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin text-teal-600 motion-reduce:animate-none" />Checking the evidence…</div>}
          {error && <div role="alert" className="mt-4 rounded-xl border border-rose-300/50 bg-rose-500/5 p-3"><p className="text-xs text-foreground">{error}</p><button disabled={busy} onClick={() => void send(retry, true)} className="mt-2 text-xs font-semibold text-teal-700 dark:text-teal-300">Retry question</button></div>}
          {capabilitiesError && !messages.length && <p role="alert" className="mt-3 text-xs text-muted-foreground">Assistant connection unavailable. Check that the backend is running.</p>}
          {latest && !busy && !error && <div className="mt-5 flex flex-wrap gap-1.5">{latest.followups.slice(0, 2).map(q => <button key={q} onClick={() => void send(q)} className="rounded-lg border border-dashed border-border px-2.5 py-2 text-left text-[10px] text-muted-foreground hover:border-teal-500 hover:text-foreground">{q}</button>)}</div>}
          <div ref={end} />
        </div>

        <footer className="shrink-0 border-t border-border bg-card p-3 pb-[max(12px,env(safe-area-inset-bottom))] sm:p-4">
          <form onSubmit={event => { event.preventDefault(); void send(draft); }} className="rounded-2xl border border-border bg-background p-2 transition focus-within:border-teal-500/70 focus-within:ring-2 focus-within:ring-teal-500/10">
            <label htmlFor="assistant-question" className="sr-only">Ask a supply chain question</label>
            <textarea id="assistant-question" ref={composer} value={draft} onChange={e => setDraft(e.target.value)} maxLength={2000} rows={2} placeholder="Ask about a supplier, medicine, or page…" onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(draft); } }} className="max-h-24 w-full resize-none bg-transparent px-2 py-1 text-[13px] leading-relaxed outline-none placeholder:text-muted-foreground" />
            <div className="flex items-center justify-between pl-2"><span className="text-[10px] text-muted-foreground">{draft.length > 1800 ? `${draft.length}/2000` : "English / Hinglish"}</span><button type="submit" disabled={!draft.trim() || busy} aria-label="Send question" className="flex h-8 w-8 items-center justify-center rounded-xl bg-teal-700 text-white transition hover:bg-teal-600 disabled:opacity-40">{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}</button></div>
          </form>
          <p className="mt-2 flex items-start justify-center gap-1 text-center text-[9px] leading-relaxed text-muted-foreground"><Check className="mt-0.5 h-2.5 w-2.5 shrink-0" />{capabilities?.engine === "openai" ? "Selected data & messages go to OpenAI. No secrets or patient data." : "Local data & documented rules. No external AI calls. Advisory only."}</p>
        </footer>
      </section>
    </div>}
  </>;
}

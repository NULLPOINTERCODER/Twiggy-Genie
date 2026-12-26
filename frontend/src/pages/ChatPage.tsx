import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowUp,
  Check,
  CheckCircle2,
  ClipboardList,
  Clock,
  Loader2,
  LogOut,
  MapPin,
  Menu,
  MessageSquarePlus,
  Mic,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Square,
  Trash2,
  User as UserIcon,
  UtensilsCrossed,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { DishResultList } from '../components/DishResultList';
import { useAuth } from '../hooks/useAuth';
import { useVoiceChat } from '../hooks/useVoiceChat';
import { api, streamChat } from '../services/api';
import type {
  Cart,
  ChatMessage,
  ConversationSummary,
  Order,
  OrderPreview,
  SearchDishCard,
  ToolTraceItem,
} from '../types';

const SUGGESTED_PROMPTS = [
  'Order something spicy under ₹300 that arrives in 30 minutes, no peanuts',
  'Find a light Jain lunch option',
  'Show desserts under ₹150',
  'I want prawn curry',
];

function formatTime(iso?: string): string {
  const d = iso ? new Date(iso) : new Date();
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function firstNameFromEmail(email?: string): string {
  if (!email) return 'Account';
  const raw = email.split('@')[0].split(/[._-]/)[0];
  return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : 'Account';
}

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[#1C1C1C]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={idx}>{part.replace(/\*\*/g, '')}</span>;
  });
}

function FormattedMessage({ content }: { content: string }) {
  const lines = content.split('\n');
  return (
    <div className="space-y-1.5 text-[14px] leading-[1.6] text-[#282C3F]">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return <div key={idx} className="h-1" />;
        if (/^[-*]\s+/.test(line)) {
          return (
            <div key={idx} className="flex items-start gap-2 pl-1">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#FC8019]" />
              <span>{renderInlineBold(line.replace(/^[-*]\s+/, ''))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineBold(line)}</p>;
      })}
    </div>
  );
}

export function ChatPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);

  const [cart, setCart] = useState<Cart | null>(null);
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [lastOrder, setLastOrder] = useState<Order | null>(null);
  const [cartBusy, setCartBusy] = useState(false);
  const [addingDishId, setAddingDishId] = useState<string | null>(null);
  const [highValueChecked, setHighValueChecked] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const sendMessageRef = useRef<(text?: string) => Promise<void>>(async () => {});

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  }, []);

  const voice = useVoiceChat({
    onTranscript: (text, autoSubmit) => {
      setInput(text);
      if (autoSubmit && text.trim()) {
        void sendMessageRef.current(text.trim());
      }
    },
    onError: showToast,
  });

  const loadSidebarAndCart = useCallback(async () => {
    try {
      const [convs, c] = await Promise.all([api.listConversations(), api.getCart()]);
      setConversations(convs);
      setCart(c);
    } catch {
      // ignore initial errors
    }
  }, []);

  useEffect(() => {
    void loadSidebarAndCart();
  }, [loadSidebarAndCart]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  const selectConversation = async (id: string) => {
    try {
      const detail = await api.getConversation(id);
      setActiveConvId(id);
      const visible: ChatMessage[] = detail.messages
        .filter((m) => (m.role === 'user' || m.role === 'assistant') && m.content)
        .map((m) => ({
          id: m.id,
          role: m.role as 'user' | 'assistant',
          content: m.content || '',
          createdAt: m.created_at,
        }));
      setMessages(visible);
      setPreview(null);
      setSidebarOpen(false);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to load conversation');
    }
  };

  const startNewChat = () => {
    setActiveConvId(null);
    setMessages([]);
    setPreview(null);
    setLastOrder(null);
    setSidebarOpen(false);
  };

  const deleteConv = async (id: string) => {
    try {
      await api.deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConvId === id) startNewChat();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not delete conversation');
    }
  };

  const sendMessage = async (text?: string) => {
    const content = (text ?? input).trim();
    if (!content || sending) return;
    setInput('');
    setSending(true);
    setLastOrder(null);

    const nowIso = new Date().toISOString();
    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: 'user',
      content,
      createdAt: nowIso,
    };
    const botId = `a_${Date.now()}`;
    const botMsg: ChatMessage = {
      id: botId,
      role: 'assistant',
      content: '',
      toolTraces: [],
      createdAt: nowIso,
    };
    setMessages((prev) => [...prev, userMsg, botMsg]);

    const updateBot = (fn: (m: ChatMessage) => ChatMessage) => {
      setMessages((prev) => prev.map((m) => (m.id === botId ? fn(m) : m)));
    };

    try {
      await streamChat(content, activeConvId, (evt) => {
        const { event, data } = evt;
        if (event === 'conversation') {
          const cid = String(data.conversation_id || '');
          setActiveConvId(cid);
          void api.listConversations().then(setConversations).catch(() => {});
        } else if (event === 'tool_call_started') {
          const trace: ToolTraceItem = {
            tool: String(data.tool || ''),
            label: String(data.label || 'Running tool…'),
            status: 'running',
          };
          updateBot((m) => ({ ...m, toolTraces: [...(m.toolTraces || []), trace] }));
        } else if (event === 'tool_call_completed') {
          updateBot((m) => {
            const list = [...(m.toolTraces || [])];
            const idx = list.findIndex((t) => t.tool === data.tool && t.status === 'running');
            if (idx >= 0) {
              list[idx] = {
                ...list[idx],
                status: 'completed',
                summary: String(data.summary || 'Done'),
              };
            }
            return { ...m, toolTraces: list };
          });
        } else if (event === 'tool_call_failed') {
          updateBot((m) => {
            const list = [...(m.toolTraces || [])];
            const idx = list.findIndex((t) => t.tool === data.tool && t.status === 'running');
            if (idx >= 0) {
              list[idx] = {
                ...list[idx],
                status: 'failed',
                error: String(data.error || 'Failed'),
              };
            }
            return { ...m, toolTraces: list };
          });
        } else if (event === 'search_results') {
          const restaurants =
            (data.restaurants as Array<{ matching_dishes?: SearchDishCard[] }>) || [];
          const dishes = restaurants.flatMap((r) => r.matching_dishes || []);
          const af = (data.applied_filters as Record<string, unknown>) || {};
          if (dishes.length > 0) {
            updateBot((m) => ({
              ...m,
              searchCard: {
                city: String(data.city || ''),
                total: Number(data.total || 0),
                dishes,
                allergen_disclaimer: af.allergen_disclaimer
                  ? String(af.allergen_disclaimer)
                  : undefined,
                eta_disclaimer: af.eta_disclaimer ? String(af.eta_disclaimer) : undefined,
                eta_is_estimate: Boolean(af.eta_is_estimate),
              },
            }));
          }
        } else if (event === 'cart_updated') {
          setCart(data as unknown as Cart);
          setPreview(null);
        } else if (event === 'order_preview_created') {
          setPreview(data as unknown as OrderPreview);
          setHighValueChecked(false);
        } else if (event === 'order_placed') {
          const ord = data as unknown as Order;
          setLastOrder(ord);
          setPreview(null);
          void api.getCart().then(setCart).catch(() => {});
        } else if (event === 'assistant_text') {
          const replyText = String(data.text || '');
          updateBot((m) => ({
            ...m,
            content: replyText,
            createdAt: new Date().toISOString(),
          }));
          if (voice.autoSpeak && replyText) {
            voice.speak(replyText, botId);
          }
        } else if (event === 'error') {
          updateBot((m) => ({ ...m, content: String(data.message || 'An error occurred.') }));
        }
      });
    } catch (err) {
      updateBot((m) => ({
        ...m,
        content: err instanceof Error ? err.message : 'Unable to reach server right now.',
      }));
    } finally {
      setSending(false);
    }
  };
  sendMessageRef.current = sendMessage;

  const handleQuickAddDish = async (dishId: string) => {
    setAddingDishId(dishId);
    try {
      const updated = await api.addCartItem(dishId, 1);
      setCart(updated);
      setPreview(null);
      setCartOpen(true);
      showToast(`Added ${dishId} to cart`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not add dish');
    } finally {
      setAddingDishId(null);
    }
  };

  const changeQty = async (itemId: string, newQty: number) => {
    setCartBusy(true);
    try {
      const updated = await api.updateCartItem(itemId, newQty);
      setCart(updated);
      setPreview(null);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update cart');
    } finally {
      setCartBusy(false);
    }
  };

  const handleClearCart = async () => {
    setCartBusy(true);
    try {
      const updated = await api.clearCart();
      setCart(updated);
      setPreview(null);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to clear cart');
    } finally {
      setCartBusy(false);
    }
  };

  const handlePreviewOrder = async () => {
    setCartBusy(true);
    try {
      const p = await api.previewOrder();
      setPreview(p);
      setHighValueChecked(false);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not preview order');
    } finally {
      setCartBusy(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!preview) return;
    if (preview.high_value_requires_reconfirm && !highValueChecked) {
      showToast('Confirm the checkbox for orders above ₹2,000.');
      return;
    }
    setCartBusy(true);
    try {
      const ord = await api.placeOrder(
        preview.confirmation_id,
        preview.high_value_requires_reconfirm ? highValueChecked : false,
      );
      setLastOrder(ord);
      setPreview(null);
      const empty = await api.getCart();
      setCart(empty);
      showToast('Order placed successfully!');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not place order');
    } finally {
      setCartBusy(false);
    }
  };

  const greetingName = firstNameFromEmail(user?.email);

  return (
    <div className="flex h-screen overflow-hidden bg-[#F8F8F8] text-[#1C1C1C]">
      {/* Left Navigation Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 flex w-[240px] flex-col border-r border-[#EBEBEB] bg-white transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#EBEBEB] px-4">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#FC8019] text-white shadow-sm">
              <UtensilsCrossed className="h-4 w-4" />
            </span>
            <span className="text-[17px] font-extrabold tracking-tight text-[#1C1C1C]">
              Twiggy <span className="text-[#FC8019]">Genie</span>
            </span>
          </Link>
          <button
            onClick={() => setSidebarOpen(false)}
            className="text-[#686B78] hover:text-[#1C1C1C] lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-3">
          <button
            onClick={startNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#FC8019] px-3.5 py-2.5 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D]"
          >
            <MessageSquarePlus className="h-4 w-4" />
            New Chat
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-3 scrollbar-thin">
          <p className="mb-1.5 px-2 text-[11px] font-bold uppercase tracking-[0.06em] text-[#93959F]">
            Recent Orders &amp; Chats
          </p>
          {conversations.length === 0 ? (
            <p className="px-2 py-2 text-[12px] text-[#93959F]">No conversations yet.</p>
          ) : (
            <div className="space-y-1">
              {conversations.map((c) => (
                <div
                  key={c.id}
                  onClick={() => void selectConversation(c.id)}
                  className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-[13px] transition ${
                    activeConvId === c.id
                      ? 'bg-[#FFF4EA] font-semibold text-[#C85A00]'
                      : 'text-[#4B4E57] hover:bg-[#F8F8F8] hover:text-[#1C1C1C]'
                  }`}
                >
                  <span className="truncate">{c.title}</span>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      void deleteConv(c.id);
                    }}
                    className="hidden rounded p-0.5 text-[#93959F] hover:text-[#E23744] group-hover:block"
                    title="Delete conversation"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="border-t border-[#EBEBEB] p-3 space-y-1">
          <Link
            to="/orders"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-[#3D4152] transition hover:bg-[#FFF4EA] hover:text-[#C85A00]"
          >
            <ClipboardList className="h-4 w-4 text-[#FC8019]" />
            Orders
          </Link>
          <Link
            to="/profile"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-[#3D4152] transition hover:bg-[#FFF4EA] hover:text-[#C85A00]"
          >
            <UserIcon className="h-4 w-4 text-[#686B78]" />
            <span className="truncate">{greetingName} · Profile</span>
          </Link>
          <button
            onClick={() => {
              logout();
              navigate('/');
            }}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium text-[#686B78] transition hover:bg-[#FEF2F2] hover:text-[#E23744]"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </aside>

      {/* Center Column */}
      <div className="flex min-w-0 flex-1 flex-col bg-[#F8F8F8]">
        {/* Top Bar */}
        <header className="flex h-16 shrink-0 items-center justify-between border-b border-[#EBEBEB] bg-white px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              onClick={() => setSidebarOpen(true)}
              className="text-[#3D4152] hover:text-[#1C1C1C] lg:hidden"
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <Link
              to="/profile"
              className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[#FFD8B5] bg-[#FFF4EA] px-3 py-1.5 text-[13px] font-bold text-[#C85A00] transition hover:bg-[#FFE8D1]"
            >
              <MapPin className="h-3.5 w-3.5 text-[#FC8019]" />
              {user?.profile.city}
            </Link>
            <span className="hidden rounded-full bg-[#EDF8F0] px-2.5 py-1 text-[11.5px] font-bold capitalize text-[#1B8E3E] sm:inline">
              {user?.profile.diet}
            </span>
            {user?.profile.allergens.length ? (
              <span className="hidden truncate rounded-full bg-[#FEF2F2] px-2.5 py-1 text-[11.5px] font-semibold text-[#E23744] md:inline">
                No {user.profile.allergens.map((a) => a.replace('_', ' ')).join(', ')}
              </span>
            ) : null}
            {user?.profile.default_budget ? (
              <span className="hidden text-[12px] font-medium tabular-nums text-[#686B78] lg:inline">
                Budget ₹{user.profile.default_budget}
              </span>
            ) : null}
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => {
                if (voice.autoSpeak) voice.stopSpeaking();
                voice.setAutoSpeak((v) => !v);
              }}
              title={voice.autoSpeak ? 'Auto-speak replies on' : 'Auto-speak replies off'}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12px] font-semibold transition ${
                voice.autoSpeak
                  ? 'border-[#FC8019] bg-[#FFF4EA] text-[#C85A00]'
                  : 'border-[#E2E2E7] bg-white text-[#686B78] hover:border-[#D4D5D9] hover:text-[#1C1C1C]'
              }`}
            >
              {voice.autoSpeak ? (
                <Volume2 className="h-3.5 w-3.5 text-[#FC8019]" />
              ) : (
                <VolumeX className="h-3.5 w-3.5" />
              )}
              <span className="hidden sm:inline">Voice replies</span>
            </button>

            <button
              onClick={() => setCartOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1B8E3E] px-3 py-1.5 text-[12.5px] font-bold text-white xl:hidden"
            >
              <ShoppingBag className="h-3.5 w-3.5" />
              <span className="tabular-nums">{cart?.item_count || 0}</span>
            </button>
          </div>
        </header>

        {/* Chat Stream */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 scrollbar-thin">
          <div className="mx-auto max-w-3xl space-y-5">
            {messages.length === 0 ? (
              <div className="rounded-2xl border border-[#EBEBEB] bg-white p-8 shadow-[0_2px_12px_rgba(28,28,28,0.04)]">
                <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FFF4EA] text-[#FC8019]">
                  <UtensilsCrossed className="h-6 w-6" />
                </div>
                <h1 className="mt-4 text-[24px] font-extrabold tracking-tight text-[#1C1C1C]">
                  Hungry, {greetingName}?
                </h1>

                <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
                  {SUGGESTED_PROMPTS.map((p) => (
                    <button
                      key={p}
                      onClick={() => void sendMessage(p)}
                      className="rounded-xl border border-[#EBEBEB] bg-[#FAFAFA] px-4 py-3 text-left text-[13px] font-medium text-[#1C1C1C] transition hover:border-[#FC8019] hover:bg-[#FFF4EA]"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m) =>
                m.role === 'user' ? (
                  <div key={m.id} className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-[#FFD8B5] bg-[#FFF4EA] px-4 py-2.5">
                      <p className="text-[14px] font-medium leading-relaxed text-[#1C1C1C]">
                        {m.content}
                      </p>
                      <p className="mt-1 text-right text-[10.5px] tabular-nums text-[#C85A00]/80">
                        {formatTime(m.createdAt)}
                      </p>
                    </div>
                  </div>
                ) : (
                  <div
                    key={m.id}
                    className="rounded-2xl border border-[#EBEBEB] bg-white px-5 py-4 shadow-[0_1px_4px_rgba(28,28,28,0.03)]"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex h-5 w-5 items-center justify-center rounded-md bg-[#FC8019] text-white">
                          <UtensilsCrossed className="h-3 w-3" />
                        </span>
                        <span className="text-[12.5px] font-bold text-[#1C1C1C]">
                          Twiggy Genie
                        </span>
                        {m.toolTraces &&
                          m.toolTraces.map((t, i) => (
                            <span
                              key={`${t.tool}_${i}`}
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${
                                t.status === 'failed'
                                  ? 'bg-[#FEF2F2] text-[#E23744]'
                                  : t.status === 'completed'
                                    ? 'bg-[#EDF8F0] text-[#1B8E3E]'
                                    : 'bg-[#FFF4EA] text-[#C85A00]'
                              }`}
                            >
                              {t.status === 'running' && (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              )}
                              {t.status === 'completed' && <Check className="h-3 w-3" />}
                              {t.status === 'failed' && <AlertCircle className="h-3 w-3" />}
                              {t.label}
                            </span>
                          ))}
                      </div>
                      <span className="shrink-0 text-[11px] tabular-nums text-[#93959F]">
                        {formatTime(m.createdAt)}
                      </span>
                    </div>

                    <div className="mt-3">
                      {m.searchCard ? (
                        <>
                          <p className="text-[13.5px] leading-relaxed text-[#3D4152]">
                            Found <strong>{m.searchCard.dishes.length}</strong> matching{' '}
                            {m.searchCard.dishes.length === 1 ? 'dish' : 'dishes'} in{' '}
                            <strong>{m.searchCard.city}</strong> (totals include the ₹30 delivery
                            fee):
                          </p>
                          <DishResultList
                            data={m.searchCard}
                            addingDishId={addingDishId}
                            onAddDish={(id) => void handleQuickAddDish(id)}
                          />
                        </>
                      ) : m.content ? (
                        <>
                          <FormattedMessage content={m.content} />
                          <div className="mt-3 flex items-center justify-end">
                            <button
                              type="button"
                              onClick={() =>
                                voice.speakingId === m.id
                                  ? voice.stopSpeaking()
                                  : voice.speak(m.content, m.id)
                              }
                              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-semibold text-[#686B78] transition hover:bg-[#FFF4EA] hover:text-[#FC8019]"
                            >
                              {voice.speakingId === m.id ? (
                                <Square className="h-3 w-3 fill-current" />
                              ) : (
                                <Volume2 className="h-3.5 w-3.5" />
                              )}
                              {voice.speakingId === m.id ? 'Stop' : 'Listen'}
                            </button>
                          </div>
                        </>
                      ) : (
                        <span className="inline-flex items-center gap-2 text-[13px] text-[#686B78]">
                          <Loader2 className="h-4 w-4 animate-spin text-[#FC8019]" />
                          Checking menu and safety filters…
                        </span>
                      )}
                    </div>
                  </div>
                ),
              )
            )}
          </div>
        </div>

        {/* Composer */}
        <div className="border-t border-[#EBEBEB] bg-white px-4 py-3.5 sm:px-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendMessage();
            }}
            className="mx-auto flex max-w-3xl items-center gap-2 rounded-xl border border-[#D4D5D9] bg-white px-3 py-1.5 shadow-[0_1px_4px_rgba(28,28,28,0.04)] focus-within:border-[#FC8019] focus-within:ring-2 focus-within:ring-[#FC8019]/15"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending || voice.transcribing}
              placeholder={
                voice.listening
                  ? 'Listening… tap stop to transcribe'
                  : voice.transcribing
                    ? 'Transcribing voice…'
                    : 'Type or speak your order (e.g. spicy veg under ₹300)…'
              }
              className="flex-1 bg-transparent px-1 py-1.5 text-[14px] text-[#1C1C1C] placeholder:text-[#93959F] focus:outline-none disabled:opacity-60"
            />
            <button
              type="button"
              onClick={voice.toggleListening}
              disabled={sending || voice.transcribing}
              aria-label={voice.listening ? 'Stop recording' : 'Voice input'}
              title={voice.listening ? 'Stop & transcribe' : 'Speak order'}
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg transition disabled:opacity-40 ${
                voice.listening
                  ? 'bg-[#E23744] text-white animate-pulse'
                  : 'bg-[#FFF4EA] text-[#FC8019] hover:bg-[#FFE4CC]'
              }`}
            >
              {voice.transcribing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : voice.listening ? (
                <Square className="h-3.5 w-3.5 fill-current" />
              ) : (
                <Mic className="h-4 w-4" />
              )}
            </button>
            <button
              type="submit"
              disabled={sending || !input.trim() || voice.transcribing}
              aria-label="Send message"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#FC8019] text-white shadow-sm transition hover:bg-[#E06D0D] disabled:opacity-40"
            >
              {sending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ArrowUp className="h-4 w-4 stroke-[2.5]" />
              )}
            </button>
          </form>
        </div>
      </div>

      {/* Right Cart Panel */}
      <aside
        className={`fixed inset-y-0 right-0 z-30 flex w-[308px] flex-col border-l border-[#EBEBEB] bg-white transition-transform xl:static xl:translate-x-0 ${
          cartOpen ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#EBEBEB] px-5">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-4.5 w-4.5 text-[#1C1C1C]" />
            <h2 className="text-[15px] font-extrabold text-[#1C1C1C]">Your Cart</h2>
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-[#FC8019] px-2 text-[12px] font-bold tabular-nums text-white">
              {cart?.item_count || 0}
            </span>
            <button
              onClick={() => setCartOpen(false)}
              className="text-[#686B78] hover:text-[#1C1C1C] xl:hidden"
              aria-label="Close cart"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="flex flex-1 flex-col overflow-y-auto p-4 scrollbar-thin">
          {lastOrder && (
            <div className="mb-4 rounded-xl border border-[#BFE3C9] bg-[#EDF8F0] p-3.5 text-[12.5px]">
              <div className="flex items-center gap-1.5 font-bold text-[#1B8E3E]">
                <CheckCircle2 className="h-4 w-4" /> Order Placed!
              </div>
              <p className="mt-1 text-[#166534]">
                {lastOrder.restaurant_name} · ₹{lastOrder.total} · {lastOrder.status}
              </p>
              <Link
                to={`/orders/${lastOrder.order_id}`}
                className="mt-2 inline-block font-bold text-[#1B8E3E] underline"
              >
                Track live delivery →
              </Link>
            </div>
          )}

          {!cart || cart.items.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center py-10 text-center">
              <div className="mb-3 flex h-16 w-16 items-center justify-center rounded-2xl bg-[#FFF4EA] text-[#FC8019]">
                <ShoppingBag className="h-8 w-8 stroke-[1.7]" />
              </div>
              <p className="text-[14.5px] font-bold text-[#1C1C1C]">Your cart is empty</p>
              <p className="mt-1 max-w-[190px] text-[12.5px] leading-relaxed text-[#686B78]">
                Good food is always cooking. Tap Add on any dish to begin.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {cart.restaurant && (
                <div className="rounded-xl border border-[#EBEBEB] bg-[#FAFAFA] p-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-[13.5px] font-bold text-[#1C1C1C]">
                      {cart.restaurant.name}
                    </span>
                    <span className="font-mono text-[10.5px] text-[#93959F]">
                      {cart.restaurant.id}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[12px] text-[#686B78]">
                    {cart.restaurant.cuisine} · {cart.restaurant.city}
                  </p>
                  {cart.eta_minutes !== null && (
                    <p className="mt-1.5 inline-flex items-center gap-1 text-[12px] font-semibold tabular-nums text-[#FC8019]">
                      <Clock className="h-3.5 w-3.5" />
                      {cart.eta_minutes} mins
                      {cart.eta_location_source === 'city_centre_estimate' ? ' (est.)' : ''}
                    </p>
                  )}
                </div>
              )}

              <div className="divide-y divide-[#F1F1F3]">
                {cart.items.map((item) => (
                  <div key={item.id} className="py-3 text-[13px]">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-semibold text-[#1C1C1C]">{item.name}</p>
                        <p className="mt-0.5 font-mono text-[11px] text-[#93959F]">
                          {item.dish_id} · ₹{item.unit_price}
                        </p>
                      </div>
                      <span className="font-bold tabular-nums text-[#1C1C1C]">
                        ₹{item.line_total}
                      </span>
                    </div>
                    <div className="mt-2 flex items-center justify-between">
                      <span className="rounded bg-[#EDF8F0] px-1.5 py-0.5 text-[10px] font-bold uppercase text-[#1B8E3E]">
                        {item.veg_type}
                        {item.jain_friendly ? ' · jain' : ''}
                      </span>
                      <div className="inline-flex items-center rounded-lg border border-[#D4E8D9] bg-white">
                        <button
                          disabled={cartBusy}
                          onClick={() => void changeQty(item.id, item.quantity - 1)}
                          className="px-2 py-1 text-[#1B8E3E] hover:bg-[#EDF8F0] disabled:opacity-40"
                          aria-label="Decrease quantity"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <span className="min-w-[26px] text-center text-[12.5px] font-bold tabular-nums text-[#1B8E3E]">
                          {item.quantity}
                        </span>
                        <button
                          disabled={cartBusy}
                          onClick={() => void changeQty(item.id, item.quantity + 1)}
                          className="px-2 py-1 text-[#1B8E3E] hover:bg-[#EDF8F0] disabled:opacity-40"
                          aria-label="Increase quantity"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-1.5 border-t border-[#EBEBEB] pt-3 text-[13px]">
                <div className="flex justify-between text-[#686B78]">
                  <span>Item total</span>
                  <span className="tabular-nums">₹{cart.subtotal}</span>
                </div>
                <div className="flex justify-between text-[#686B78]">
                  <span>Delivery fee</span>
                  <span className="tabular-nums">₹{cart.delivery_fee}</span>
                </div>
                <div className="flex justify-between border-t border-[#EBEBEB] pt-2 text-[15px] font-extrabold text-[#1C1C1C]">
                  <span>To Pay</span>
                  <span className="tabular-nums">₹{cart.total}</span>
                </div>
              </div>

              {preview ? (
                <div className="space-y-2.5 rounded-xl border border-[#FFD8B5] bg-[#FFF4EA] p-3.5 text-[12.5px]">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-[#C85A00]">Order Preview Ready</span>
                    <span className="font-semibold tabular-nums text-[#1C1C1C]">
                      {preview.eta_minutes} min
                    </span>
                  </div>
                  <p className="break-all font-mono text-[10px] text-[#7C3A0B]/70">
                    ID: {preview.confirmation_id}
                  </p>
                  {preview.budget_warning && (
                    <p className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-2 text-[12px] text-[#E23744]">
                      {preview.budget_warning}
                    </p>
                  )}
                  {preview.high_value_requires_reconfirm && (
                    <label className="flex items-start gap-2 text-[#1C1C1C]">
                      <input
                        type="checkbox"
                        checked={highValueChecked}
                        onChange={(e) => setHighValueChecked(e.target.checked)}
                        className="mt-0.5 accent-[#E23744]"
                      />
                      <span>I confirm placing this order above ₹2,000.</span>
                    </label>
                  )}
                  <button
                    disabled={cartBusy}
                    onClick={() => void handlePlaceOrder()}
                    className="w-full rounded-xl bg-[#1B8E3E] py-2.5 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#167433] disabled:opacity-50"
                  >
                    Confirm &amp; Pay ₹{preview.total}
                  </button>
                </div>
              ) : (
                <div className="flex gap-2">
                  <button
                    disabled={cartBusy}
                    onClick={() => void handleClearCart()}
                    className="rounded-xl border border-[#E2E2E7] px-3.5 py-2.5 text-[12.5px] font-semibold text-[#686B78] transition hover:bg-[#FEF2F2] hover:text-[#E23744]"
                  >
                    Clear
                  </button>
                  <button
                    disabled={cartBusy || !cart.is_valid}
                    onClick={() => void handlePreviewOrder()}
                    className="flex-1 rounded-xl bg-[#FC8019] py-2.5 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D] disabled:opacity-45"
                  >
                    Preview Order
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="mt-auto pt-4">
            <div className="flex items-start gap-2.5 rounded-xl border border-[#E2EFE6] bg-[#F5FBF7] p-3">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#1B8E3E]" />
              <p className="text-[11.5px] leading-relaxed text-[#3D4152]">
                Safe ordering — diet and declared allergens are checked before every order.
              </p>
            </div>
          </div>
        </div>
      </aside>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-xl bg-[#1C1C1C] px-4 py-2.5 text-[13px] font-semibold text-white shadow-lg">
          {toast}
        </div>
      )}
    </div>
  );
}

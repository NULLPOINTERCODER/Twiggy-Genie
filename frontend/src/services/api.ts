import type {
  Cart,
  ConversationSummary,
  DietType,
  Order,
  OrderPreview,
  User,
  UserProfile,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || '';
const TOKEN_KEY = 'twiggy_genie_token';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function wakeServer(): void {
  if (!API_BASE) return;
  fetch(`${API_BASE}/health`, { method: 'GET' }).catch(() => {
    // Best-effort wake-up ping for Render free-tier cold starts.
  });
}

const RETRY_DELAYS_MS = [3000, 6000];

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response | null = null;
  for (let attempt = 0; attempt <= RETRY_DELAYS_MS.length; attempt++) {
    try {
      res = await fetch(`${API_BASE}${path}`, { ...init, headers });
      break;
    } catch (err) {
      const isNetworkError = err instanceof TypeError;
      if (!isNetworkError || attempt === RETRY_DELAYS_MS.length) {
        throw new Error(
          'Unable to reach the server. It may be waking up from sleep—please wait a few seconds and try again.',
        );
      }
      await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS_MS[attempt]));
    }
  }

  if (!res) {
    throw new Error('Unable to reach the server. Please try again.');
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') message = body.detail;
      else if (body.detail?.message) message = body.detail.message;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  signup: (payload: {
    email: string;
    password: string;
    city: string;
    diet: DietType;
    allergens: string[];
    default_budget?: number | null;
    address?: string | null;
  }) =>
    apiFetch<{ access_token: string; user: User }>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  login: (email: string, password: string) =>
    apiFetch<{ access_token: string; user: User }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  me: () => apiFetch<User>('/api/auth/me'),

  updateProfile: (payload: Partial<UserProfile> & { clear_budget?: boolean }) =>
    apiFetch<UserProfile>('/api/auth/profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  getCart: () => apiFetch<Cart>('/api/cart'),

  addCartItem: (dish_id: string, quantity = 1) =>
    apiFetch<Cart>('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ dish_id, quantity }),
    }),

  updateCartItem: (itemId: string, quantity: number) =>
    apiFetch<Cart>(`/api/cart/items/${itemId}`, {
      method: 'PUT',
      body: JSON.stringify({ quantity }),
    }),

  clearCart: () => apiFetch<Cart>('/api/cart', { method: 'DELETE' }),

  previewOrder: (explicit_budget?: number) =>
    apiFetch<OrderPreview>('/api/orders/preview', {
      method: 'POST',
      body: JSON.stringify(explicit_budget ? { explicit_budget } : {}),
    }),

  placeOrder: (confirmation_id: string, confirm_high_value = false) =>
    apiFetch<Order>('/api/orders', {
      method: 'POST',
      body: JSON.stringify({ confirmation_id, confirm_high_value }),
    }),

  listOrders: () => apiFetch<Order[]>('/api/orders'),

  getOrder: (orderId: string) => apiFetch<Order>(`/api/orders/${orderId}`),

  cancelOrder: (orderId: string, reason?: string) =>
    apiFetch<Order>(`/api/orders/${orderId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  listConversations: () => apiFetch<ConversationSummary[]>('/api/conversations'),

  getConversation: (conversationId: string) =>
    apiFetch<{
      id: string;
      title: string;
      messages: Array<{ id: string; role: string; content: string | null; created_at: string }>;
    }>(`/api/conversations/${conversationId}`),

  deleteConversation: (conversationId: string) =>
    apiFetch<void>(`/api/conversations/${conversationId}`, { method: 'DELETE' }),

  transcribeAudio: async (blob: Blob): Promise<string> => {
    const token = getToken();
    const form = new FormData();
    form.append('file', blob, 'voice.webm');
    const res = await fetch(`${API_BASE}/api/voice/transcribe`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    if (!res.ok) {
      let msg = `Transcription failed (${res.status})`;
      try {
        const body = await res.json();
        if (typeof body.detail === 'string') msg = body.detail;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const data = (await res.json()) as { text: string };
    return data.text || '';
  },
};

export interface SSEEvent {
  event: string;
  data: Record<string, unknown>;
}

export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (evt: SSEEvent) => void,
): Promise<void> {
  const token = getToken();
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      message,
      conversation_id: conversationId || undefined,
    }),
  });

  if (!res.ok || !res.body) {
    throw new Error(`Chat stream failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const chunks = buffer.split('\n\n');
    buffer = chunks.pop() || '';
    for (const chunk of chunks) {
      const lines = chunk.split('\n');
      let event = 'message';
      let dataStr = '';
      for (const line of lines) {
        if (line.startsWith('event:')) event = line.slice(6).trim();
        else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
      }
      if (!dataStr) continue;
      try {
        onEvent({ event, data: JSON.parse(dataStr) });
      } catch {
        // ignore malformed chunk
      }
    }
  }
}

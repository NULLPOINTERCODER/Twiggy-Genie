import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Clock, RefreshCw, XCircle } from 'lucide-react';
import { api } from '../services/api';
import type { Order } from '../types';

const STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const;

function statusBadgeClass(status: string): string {
  if (status === 'CANCELLED') return 'border-[#FECACA] bg-[#FEF2F2] text-[#E23744]';
  if (status === 'DELIVERED') return 'border-[#BFE3C9] bg-[#EDF8F0] text-[#1B8E3E]';
  return 'border-[#FFD8B5] bg-[#FFF4EA] text-[#C85A00]';
}

export function OrdersPage() {
  const { orderId } = useParams();
  const [orders, setOrders] = useState<Order[]>([]);
  const [selected, setSelected] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      if (orderId) {
        const o = await api.getOrder(orderId);
        setSelected(o);
      } else {
        const list = await api.listOrders();
        setOrders(list);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load orders');
    } finally {
      setLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [load]);

  const handleCancel = async (id: string) => {
    try {
      await api.cancelOrder(id, 'Cancelled by user');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not cancel order');
    }
  };

  if (orderId && selected) {
    const activeIdx = STEPS.indexOf(selected.status as (typeof STEPS)[number]);
    const cancelled = selected.status === 'CANCELLED';

    return (
      <div className="min-h-screen bg-[#F8F8F8] text-[#1C1C1C]">
        <header className="border-b border-[#EBEBEB] bg-white">
          <div className="mx-auto flex h-16 max-w-3xl items-center justify-between px-6">
            <Link
              to="/orders"
              className="inline-flex items-center gap-1.5 text-[13.5px] font-semibold text-[#3D4152] hover:text-[#FC8019]"
            >
              <ArrowLeft className="h-4 w-4" />
              All Orders
            </Link>
            <button
              onClick={() => void load()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E2E7] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#3D4152] hover:border-[#FC8019] hover:text-[#FC8019]"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </header>

        <main className="mx-auto max-w-3xl px-6 py-10">
          <div className="overflow-hidden rounded-2xl border border-[#EBEBEB] bg-white shadow-[0_2px_12px_rgba(28,28,28,0.04)] divide-y divide-[#F1F1F3]">
            <div className="flex flex-wrap items-start justify-between gap-4 p-6">
              <div>
                <h1 className="text-[22px] font-extrabold tracking-tight">
                  {selected.restaurant_name}
                </h1>
                <p className="mt-1 font-mono text-[12px] text-[#686B78]">
                  #{selected.order_id.slice(0, 8)} · ETA {selected.eta_minutes} min
                  {selected.eta_location_source === 'city_centre_estimate' ? ' (est.)' : ''}
                </p>
              </div>
              <span
                className={`rounded-full border px-3 py-1 text-[11.5px] font-bold ${statusBadgeClass(selected.status)}`}
              >
                {selected.status.replace(/_/g, ' ')}
              </span>
            </div>

            <div className="p-6">
              {cancelled ? (
                <div className="flex items-center gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-4 text-[13px] font-semibold text-[#E23744]">
                  <XCircle className="h-5 w-5 shrink-0" />
                  This order was cancelled and will not progress further.
                </div>
              ) : (
                <div className="grid grid-cols-5 gap-2">
                  {STEPS.map((s, idx) => {
                    const done = idx <= activeIdx;
                    return (
                      <div key={s} className="text-center">
                        <div
                          className={`mx-auto mb-2 flex h-9 w-9 items-center justify-center rounded-full ${
                            done
                              ? selected.status === 'DELIVERED'
                                ? 'bg-[#1B8E3E] text-white'
                                : 'bg-[#FC8019] text-white'
                              : 'bg-[#F1F1F3] text-[#93959F]'
                          }`}
                        >
                          {done ? (
                            <CheckCircle2 className="h-4 w-4" />
                          ) : (
                            <Clock className="h-4 w-4" />
                          )}
                        </div>
                        <p
                          className={`text-[10.5px] font-semibold ${
                            done ? 'text-[#1C1C1C]' : 'text-[#93959F]'
                          }`}
                        >
                          {s.replace(/_/g, ' ')}
                        </p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="space-y-2 p-6 text-[13.5px]">
              {selected.items.map((item) => (
                <div key={item.id} className="flex justify-between">
                  <span className="text-[#1C1C1C]">
                    {item.name} <span className="text-[#686B78]">× {item.quantity}</span>
                  </span>
                  <span className="tabular-nums font-semibold">₹{item.line_total}</span>
                </div>
              ))}
              <div className="flex justify-between border-t border-[#F1F1F3] pt-2 text-[#686B78]">
                <span>Delivery fee</span>
                <span className="tabular-nums">₹{selected.delivery_fee}</span>
              </div>
              <div className="flex justify-between border-t border-[#EBEBEB] pt-2 text-[15px] font-extrabold">
                <span>Total Paid</span>
                <span className="tabular-nums">₹{selected.total}</span>
              </div>
            </div>

            {['PLACED', 'ACCEPTED'].includes(selected.status) && (
              <div className="bg-[#FAFAFA] px-6 py-4">
                <button
                  onClick={() => void handleCancel(selected.order_id)}
                  className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-2 text-[13px] font-bold text-[#E23744] hover:bg-[#FEE2E2]"
                >
                  Cancel Order
                </button>
              </div>
            )}

            <div className="p-6">
              <h2 className="text-[12px] font-bold uppercase tracking-[0.06em] text-[#93959F]">
                Status History
              </h2>
              <div className="mt-3 divide-y divide-[#F1F1F3] text-[12.5px]">
                {selected.status_history.map((h, i) => (
                  <div key={i} className="flex justify-between gap-4 py-2.5">
                    <span className="text-[#3D4152]">
                      <span className="font-bold text-[#1C1C1C]">{h.to_status}</span>
                      {h.note ? <span className="text-[#686B78]"> — {h.note}</span> : ''}
                    </span>
                    <span className="shrink-0 font-mono text-[11px] tabular-nums text-[#93959F]">
                      {new Date(h.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F8F8F8] text-[#1C1C1C]">
      <header className="border-b border-[#EBEBEB] bg-white">
        <div className="mx-auto flex h-16 max-w-3xl items-center justify-between px-6">
          <Link
            to="/chat"
            className="inline-flex items-center gap-1.5 text-[13.5px] font-semibold text-[#3D4152] hover:text-[#FC8019]"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Genie
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-6 py-10">
        <div className="mb-6">
          <h1 className="text-[24px] font-extrabold tracking-tight">Order History</h1>
          <p className="mt-1 text-[13.5px] text-[#686B78]">
            Track live delivery status or review past orders.
          </p>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] font-semibold text-[#E23744]">
            {error}
          </div>
        )}

        {loading ? (
          <p className="text-[13.5px] text-[#686B78]">Loading orders…</p>
        ) : orders.length === 0 ? (
          <div className="rounded-2xl border border-[#EBEBEB] bg-white px-6 py-12 text-center text-[14px] text-[#686B78]">
            No orders yet. Chat with Genie to place your first order!
          </div>
        ) : (
          <div className="space-y-3">
            {orders.map((o) => (
              <Link
                key={o.order_id}
                to={`/orders/${o.order_id}`}
                className="flex items-center justify-between gap-4 rounded-2xl border border-[#EBEBEB] bg-white px-5 py-4 shadow-[0_1px_4px_rgba(28,28,28,0.03)] transition hover:border-[#FC8019]"
              >
                <div className="min-w-0">
                  <p className="text-[15px] font-bold text-[#1C1C1C]">{o.restaurant_name}</p>
                  <p className="mt-0.5 truncate text-[13px] text-[#686B78]">
                    {o.items.map((i) => `${i.name} ×${i.quantity}`).join(', ')}
                  </p>
                  <p className="mt-1 font-mono text-[11px] tabular-nums text-[#93959F]">
                    {new Date(o.created_at).toLocaleString()}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-[15px] font-extrabold tabular-nums text-[#1C1C1C]">
                    ₹{o.total}
                  </p>
                  <span
                    className={`mt-1.5 inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadgeClass(o.status)}`}
                  >
                    {o.status.replace(/_/g, ' ')}
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

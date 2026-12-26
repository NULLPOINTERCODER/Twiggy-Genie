import { Link } from 'react-router-dom';
import { ArrowRight, Clock, Flame, ShieldCheck, UtensilsCrossed } from 'lucide-react';

const SAMPLE_ITEMS = [
  {
    id: 'D2707',
    restaurant: 'Urban Junction 109',
    cuisine: 'Street Food',
    name: 'Pani Puri (Regular)',
    spice: 3,
    eta: '22 min',
    price: 92,
    total: 122,
    allergens: 'gluten',
  },
  {
    id: 'D2724',
    restaurant: 'Urban Junction 109',
    cuisine: 'Street Food',
    name: 'Pav Bhaji (Regular)',
    spice: 3,
    eta: '28 min',
    price: 92,
    total: 122,
    allergens: 'gluten, dairy',
  },
  {
    id: 'D2710',
    restaurant: 'Urban Junction 109',
    cuisine: 'Street Food',
    name: 'Pav Bhaji (Special)',
    spice: 3,
    eta: '28 min',
    price: 138,
    total: 168,
    allergens: 'gluten, dairy',
  },
  {
    id: 'D2425',
    restaurant: 'Dosa Junction 97',
    cuisine: 'North Indian',
    name: 'Paneer Butter Masala (Regular)',
    spice: 3,
    eta: '29 min',
    price: 228,
    total: 258,
    allergens: 'dairy',
  },
];

export function LandingPage() {
  return (
    <div className="min-h-screen bg-[#F8F8F8] text-[#1C1C1C]">
      {/* Header */}
      <header className="sticky top-0 z-20 border-b border-[#EBEBEB] bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#FC8019] text-white shadow-sm">
              <UtensilsCrossed className="h-5 w-5" />
            </span>
            <span className="text-[19px] font-extrabold tracking-tight text-[#1C1C1C]">
              Twiggy <span className="text-[#FC8019]">Genie</span>
            </span>
          </Link>

          <div className="flex items-center gap-2.5">
            <Link
              to="/login"
              className="rounded-lg px-4 py-2 text-[14px] font-semibold text-[#3D4152] transition hover:bg-[#F4F4F5] hover:text-[#1C1C1C]"
            >
              Sign in
            </Link>
            <Link
              to="/signup"
              className="rounded-lg bg-[#FC8019] px-4 py-2 text-[14px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D]"
            >
              Sign up
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <main className="mx-auto max-w-6xl px-6 py-14 lg:py-20">
        <div className="grid items-start gap-12 lg:grid-cols-12">
          <div className="lg:col-span-6">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#FFD8B5] bg-[#FFF4EA] px-3 py-1 text-[12px] font-semibold text-[#C85A00]">
              Delivering across 6 Indian cities
            </span>

            <h1 className="mt-5 text-[40px] font-extrabold leading-[1.1] tracking-[-0.03em] text-[#1C1C1C] sm:text-[48px]">
              Order great food, matched to your{' '}
              <span className="text-[#FC8019]">diet</span> &amp;{' '}
              <span className="text-[#E23744]">budget.</span>
            </h1>

            <p className="mt-5 max-w-lg text-[16px] leading-[1.6] text-[#686B78]">
              Type or speak what you&apos;re craving. Twiggy Genie checks vegetarian, Jain, and
              allergen rules, includes the ₹30 delivery fee, and asks for confirmation before
              placing any order.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                to="/signup"
                className="inline-flex items-center gap-2 rounded-xl bg-[#FC8019] px-6 py-3 text-[15px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D]"
              >
                Order now
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center rounded-xl border border-[#D4D5D9] bg-white px-6 py-3 text-[15px] font-semibold text-[#1C1C1C] transition hover:border-[#1C1C1C]"
              >
                I have an account
              </Link>
            </div>

            <dl className="mt-12 grid grid-cols-3 gap-6 border-t border-[#E5E5E5] pt-6">
              <div>
                <dt className="text-[12px] font-medium text-[#686B78]">Restaurants</dt>
                <dd className="mt-1 text-[24px] font-extrabold tabular-nums text-[#1C1C1C]">
                  120
                </dd>
              </div>
              <div>
                <dt className="text-[12px] font-medium text-[#686B78]">Live Dishes</dt>
                <dd className="mt-1 text-[24px] font-extrabold tabular-nums text-[#1C1C1C]">
                  3,000
                </dd>
              </div>
              <div>
                <dt className="text-[12px] font-medium text-[#686B78]">Cities</dt>
                <dd className="mt-1 text-[24px] font-extrabold tabular-nums text-[#1C1C1C]">
                  6
                </dd>
              </div>
            </dl>
          </div>

          {/* Live Menu Preview Card */}
          <div className="lg:col-span-6">
            <div className="overflow-hidden rounded-2xl border border-[#EBEBEB] bg-white shadow-[0_4px_20px_rgba(28,28,28,0.06)]">
              <div className="border-b border-[#EBEBEB] bg-[#FFF4EA] px-5 py-4">
                <p className="text-[11px] font-bold uppercase tracking-[0.06em] text-[#C85A00]">
                  Bengaluru · Veg · No peanut · Under ₹300
                </p>
                <p className="mt-1 text-[14px] font-semibold text-[#1C1C1C]">
                  “Order something spicy under ₹300 that arrives in 30 minutes, no peanuts.”
                </p>
              </div>

              <div className="divide-y divide-[#F1F1F3]">
                {SAMPLE_ITEMS.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-4 px-5 py-3.5"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border-[1.5px] border-[#1B8E3E]">
                          <span className="h-2 w-2 rounded-full bg-[#1B8E3E]" />
                        </span>
                        <span className="truncate text-[14px] font-semibold text-[#1C1C1C]">
                          {item.name}
                        </span>
                      </div>
                      <p className="mt-1 flex flex-wrap items-center gap-x-2.5 pl-6 text-[12px] text-[#686B78]">
                        <span>{item.restaurant}</span>
                        <span className="inline-flex items-center gap-0.5 font-medium text-[#E23744]">
                          <Flame className="h-3 w-3" /> {item.spice}/5
                        </span>
                        <span className="inline-flex items-center gap-0.5 tabular-nums">
                          <Clock className="h-3 w-3 text-[#FC8019]" /> {item.eta} est.
                        </span>
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <span className="text-[15px] font-bold tabular-nums text-[#1C1C1C]">
                        ₹{item.total}
                      </span>
                      <span className="rounded-lg border border-[#D4E8D9] bg-[#EDF8F0] px-3 py-1 text-[12px] font-bold uppercase text-[#1B8E3E]">
                        Add
                      </span>
                    </div>
                  </div>
                ))}
              </div>

              <div className="border-t border-[#EBEBEB] bg-[#FAFAFA] px-5 py-3 text-[11.5px] text-[#686B78]">
                Includes ₹30 delivery fee. Allergen checks are based on dataset declarations only.
              </div>
            </div>
          </div>
        </div>

        {/* Highlights */}
        <div className="mt-16 grid gap-5 sm:grid-cols-3">
          <div className="rounded-2xl border border-[#EBEBEB] bg-white p-6">
            <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#EDF8F0] text-[#1B8E3E]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <h2 className="text-[15px] font-bold text-[#1C1C1C]">Allergen &amp; Diet Safety</h2>
            <p className="mt-1.5 text-[13.5px] leading-relaxed text-[#686B78]">
              Strict veg, Jain, eggetarian, and 7-allergen checks enforced in backend code on every
              recommendation and cart addition.
            </p>
          </div>

          <div className="rounded-2xl border border-[#EBEBEB] bg-white p-6">
            <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#FFF4EA] text-[#FC8019]">
              <Clock className="h-5 w-5" />
            </div>
            <h2 className="text-[15px] font-bold text-[#1C1C1C]">Honest ETA &amp; Totals</h2>
            <p className="mt-1.5 text-[13.5px] leading-relaxed text-[#686B78]">
              Haversine travel time plus prep minutes, and transparent pricing with the ₹30 delivery
              fee always factored into your budget.
            </p>
          </div>

          <div className="rounded-2xl border border-[#EBEBEB] bg-white p-6">
            <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#FEF2F2] text-[#E23744]">
              <Flame className="h-5 w-5" />
            </div>
            <h2 className="text-[15px] font-bold text-[#1C1C1C]">Voice &amp; Confirm-First</h2>
            <p className="mt-1.5 text-[13.5px] leading-relaxed text-[#686B78]">
              Speak orders with Groq Whisper, review a live order preview, and confirm before
              anything is charged or placed.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}

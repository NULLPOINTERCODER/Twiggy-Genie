import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { UtensilsCrossed } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { wakeServer } from '../services/api';
import { CANONICAL_ALLERGENS, SUPPORTED_CITIES, type DietType } from '../types';

export function SignupPage() {
  const { signup } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [city, setCity] = useState<string>('Bengaluru');
  const [diet, setDiet] = useState<DietType>('veg');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState('500');
  const [address, setAddress] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    wakeServer();
  }, []);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await signup({
        email,
        password,
        city,
        diet,
        allergens,
        default_budget: budget ? Number(budget) : null,
        address: address || null,
      });
      navigate('/chat');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create account');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#F8F8F8]">
      <header className="border-b border-[#EBEBEB] bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#FC8019] text-white">
              <UtensilsCrossed className="h-4 w-4" />
            </span>
            <span className="text-[18px] font-extrabold tracking-tight text-[#1C1C1C]">
              Twiggy <span className="text-[#FC8019]">Genie</span>
            </span>
          </Link>
          <Link
            to="/login"
            className="text-[13.5px] font-semibold text-[#3D4152] hover:text-[#1C1C1C]"
          >
            Sign in
          </Link>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-[540px] rounded-2xl border border-[#EBEBEB] bg-white p-8 shadow-[0_4px_20px_rgba(28,28,28,0.05)]">
          <h1 className="text-[22px] font-extrabold tracking-tight text-[#1C1C1C]">
            Create your account
          </h1>
          <p className="mt-1 text-[13.5px] text-[#686B78]">
            Set your city, diet, and allergens once—Genie enforces them on every order.
          </p>

          {error && (
            <div className="mt-4 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[13px] font-medium text-[#E23744]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                  Email address
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none focus:ring-2 focus:ring-[#FC8019]/20"
                  placeholder="name@example.com"
                />
              </div>
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">Password</label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none focus:ring-2 focus:ring-[#FC8019]/20"
                  placeholder="Min 8 characters"
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">City</label>
                <select
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] bg-white px-3 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none"
                >
                  {SUPPORTED_CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">Diet</label>
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as DietType)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] bg-white px-3 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none"
                >
                  <option value="veg">Vegetarian</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-veg</option>
                </select>
              </div>
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                  Budget (₹)
                </label>
                <input
                  type="number"
                  min={50}
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3 py-2.5 text-[14px] tabular-nums focus:border-[#FC8019] focus:outline-none"
                />
              </div>
            </div>

            <div>
              <span className="block text-[13px] font-semibold text-[#1C1C1C]">
                Allergens to exclude
              </span>
              <p className="mt-0.5 text-[12px] text-[#686B78]">
                Select any allergens listed in the dataset to block automatically.
              </p>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {CANONICAL_ALLERGENS.map((a) => {
                  const active = allergens.includes(a);
                  return (
                    <button
                      type="button"
                      key={a}
                      onClick={() => toggleAllergen(a)}
                      className={`rounded-full border px-3 py-1.5 text-[12.5px] font-semibold capitalize transition ${
                        active
                          ? 'border-[#E23744] bg-[#FEF2F2] text-[#E23744]'
                          : 'border-[#D4D5D9] bg-white text-[#686B78] hover:border-[#93959F] hover:text-[#1C1C1C]'
                      }`}
                    >
                      {a.replace('_', ' ')}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                Delivery address <span className="font-normal text-[#93959F]">(optional)</span>
              </label>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none focus:ring-2 focus:ring-[#FC8019]/20"
                placeholder="Street, area, landmark"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-[#FC8019] py-2.5 text-[14.5px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D] disabled:opacity-60"
            >
              {submitting ? 'Creating account…' : 'Create account'}
            </button>
          </form>

          <p className="mt-6 border-t border-[#F1F1F3] pt-4 text-center text-[13px] text-[#686B78]">
            Already have an account?{' '}
            <Link to="/login" className="font-semibold text-[#E23744] hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}

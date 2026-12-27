import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { UtensilsCrossed } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { wakeServer } from '../services/api';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    wakeServer();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      navigate('/chat');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in');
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
            to="/signup"
            className="text-[13.5px] font-semibold text-[#FC8019] hover:text-[#E06D0D]"
          >
            Create account
          </Link>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="w-full max-w-[400px] rounded-2xl border border-[#EBEBEB] bg-white p-8 shadow-[0_4px_20px_rgba(28,28,28,0.05)]">
          <h1 className="text-[22px] font-extrabold tracking-tight text-[#1C1C1C]">
            Welcome back
          </h1>
          <p className="mt-1 text-[13.5px] text-[#686B78]">
            Sign in to order food and track live deliveries.
          </p>

          {error && (
            <div className="mt-4 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[13px] font-medium text-[#E23744]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label
                htmlFor="email"
                className="block text-[13px] font-semibold text-[#1C1C1C]"
              >
                Email address
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] bg-white px-3.5 py-2.5 text-[14px] text-[#1C1C1C] placeholder:text-[#93959F] focus:border-[#FC8019] focus:outline-none focus:ring-2 focus:ring-[#FC8019]/20"
                placeholder="name@example.com"
              />
            </div>

            <div>
              <label
                htmlFor="password"
                className="block text-[13px] font-semibold text-[#1C1C1C]"
              >
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] bg-white px-3.5 py-2.5 text-[14px] text-[#1C1C1C] placeholder:text-[#93959F] focus:border-[#FC8019] focus:outline-none focus:ring-2 focus:ring-[#FC8019]/20"
                placeholder="Enter password"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-[#FC8019] py-2.5 text-[14.5px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D] disabled:opacity-60"
            >
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <p className="mt-6 border-t border-[#F1F1F3] pt-4 text-center text-[13px] text-[#686B78]">
            New to Twiggy Genie?{' '}
            <Link to="/signup" className="font-semibold text-[#E23744] hover:underline">
              Create an account
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}

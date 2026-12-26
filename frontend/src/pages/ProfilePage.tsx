import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Save } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { api } from '../services/api';
import { CANONICAL_ALLERGENS, SUPPORTED_CITIES, type DietType } from '../types';

export function ProfilePage() {
  const { user, refreshUser } = useAuth();
  const profile = user?.profile;

  const [city, setCity] = useState(profile?.city || 'Bengaluru');
  const [diet, setDiet] = useState<DietType>(profile?.diet || 'veg');
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens || []);
  const [budget, setBudget] = useState(
    profile?.default_budget ? String(profile.default_budget) : '',
  );
  const [address, setAddress] = useState(profile?.address || '');
  const [lat, setLat] = useState(profile?.latitude != null ? String(profile.latitude) : '');
  const [lng, setLng] = useState(profile?.longitude != null ? String(profile.longitude) : '');
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      await api.updateProfile({
        city,
        diet,
        allergens,
        default_budget: budget ? Number(budget) : null,
        clear_budget: !budget,
        address: address || null,
        latitude: lat ? Number(lat) : undefined,
        longitude: lng ? Number(lng) : undefined,
      });
      await refreshUser();
      setMessage('Profile updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save profile');
    } finally {
      setSaving(false);
    }
  };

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
          <span className="text-[12.5px] text-[#686B78]">{user?.email}</span>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-6 py-10">
        <div className="mb-6">
          <h1 className="text-[24px] font-extrabold tracking-tight">Profile Settings</h1>
          <p className="mt-1 text-[13.5px] text-[#686B78]">
            Changes apply immediately to restaurant search, cart validation, and ETA calculation.
          </p>
        </div>

        <form
          onSubmit={handleSave}
          className="overflow-hidden rounded-2xl border border-[#EBEBEB] bg-white shadow-[0_2px_12px_rgba(28,28,28,0.04)] divide-y divide-[#F1F1F3]"
        >
          {(message || error) && (
            <div className="px-6 py-3.5">
              {message && (
                <p className="rounded-lg bg-[#EDF8F0] px-3 py-2 text-[13px] font-semibold text-[#1B8E3E]">
                  {message}
                </p>
              )}
              {error && (
                <p className="rounded-lg bg-[#FEF2F2] px-3 py-2 text-[13px] font-semibold text-[#E23744]">
                  {error}
                </p>
              )}
            </div>
          )}

          <div className="grid gap-4 p-6 sm:grid-cols-3">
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
                Default budget (₹)
              </label>
              <input
                type="number"
                min={1}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3 py-2.5 text-[14px] tabular-nums focus:border-[#FC8019] focus:outline-none"
              />
            </div>
          </div>

          <div className="p-6">
            <span className="block text-[13px] font-semibold text-[#1C1C1C]">
              Allergen exclusions
            </span>
            <p className="mt-0.5 text-[12px] text-[#686B78]">
              Dishes declaring any selected allergen are blocked strictly by the backend.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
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

          <div className="space-y-4 p-6">
            <div>
              <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                Delivery address
              </label>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] focus:border-[#FC8019] focus:outline-none"
                placeholder="Street, area, landmark"
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                  Latitude <span className="font-normal text-[#93959F]">(optional)</span>
                </label>
                <input
                  type="number"
                  step="any"
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] font-mono focus:border-[#FC8019] focus:outline-none"
                  placeholder="12.9716"
                />
              </div>
              <div>
                <label className="block text-[13px] font-semibold text-[#1C1C1C]">
                  Longitude <span className="font-normal text-[#93959F]">(optional)</span>
                </label>
                <input
                  type="number"
                  step="any"
                  value={lng}
                  onChange={(e) => setLng(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[#D4D5D9] px-3.5 py-2.5 text-[14px] font-mono focus:border-[#FC8019] focus:outline-none"
                  placeholder="77.5946"
                />
              </div>
            </div>
            <p className="text-[12px] text-[#686B78]">
              Without coordinates, ETA is estimated from city-centre coordinates at 25 km/h.
            </p>
          </div>

          <div className="flex items-center justify-end bg-[#FAFAFA] px-6 py-4">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-[#FC8019] px-5 py-2.5 text-[13.5px] font-bold text-white shadow-sm transition hover:bg-[#E06D0D] disabled:opacity-60"
            >
              <Save className="h-4 w-4" />
              {saving ? 'Saving…' : 'Save Profile'}
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}

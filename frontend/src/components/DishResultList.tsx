import { Clock, Flame, Loader2, ShieldAlert } from 'lucide-react';
import type { SearchDishCard, SearchResultsCard } from '../types';

interface DishResultListProps {
  data: SearchResultsCard;
  addingDishId: string | null;
  onAddDish: (dishId: string) => void;
}

function VegMark({ vegType }: { vegType: string }) {
  const isVeg = vegType === 'veg';
  const isEgg = vegType === 'egg';
  const borderColor = isVeg
    ? 'border-[#1B8E3E]'
    : isEgg
      ? 'border-[#D97706]'
      : 'border-[#E23744]';
  const dotColor = isVeg ? 'bg-[#1B8E3E]' : isEgg ? 'bg-[#D97706]' : 'bg-[#E23744]';

  return (
    <span
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border-[1.5px] bg-white ${borderColor}`}
      title={vegType}
      aria-label={vegType}
    >
      <span className={`h-2 w-2 rounded-full ${dotColor}`} />
    </span>
  );
}

export function DishResultList({ data, addingDishId, onAddDish }: DishResultListProps) {
  if (!data.dishes.length) return null;

  return (
    <div className="mt-3 space-y-2.5">
      <div className="overflow-hidden rounded-xl border border-[#EBEBEB] bg-white divide-y divide-[#F1F1F3]">
        {data.dishes.map((dish: SearchDishCard) => {
          const isAdding = addingDishId === dish.id;
          return (
            <div
              key={dish.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 transition-colors hover:bg-[#FFFBF7] sm:flex-nowrap"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <VegMark vegType={dish.veg_type} />
                  <span className="truncate text-[14px] font-semibold text-[#1C1C1C]">
                    {dish.name}
                  </span>
                  <span className="hidden font-mono text-[11px] text-[#93959F] sm:inline">
                    {dish.id}
                  </span>
                </div>

                <p className="mt-1 pl-6 text-[12.5px] font-medium text-[#4B4E57]">
                  {dish.restaurant_name}
                  <span className="font-normal text-[#93959F]"> · {dish.cuisine}</span>
                </p>

                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 pl-6 text-[12px] text-[#686B78]">
                  <span className="inline-flex items-center gap-1 font-medium text-[#E23744]">
                    <Flame className="h-3.5 w-3.5" />
                    Spice {dish.spice_level}/5
                  </span>
                  {dish.eta_minutes !== undefined && (
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Clock className="h-3.5 w-3.5 text-[#FC8019]" />
                      {dish.eta_minutes} mins{dish.eta_is_estimate ? ' (est.)' : ''}
                    </span>
                  )}
                  {dish.allergens && dish.allergens.length > 0 && (
                    <span className="text-[#93959F]">
                      Declares: {dish.allergens.join(', ')}
                    </span>
                  )}
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-3 pl-6 sm:pl-0">
                <div
                  className="text-right"
                  title={`₹${dish.price} dish + ₹${dish.delivery_fee} delivery fee`}
                >
                  <span className="block text-[15px] font-bold tabular-nums text-[#1C1C1C]">
                    ₹{dish.estimated_total}
                  </span>
                  <span className="block text-[10.5px] tabular-nums text-[#93959F]">
                    ₹{dish.price} + ₹{dish.delivery_fee} fee
                  </span>
                </div>

                <button
                  type="button"
                  disabled={isAdding}
                  onClick={() => onAddDish(dish.id)}
                  className="inline-flex h-9 min-w-[78px] items-center justify-center rounded-lg border border-[#D4E8D9] bg-white px-4 text-[13px] font-bold uppercase tracking-wide text-[#1B8E3E] shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition hover:border-[#1B8E3E] hover:bg-[#1B8E3E] hover:text-white disabled:opacity-55"
                >
                  {isAdding ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Add'}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {data.allergen_disclaimer && (
        <div className="flex items-start gap-2.5 rounded-lg border border-[#FFD8B5] bg-[#FFF8F1] px-3.5 py-2.5 text-[12px] leading-relaxed text-[#7C3A0B]">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#FC8019]" />
          <p>{data.allergen_disclaimer}</p>
        </div>
      )}

      {data.eta_disclaimer && (
        <div className="flex items-start gap-2.5 rounded-lg border border-[#EBEBEB] bg-[#F8F8F8] px-3.5 py-2 text-[11.5px] leading-relaxed text-[#686B78]">
          <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#93959F]" />
          <p>{data.eta_disclaimer}</p>
        </div>
      )}
    </div>
  );
}

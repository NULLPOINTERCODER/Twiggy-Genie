export type DietType = 'veg' | 'nonveg' | 'jain' | 'eggetarian';

export const SUPPORTED_CITIES = [
  'Bengaluru',
  'Chennai',
  'Delhi',
  'Hyderabad',
  'Mumbai',
  'Pune',
] as const;

export const CANONICAL_ALLERGENS = [
  'dairy',
  'gluten',
  'soy',
  'peanut',
  'tree_nut',
  'egg',
  'shellfish',
] as const;

export interface UserProfile {
  address: string | null;
  city: string;
  latitude: number | null;
  longitude: number | null;
  diet: DietType;
  allergens: string[];
  default_budget: number | null;
}

export interface User {
  id: string;
  email: string;
  is_eval: boolean;
  profile: UserProfile;
}

export interface CartItem {
  id: string;
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[] | null;
  quantity: number;
  unit_price: number;
  line_total: number;
  prep_minutes: number;
}

export interface Cart {
  cart_id: string;
  version: number;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
    accepting_orders: boolean;
    open_hours: string;
  } | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number | null;
  distance_km: number | null;
  eta_location_source: string | null;
  is_valid: boolean;
  validation_issues: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  restaurant: { id: string; name: string; city: string; cuisine: string };
  items: Array<{
    dish_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }>;
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number;
  eta_location_source: string;
  delivery_address: string;
  within_budget: boolean;
  effective_budget: number | null;
  high_value_requires_reconfirm: boolean;
  budget_warning: string | null;
  expires_at: string;
  prompt: string;
}

export interface OrderStatusEvent {
  from_status: string | null;
  to_status: string;
  note: string | null;
  timestamp: string;
}

export interface Order {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string | null;
  confirmation_id: string;
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number;
  eta_location_source: string;
  delivery_address: string | null;
  delivery_city: string;
  created_at: string;
  items: Array<{
    id: string;
    dish_id: string;
    name: string;
    unit_price: number;
    quantity: number;
    line_total: number;
  }>;
  status_history: OrderStatusEvent[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ToolTraceItem {
  tool: string;
  label: string;
  status: 'running' | 'completed' | 'failed';
  summary?: string;
  error?: string;
}

export interface SearchDishCard {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[] | null;
  price: number;
  delivery_fee: number;
  estimated_total: number;
  prep_minutes: number;
  travel_minutes?: number;
  eta_minutes?: number;
  eta_is_estimate?: boolean;
  eta_location_source?: string;
  rating: number;
}

export interface SearchResultsCard {
  city: string;
  total: number;
  dishes: SearchDishCard[];
  allergen_disclaimer?: string;
  eta_disclaimer?: string;
  eta_is_estimate?: boolean;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  toolTraces?: ToolTraceItem[];
  searchCard?: SearchResultsCard;
  createdAt?: string;
}

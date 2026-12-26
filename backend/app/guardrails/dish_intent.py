from __future__ import annotations

import re

# Canonical synonym groups for Indian dish & main-ingredient matching.
_INGREDIENT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "prawn": ("prawn", "prawns", "shrimp", "shrimps"),
    "chicken": ("chicken",),
    "fish": ("fish",),
    "crab": ("crab",),
    "mutton": ("mutton", "lamb", "goat"),
    "paneer": ("paneer", "cottage cheese"),
    "egg": ("egg", "eggs"),
    "biryani": ("biryani", "briyani", "biriyani"),
    "dosa": ("dosa",),
    "idli": ("idli",),
    "paratha": ("paratha", "parotta"),
    "korma": ("korma", "kurma"),
}

# Controlled style synonyms: used ONLY when paired with a main ingredient and
# NO distinguishing dish modifier (like "butter", "tikka", "kadai", "korma").
_CURRY_STYLE_SYNONYMS: tuple[str, ...] = ("curry", "masala", "gravy")

# Modifiers that distinguish specific dishes (e.g. Paneer Butter Masala != Paneer Tikka Masala).
_DISTINCT_MODIFIERS = frozenset(
    {"butter", "tikka", "picca", "kadai", "palak", "shahi", "chilli", "korma", "kurma", "makhani", "mysore", "rava", "pav", "bhaji", "puri", "pani"}
)

# Standalone style words that must NEVER match a dish on their own.
_GENERIC_STYLE_WORDS = frozenset({"curry", "masala", "gravy", "fry", "fried", "roast", "special", "regular", "combo", "large"})

_STOP_WORDS = frozenset(
    {
        "i",
        "want",
        "would",
        "like",
        "to",
        "order",
        "some",
        "a",
        "an",
        "the",
        "me",
        "find",
        "get",
        "show",
        "please",
        "give",
        "any",
        "for",
        "in",
        "with",
        "without",
        "no",
        "under",
        "spicy",
        "mild",
        "veg",
        "vegetarian",
        "nonveg",
        "jain",
        "dish",
        "dishes",
        "food",
        "option",
        "options",
    }
)

# Ingredients that inherently imply shellfish allergen safety checks.
_SHELLFISH_KEYWORDS = ("prawn", "prawns", "shrimp", "shrimps", "crab", "lobster", "shellfish")

# Delimiters separating alternative requested dishes (e.g. "Paneer butter masala - Veg korma").
_MULTI_DISH_SPLIT_RE = re.compile(r"\s+(?:-|–|—|/|\||or|and|vs\.?)\s+|\s*,\s*", re.IGNORECASE)


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t]


def _normalize_phrase(text: str) -> str:
    return " ".join(_tokenize(text))


def _expand_ingredient_token(token: str) -> set[str]:
    expanded = {token}
    for group in _INGREDIENT_SYNONYMS.values():
        if token in group:
            expanded.update(group)
    return expanded


def split_dish_queries(query: str) -> list[str]:
    """Split a multi-dish query like 'Paneer butter masala - Veg korma' into distinct intents."""
    raw = (query or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in _MULTI_DISH_SPLIT_RE.split(raw) if p and p.strip()]
    # Deduplicate while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        key = _normalize_phrase(part)
        if key and key not in seen:
            seen.add(key)
            out.append(part)
    return out


def extract_query_terms(query: str) -> list[str]:
    """Extract meaningful dish/ingredient tokens from a search query."""
    return [t for t in _tokenize(query) if t not in _STOP_WORDS]


def extract_requested_dish_intent(user_message: str) -> str | None:
    """Detect when a user explicitly asks for one or more specific dishes.

    Preserves multi-dish alternatives (e.g. 'Paneer butter masala - Veg korma')
    and avoids collapsing distinct modifiers into unrelated bag-of-words queries.
    """
    raw = (user_message or "").strip()
    if not raw:
        return None

    parts = split_dish_queries(raw)
    if len(parts) > 1:
        cleaned_parts: list[str] = []
        for part in parts:
            terms = extract_query_terms(part)
            if terms and not all(t in _GENERIC_STYLE_WORDS for t in terms):
                # Re-attach 'veg' if the part explicitly started with 'veg <dish>'
                low_part = part.lower().strip()
                if low_part.startswith("veg ") and terms:
                    cleaned_parts.append("veg " + " ".join(terms))
                else:
                    cleaned_parts.append(" ".join(terms))
        if len(cleaned_parts) > 1:
            return " - ".join(cleaned_parts)

    tokens = _tokenize(raw)
    if not tokens:
        return None

    has_core = any(
        tok in grp for tok in tokens for grp in _INGREDIENT_SYNONYMS.values()
    )
    if not has_core:
        return None

    # Keep modifiers, ingredients, and curry-style tokens in their original order
    selected: list[str] = []
    for tok in tokens:
        if tok in _STOP_WORDS:
            continue
        is_ing = any(tok in grp for grp in _INGREDIENT_SYNONYMS.values())
        is_mod = tok in _DISTINCT_MODIFIERS
        is_style = tok in _CURRY_STYLE_SYNONYMS or tok in _GENERIC_STYLE_WORDS
        if (is_ing or is_mod or is_style) and tok not in selected:
            selected.append(tok)
    if not selected or all(t in _GENERIC_STYLE_WORDS for t in selected):
        return None
    return " ".join(selected)


def _dish_matches_single_query(dish_name: str, sub_query: str) -> bool:
    """Strictly match a single dish intent against a dish name.

    Rules:
    - Standalone style words like 'masala' or 'curry' NEVER match on their own.
    - Exact normalized phrase match (e.g. 'paneer butter masala' in
      'Paneer Butter Masala (Regular)') succeeds immediately.
    - Distinguishing modifiers (e.g. 'butter', 'tikka', 'korma', 'dosa') must match
      verbatim—so 'Masala Dosa' and 'Paneer Tikka Masala' NEVER match 'Paneer Butter Masala'.
    - Controlled style synonymy (curry <-> masala <-> gravy) applies ONLY when
      a main ingredient is present and NO distinguishing modifier is present
      (e.g. 'prawn curry' matches 'Prawn Masala', 'shrimp curry' matches 'Prawn Curry').
    """
    norm_query = _normalize_phrase(sub_query)
    if not norm_query:
        return False

    q_terms = extract_query_terms(sub_query)
    if not q_terms:
        # Handle pure queries like "veg korma" where "veg" was stripped above
        q_terms = [t for t in _tokenize(sub_query) if t not in {"the", "a", "an"}]
    if not q_terms:
        return False

    # Never allow standalone generic words like "masala" or "curry" to match.
    if all(t in _GENERIC_STYLE_WORDS for t in q_terms):
        return False

    norm_dish = _normalize_phrase(dish_name)
    dish_tokens = set(_tokenize(dish_name))

    # 1. Exact phrase match on meaningful query terms (handles "(Regular)", "(Special)", etc.)
    meaningful_phrase = " ".join(q_terms)
    if meaningful_phrase in norm_dish:
        return True

    # Check if query contains a distinguishing modifier (butter, tikka, kadai, korma, dosa, ...)
    has_distinct_modifier = any(t in _DISTINCT_MODIFIERS for t in q_terms)

    # 2. Controlled token matching
    for term in q_terms:
        if term in _CURRY_STYLE_SYNONYMS:
            if has_distinct_modifier:
                # Strict: "Paneer Butter Masala" requires "masala", NOT just "curry"/"gravy"
                if term not in dish_tokens:
                    return False
            else:
                # Controlled synonymy: "prawn curry" -> prawn masala / prawn gravy
                if not (dish_tokens & set(_CURRY_STYLE_SYNONYMS)):
                    return False
        elif term in _DISTINCT_MODIFIERS:
            if term not in dish_tokens:
                return False
        else:
            syns = _expand_ingredient_token(term)
            if not (dish_tokens & syns):
                return False

    return True


def matching_sub_queries(dish_name: str, query: str) -> list[str]:
    """Return all sub-queries within `query` that strictly match `dish_name`."""
    return [sq for sq in split_dish_queries(query) if _dish_matches_single_query(dish_name, sq)]


def dish_matches_query(dish_name: str, query: str) -> bool:
    """True if `dish_name` strictly matches any alternative dish in `query`."""
    return bool(matching_sub_queries(dish_name, query))


def extract_diet_from_text(text: str) -> str | None:
    """Detect an explicit diet preference mentioned in user text."""
    low = (text or "").lower()
    if "jain" in low:
        return "jain"
    if "eggetarian" in low:
        return "eggetarian"
    if "non-veg" in low or "nonveg" in low or "non veg" in low:
        return "nonveg"
    if "vegetarian" in low or re.search(r"\bveg\b", low):
        return "veg"
    return None


def is_shellfish_dish_name(dish_name: str) -> bool:
    tokens = set(_tokenize(dish_name))
    return any(kw in tokens for kw in _SHELLFISH_KEYWORDS)


def is_restaurant_id_or_name_query(query: str, restaurant_id: str, restaurant_name: str) -> bool:
    """Match a restaurant only on exact ID or explicit restaurant name lookup.

    Dish/ingredient keywords (e.g. 'dosa', 'biryani', 'paneer', 'idli') must
    NEVER trigger a restaurant-level match just because a restaurant is named
    'Dosa House' or 'Dosa Cafe'.
    """
    q = query.strip().lower()
    if not q or q in _GENERIC_STYLE_WORDS:
        return False
    # Exact restaurant ID match (e.g. 'R001', 'R097')
    if q == restaurant_id.strip().lower():
        return True

    r_name = restaurant_name.strip().lower()
    if q == r_name:
        return True

    # If the query is purely dish/ingredient/modifier tokens (no restaurant-identifying
    # words or numbers like 'house', 'cafe', 'junction', '97'), treat as a dish search.
    q_tokens = _tokenize(q)
    if not q_tokens:
        return False
    is_pure_dish_word = all(
        any(t in grp for grp in _INGREDIENT_SYNONYMS.values())
        or t in _DISTINCT_MODIFIERS
        or t in _CURRY_STYLE_SYNONYMS
        or t in _GENERIC_STYLE_WORDS
        for t in q_tokens
    )
    if is_pure_dish_word:
        return False

    return q in r_name

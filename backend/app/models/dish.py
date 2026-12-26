from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.types import StringList

if TYPE_CHECKING:
    from app.models.restaurant import Restaurant


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        # Dataset includes spice_level 0..5 (430 records have 0).
        CheckConstraint("spice_level >= 0 AND spice_level <= 5", name="ck_dishes_spice_level"),
        CheckConstraint("price > 0", name="ck_dishes_price_pos"),
        CheckConstraint("prep_minutes > 0", name="ck_dishes_prep_minutes_pos"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_dishes_rating"),
    )

    # Preserves original company dataset IDs (D0001..D3000) verbatim.
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # Nullable so guardrail code can fail safely if allergen data is ever missing/unknown.
    allergens: Mapped[list[str] | None] = mapped_column(StringList, nullable=True, default=list)
    price: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False, index=True)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")

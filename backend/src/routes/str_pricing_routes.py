"""Pricing routes (``/api/pricing/*``) — one cohesion slice of the STR blueprint.

The five listing/price endpoints: strategy generation, stored recommendations,
historical ADR, active listings and the multiplier breakdown. They share one subject
(the pricing tables) and were moved VERBATIM out of ``routes/str_routes.py``
(code-quality-fixes-2026-12-01 task 14).

They keep decorating the SAME ``str`` blueprint (``routes/str_blueprint.py``), so
``app.py`` still registers exactly one blueprint, the URL map is unchanged and every
endpoint name stays ``str.<view>``. ``routes.str_routes`` imports this module, so the
routes register at import time and the old ``routes.str_routes.pricing_*`` names keep
resolving through that module's re-exports.
"""

from __future__ import annotations

from flask import jsonify, request
from flask.typing import ResponseReturnValue

from auth.cognito_utils import cognito_required
from database import DatabaseManager
from dialect_helpers import dialect
from routes.error_responses import error_response
from routes.str_blueprint import str_bp


# Pricing routes
@str_bp.route("/api/pricing/generate", methods=["POST"])
@cognito_required(required_permissions=["str_update"])
def pricing_generate(user_email, user_roles) -> ResponseReturnValue:
    """Generate pricing recommendations using hybrid optimizer"""
    try:
        from datetime import datetime

        from hybrid_pricing_optimizer import HybridPricingOptimizer

        data = request.get_json()
        months = data.get("months", 14)
        listing = data.get("listing")

        optimizer = HybridPricingOptimizer(tenant=user_email)
        result = optimizer.generate_pricing_strategy(months, listing)

        return jsonify(
            {
                "success": True,
                "result": result,
                "listing": listing,
                "generated_at": datetime.now().isoformat(),
            }
        )

    except Exception as e:
        return error_response(e, "STR request failed", status=500)


@str_bp.route("/api/pricing/recommendations", methods=["GET"])
@cognito_required(required_permissions=["str_read"])
def pricing_recommendations(user_email, user_roles) -> ResponseReturnValue:
    """Get pricing recommendations with historical comparison"""
    try:
        db = DatabaseManager()
        with db.get_cursor_only() as cursor:
            # Get all recommendations with historical data and multipliers
            query = f"""
            SELECT listing_name, price_date, recommended_price, ai_recommended_adr, 
                   ai_historical_adr, ai_variance, ai_reasoning, is_weekend, 
                   event_uplift, event_name, last_year_adr, generated_at,
                   base_rate, historical_mult, occupancy_mult, pace_mult, 
                   event_mult, ai_correction, btw_adjustment
            FROM pricing_recommendations 
            WHERE price_date >= {dialect.current_date()}
            ORDER BY listing_name, price_date
            """

            cursor.execute(query)
            results = cursor.fetchall()

        # Convert dates to strings and Decimals to floats
        for result in results:
            result["price_date"] = str(result["price_date"])
            if result["generated_at"]:
                result["generated_at"] = str(result["generated_at"])
            # Convert Decimal fields to float
            decimal_fields = [
                "recommended_price",
                "ai_recommended_adr",
                "ai_historical_adr",
                "ai_variance",
                "last_year_adr",
                "base_rate",
                "historical_mult",
                "occupancy_mult",
                "pace_mult",
                "event_mult",
                "ai_correction",
                "btw_adjustment",
            ]
            for field in decimal_fields:
                if result.get(field) is not None:
                    result[field] = float(result[field])

        return jsonify(
            {"success": True, "recommendations": results, "count": len(results)}
        )

    except Exception as e:
        return error_response(e, "STR request failed", status=500)


@str_bp.route("/api/pricing/historical", methods=["GET"])
@cognito_required(required_permissions=["str_read"])
def pricing_historical(user_email, user_roles) -> ResponseReturnValue:
    """Get historical ADR data for trend analysis"""
    try:
        db = DatabaseManager()
        with db.get_cursor_only() as cursor:
            # Get monthly historical ADR data with guest fee adjustment for Child Friendly
            query = f"""
            SELECT 
                listing,
                {dialect.year("checkinDate")} as year,
                {dialect.month("checkinDate")} as month,
                COUNT(*) as bookings,
                AVG(
                    CASE 
                        WHEN listing = 'Child Friendly' AND guests > 2 
                        THEN (amountGross - (guests - 2) * 30) / nights
                        ELSE amountGross / nights
                    END
                ) as historical_adr
            FROM bnb 
            WHERE checkinDate >= {dialect.date_subtract(dialect.current_date(), 24, "MONTH")}
            AND nights > 0
            GROUP BY listing, {dialect.year("checkinDate")}, {dialect.month("checkinDate")}
            ORDER BY listing, year, month
            """

            cursor.execute(query)
            historical_data = cursor.fetchall()

            # Convert Decimal to float for historical data
            for row in historical_data:
                if row["historical_adr"]:
                    row["historical_adr"] = float(row["historical_adr"])

            # Get recommended ADR data by month
            rec_query = f"""
            SELECT 
                listing_name,
                {dialect.year("price_date")} as year,
                {dialect.month("price_date")} as month,
                AVG(recommended_price) as recommended_adr
            FROM pricing_recommendations 
            GROUP BY listing_name, {dialect.year("price_date")}, {dialect.month("price_date")}
            ORDER BY listing_name, year, month
            """

            cursor.execute(rec_query)
            recommended_data = cursor.fetchall()

        # Convert Decimal to float for recommended data
        for row in recommended_data:
            if row["recommended_adr"]:
                row["recommended_adr"] = float(row["recommended_adr"])

        return jsonify(
            {
                "success": True,
                "historical": historical_data,
                "recommended": recommended_data,
            }
        )

    except Exception as e:
        return error_response(e, "STR request failed", status=500)


@str_bp.route("/api/pricing/listings", methods=["GET"])
@cognito_required(required_permissions=["str_read"])
def pricing_listings(user_email, user_roles) -> ResponseReturnValue:
    """Get available listings for pricing"""
    try:
        db = DatabaseManager()
        with db.get_cursor_only() as cursor:
            query = "SELECT listing_name, active FROM listings WHERE active = TRUE ORDER BY listing_name"
            cursor.execute(query)
            listings = cursor.fetchall()

        return jsonify(
            {
                "success": True,
                "listings": [listing["listing_name"] for listing in listings],
            }
        )

    except Exception as e:
        return error_response(e, "STR request failed", status=500)


@str_bp.route("/api/pricing/multipliers", methods=["GET"])
@cognito_required(required_permissions=["str_read"])
def pricing_multipliers(user_email, user_roles) -> ResponseReturnValue:
    """Get pricing multipliers breakdown"""
    try:
        listing = request.args.get("listing")

        if not listing:
            return jsonify(
                {"success": False, "error": "Listing parameter required"}
            ), 400

        db = DatabaseManager()
        with db.get_cursor_only() as cursor:
            query = f"""
            SELECT price_date, listing_name, recommended_price,
                   base_rate, historical_mult, occupancy_mult, pace_mult,
                   event_mult, ai_correction, btw_adjustment,
                   is_weekend, event_name
            FROM pricing_recommendations
            WHERE listing_name = %s
            AND price_date >= {dialect.current_date()}
            ORDER BY price_date
            """

            cursor.execute(query, (listing,))
            results = cursor.fetchall()

        # Convert dates and decimals
        for result in results:
            result["price_date"] = str(result["price_date"])
            decimal_fields = [
                "recommended_price",
                "base_rate",
                "historical_mult",
                "occupancy_mult",
                "pace_mult",
                "event_mult",
                "ai_correction",
                "btw_adjustment",
            ]
            for field in decimal_fields:
                if result.get(field) is not None:
                    result[field] = float(result[field])

        return jsonify({"success": True, "multipliers": results, "listing": listing})

    except Exception as e:
        return error_response(e, "STR request failed", status=500)


__all__ = [
    "pricing_generate",
    "pricing_historical",
    "pricing_listings",
    "pricing_multipliers",
    "pricing_recommendations",
]

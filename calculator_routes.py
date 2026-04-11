from flask import render_template, jsonify, request
from flask_login import login_required, current_user
from models import db, Emission, Purchase, Cart
from products import products
import datetime
import json


# ── helpers ──────────────────────────────────────────
def _co2val(co2_str):
    """Parse '1.2 tonne CO2 offset per unit' -> 1.2"""
    try:
        return float(str(co2_str).split()[0])
    except Exception:
        return 0.5


def _get_history(user_id):
    rows = Emission.query.filter_by(user_id=user_id)\
        .order_by(Emission.created_at.asc()).limit(10).all()
    return [{"date": r.created_at.strftime("%b %d"), "total": r.total_co2, "mode": r.mode}
            for r in rows]


def _store_recos(result, still_needed):
    bd = result.get("breakdown", {})
    biggest = sorted(bd.items(), key=lambda x: x[1], reverse=True)
    top = [k.lower() for k, _ in biggest[:3]]
    cat_map = {
        "transport": ["Reforestation", "Renewable Energy"],
        "home energy": ["Renewable Energy", "Energy Efficiency"],
        "food": ["Reforestation", "Conservation"],
        "goods": ["Waste Management", "Reforestation"],
        "waste": ["Waste Management"],
        "scope 1": ["Renewable Energy", "Energy Efficiency"],
        "scope 2": ["Renewable Energy"],
        "scope 3": ["Reforestation", "Waste Management"],
    }
    preferred = []
    for cat in top:
        for key, cats in cat_map.items():
            if key in cat:
                preferred.extend(cats)
    preferred = list(dict.fromkeys(preferred))

    scored = []
    for p in products:
        score = 3 if p["category"] in preferred[:2] else (1 if p["category"] in preferred else 0)
        co2v = _co2val(p.get("co2", "0"))
        units = max(1, round(still_needed / co2v)) if co2v > 0 else 10
        scored.append({
            "id": p["id"], "name": p["name"], "category": p["category"],
            "price": p["price"], "co2": p.get("co2", ""), "image": p.get("image", ""),
            "co2_val": co2v, "units_needed": units,
            "total_cost": round(units * p["price"], 2), "score": score
        })
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:6]


# ── registration ──────────────────────────────────────
def register_calculator_routes(app):

    @app.route("/calculator")
    @login_required
    def calculator():
        return render_template("calculator.html")

    # ── calculate & save ──────────────────────────────
    @app.route("/api/calculate", methods=["POST"])
    @login_required
    def api_calculate():
        data = request.json
        mode = data.get("mode", "personal")
        result = _personal(data) if mode == "personal" else _factory(data)

        em = Emission(
            user_id=current_user.id,
            mode=mode,
            total_co2=result["total"],
            breakdown_json=json.dumps(result["breakdown"]),
            result_json=json.dumps(result),
        )
        db.session.add(em)
        db.session.commit()

        # attach purchase context
        purchases = Purchase.query.filter_by(user_id=current_user.id).all()
        total_offset = round(sum(p.total_offset for p in purchases), 2)
        net = round(max(0, result["total"] - total_offset), 2)
        pct = round(min(100, total_offset / result["total"] * 100) if result["total"] > 0 else 0, 1)
        result["offset_summary"] = {
            "total_offset": total_offset, "net_co2": net,
            "pct_offset": pct, "still_needed": net
        }
        result["store_recommendations"] = _store_recos(result, net)
        result["history"] = _get_history(current_user.id)
        result["purchase_history"] = []
        return jsonify(result)

    # ── profile dashboard API ─────────────────────────
    @app.route("/api/dashboard")
    @login_required
    def api_dashboard():
        latest = Emission.query.filter_by(user_id=current_user.id)\
            .order_by(Emission.created_at.desc()).first()
        if not latest:
            return jsonify({"has_data": False})

        result = latest.get_result()
        if not result:
            return jsonify({"has_data": False})

        purchases = Purchase.query.filter_by(user_id=current_user.id).all()
        total_offset = round(sum(p.total_offset for p in purchases), 2)
        total_co2 = latest.total_co2
        net = round(max(0, total_co2 - total_offset), 2)
        pct = round(min(100, total_offset / total_co2 * 100) if total_co2 > 0 else 0, 1)

        result["has_data"] = True
        result["mode"] = latest.mode
        result["calculated_at"] = latest.created_at.strftime("%d %b %Y, %H:%M")
        result["offset_summary"] = {
            "total_offset": total_offset, "net_co2": net,
            "pct_offset": pct, "still_needed": net
        }
        result["purchase_history"] = [{
            "name": p.product_name, "qty": p.quantity,
            "offset": p.total_offset, "date": p.purchased_at.strftime("%d %b %Y")
        } for p in sorted(purchases, key=lambda x: x.purchased_at, reverse=True)[:5]]
        result["store_recommendations"] = _store_recos(result, net)
        result["history"] = _get_history(current_user.id)
        return jsonify(result)

    # ── record purchase offsets ───────────────────────
    @app.route("/api/record_purchase", methods=["POST"])
    @login_required
    def api_record_purchase():
        """Call after cart checkout to log offset impact."""
        items = Cart.query.filter_by(user_id=current_user.id).all()
        if not items:
            return jsonify({"error": "Cart is empty"}), 400
        total_offset = 0
        for item in items:
            prod = next((p for p in products if p["id"] == item.product_id), None)
            co2v = _co2val(prod["co2"]) if prod else 0.5
            offset = co2v * item.quantity
            total_offset += offset
            db.session.add(Purchase(
                user_id=current_user.id,
                product_id=item.product_id,
                product_name=item.product_name,
                quantity=item.quantity,
                co2_offset_per_unit=co2v,
                total_offset=offset,
                price_paid=item.price * item.quantity,
            ))
            db.session.delete(item)
        db.session.commit()
        return jsonify({"success": True, "total_offset": round(total_offset, 2)})


# ─────────────────────────────────────────────────────
# PERSONAL CALCULATION  (IPCC AR6 / DEFRA 2023 / CEA 2023)
# ─────────────────────────────────────────────────────
def _personal(d):
    g = lambda k, v=0: float(d.get(k, v) or v)

    # Home
    elec = g("electricity_kwh", 200) * 12 * 0.82 / 1000 * (1 - g("renewable_pct") / 100)
    gas  = g("heating_m3", 0) * 12 * 2.204 / 1000

    # Car
    cf = {"none":0,"petrol_small":0.149,"petrol_medium":0.192,"petrol_large":0.282,
          "diesel_small":0.132,"diesel_medium":0.163,"hybrid":0.106,"electric":0.053}
    car  = g("car_km_week") * 52 * cf.get(d.get("car_type","none"), 0.192) / 1000
    moto = g("motorbike_km_week") * 52 * 0.114 / 1000
    bus  = g("bus_km_week") * 52 * 0.089 / 1000
    rail = (g("metro_km_week") + g("train_km_week")) * 52 * 0.041 / 1000
    sh   = g("flights_short_return") * 900 * 2 * 0.255 / 1000
    lh   = g("flights_long_return") * 6000 * 2 * 0.195 / 1000

    # Food
    diet_f = {"heavy_meat":3.3,"medium_meat":2.5,"low_meat":1.9,"fish":1.7,"vegetarian":1.5,"vegan":1.1}
    dairy_f = {"high":0.8,"medium":0.4,"low":0.15,"none":0.0}
    diet  = diet_f.get(d.get("diet_type","medium_meat"), 2.5)
    dairy = dairy_f.get(d.get("dairy","medium"), 0.4)
    fwaste = (diet + dairy) * (g("food_waste_pct", 18) / 100) * 0.3

    # Goods
    clothes  = g("new_clothes_year", 20) * 0.022 * (1 - g("second_hand_pct") / 100 * 0.9)
    elecs    = {"0":0,"1":1,"2":2.5,"5":5}.get(str(int(g("electronics_year",1))), 1) * 0.3
    services = g("services_monthly_inr") * 12 / 83 * 0.25 / 1000

    # Waste & digital
    waste   = 0.44 * (1 - g("recycle_pct", 50) / 100)
    digital = (g("internet_hrs_day", 5) * 0.007 + g("streaming_hrs_day", 2) * 0.036) * 365 / 1000

    tH = round(elec + gas, 3)
    tT = round(car + moto + bus + rail + sh + lh, 3)
    tF = round(diet + dairy + fwaste, 3)
    tG = round(clothes + elecs + services, 3)
    tM = round(waste + digital, 3)
    total = round(tH + tT + tF + tG + tM, 3)

    return {
        "total": total, "mode": "personal",
        "breakdown": {
            "Home Energy": tH, "Transport": tT,
            "Food & Diet": tF, "Goods & Shopping": tG, "Waste & Digital": tM,
        },
        "sub_breakdown": {
            "home": {"Electricity": round(elec,3), "Heating/Gas": round(gas,3)},
            "transport": {"Car": round(car,3), "Motorbike": round(moto,3),
                          "Bus": round(bus,3), "Metro/Rail": round(rail,3),
                          "Short-haul Flights": round(sh,3), "Long-haul Flights": round(lh,3)},
            "food": {"Diet": round(diet,3), "Dairy": round(dairy,3), "Food Waste": round(fwaste,3)},
            "goods": {"Clothing": round(clothes,3), "Electronics": round(elecs,3), "Services": round(services,3)},
        },
        "prediction": {"monthly": round(total/12,3), "next_year": round(total*1.025,3),
                        "five_year": round(total*(1.025**5),3)},
        "global_avg": 4.7, "india_avg": 1.9, "net_zero_target": 2.0,
        "required_reduction": round(max(0, total-2.0), 3),
        "reduction_pct": round(max(0,(total-2.0)/total*100) if total > 0 else 0, 1),
    }


# ─────────────────────────────────────────────────────
# FACTORY CALCULATION (GHG Protocol Scope 1/2/3)
# ─────────────────────────────────────────────────────
def _factory(d):
    g = lambda k, v=0: float(d.get(k, v) or v)

    # Scope 1
    s1_gas   = g("natural_gas") * 2.204 / 1000
    s1_coal  = g("coal") * 2421 / 1000
    s1_diesel= g("diesel") * 2.68 / 1000
    s1_proc  = g("process_emissions")
    s1_ref   = g("refrigerants") * 1430 / 1000
    s1 = round(s1_gas + s1_coal + s1_diesel + s1_proc + s1_ref, 2)

    # Scope 2
    s2_elec = g("grid_electricity") * 12 * 0.82 / 1000
    s2_heat = g("purchased_heat") * 0.18 / 1000
    s2 = round(s2_elec + s2_heat, 2)

    # Scope 3
    emp     = max(int(d.get("employees", 0) or 0), 0)
    s3_com  = emp * g("avg_commute_km") * 230 * 0.17 / 1000
    s3_fr   = g("freight_road_tkm") * 0.096 / 1000
    s3_fs   = g("freight_sea_tkm") * 0.011 / 1000
    s3_fa   = g("freight_air_tkm") * 0.602 / 1000
    s3_wl   = g("waste_landfill_kg") * 0.44 / 1000
    s3_wr   = g("waste_recycled_kg") * 0.021 / 1000
    s3_biz  = (g("air_travel_km") * 0.255 + g("rail_travel_km") * 0.041) / 1000
    s3 = round(s3_com + s3_fr + s3_fs + s3_fa + s3_wl + s3_wr + s3_biz, 2)

    total = round(s1 + s2 + s3, 2)
    emp1 = max(emp, 1)
    rev = float(d.get("annual_revenue_mn", 1) or 1)
    benchmarks = {"manufacturing":45,"chemicals":280,"cement":950,"steel":700,
                  "food_processing":28,"textile":18,"it":4,"retail":8}

    return {
        "total": total, "mode": "factory",
        "breakdown": {"Scope 1 (Direct)": s1, "Scope 2 (Electricity)": s2, "Scope 3 (Value Chain)": s3},
        "scope_detail": {
            "scope1": {"Natural Gas": round(s1_gas,2), "Coal": round(s1_coal,2),
                       "Diesel": round(s1_diesel,2), "Process": round(s1_proc,2), "Refrigerants": round(s1_ref,2)},
            "scope2": {"Grid Electricity": round(s2_elec,2), "Purchased Heat": round(s2_heat,2)},
            "scope3": {"Business Travel": round(s3_biz,2), "Employee Commute": round(s3_com,2),
                       "Road Freight": round(s3_fr,2), "Sea Freight": round(s3_fs,2),
                       "Air Freight": round(s3_fa,2), "Landfill Waste": round(s3_wl,2),
                       "Recycled Waste": round(s3_wr,2)},
        },
        "intensity": {
            "per_employee": round(total/emp1, 2),
            "per_million_revenue": round(total/rev, 2),
            "sector_benchmark_per_employee": benchmarks.get(d.get("sector","manufacturing"), 45),
        },
        "prediction": {"monthly": round(total/12,2), "next_year": round(total*1.03,2),
                        "five_year": round(total*(1.03**5),2)},
        "global_avg": 4.7, "net_zero_target": 2.0,
        "required_reduction": round(max(0, total-2.0), 2),
        "reduction_pct": round(max(0,(total-2.0)/total*100) if total>0 else 0, 1),
        "reduction_target": {"annual_pct": 7.6, "annual_tonnes": round(total*0.076, 2)},
    }
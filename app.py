from flask import Flask, render_template, jsonify, request, redirect, url_for
import time, random, string, hmac, hashlib

from flask_login import LoginManager, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from models import db, User, Cart, Order, OrderItem, Purchase
from products import products
from calculator_routes import register_calculator_routes

app = Flask(__name__)
app.config["SECRET_KEY"] = "carbonxsecret"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///users.db"

# ─────────────────────────────────────────────────────
#  RAZORPAY CONFIG  ← paste your keys here
# ─────────────────────────────────────────────────────
RAZORPAY_KEY_ID     = "rzp_test_XXXXXXXXXXXXXXXX"   # ← your Key ID
RAZORPAY_KEY_SECRET = "XXXXXXXXXXXXXXXXXXXXXXXX"    # ← your Key Secret

# ─────────────────────────────────────────────────────
#  GMAIL CONFIG  ← for order confirmation emails
# ─────────────────────────────────────────────────────
app.config["MAIL_SERVER"]         = "smtp.gmail.com"
app.config["MAIL_PORT"]           = 587
app.config["MAIL_USE_TLS"]        = True
app.config["MAIL_USERNAME"]       = "your_email@gmail.com"   # ← change
app.config["MAIL_PASSWORD"]       = "your_app_password"      # ← change
app.config["MAIL_DEFAULT_SENDER"] = "CarbonX <your_email@gmail.com>"

db.init_app(app)

try:
    import razorpay
    rz_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))
    RAZORPAY_ENABLED = True
except ImportError:
    rz_client = None
    RAZORPAY_ENABLED = False
    print("⚠  razorpay not installed — run: pip install razorpay")

try:
    from flask_mail import Mail, Message
    mail = Mail(app)
    MAIL_ENABLED = True
except ImportError:
    MAIL_ENABLED = False
    print("⚠  flask_mail not installed — run: pip install flask-mail")

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

START_CO2  = 5000000
START_TIME = time.time()


# ─── HELPERS ──────────────────────────────────────────
def gen_order_number():
    return "CX" + "".join(random.choices(string.digits, k=8))


def usd_to_inr(usd):
    """Rough conversion for display. Razorpay requires INR paise."""
    return round(usd * 84, 2)


def co2_from_product(product):
    try:
        return float(str(product["co2"]).split()[0])
    except Exception:
        return 0.5


def send_order_email(user, order):
    if not MAIL_ENABLED:
        return
    try:
        rows = "".join([
            f"<tr>"
            f"<td style='padding:8px 12px;border-bottom:1px solid #e5e7eb'>{i.product_name}</td>"
            f"<td style='padding:8px 12px;border-bottom:1px solid #e5e7eb;text-align:center'>{i.quantity}</td>"
            f"<td style='padding:8px 12px;border-bottom:1px solid #e5e7eb;text-align:right'>₹{i.unit_price_inr:.2f}</td>"
            f"<td style='padding:8px 12px;border-bottom:1px solid #e5e7eb;text-align:right;color:#16a34a'>{i.total_offset:.2f}t</td>"
            f"</tr>"
            for i in order.items
        ])
        html = f"""
        <div style="font-family:sans-serif;max-width:560px;margin:0 auto;background:#f9fafb;padding:32px;border-radius:12px">
          <div style="background:#16a34a;border-radius:8px;padding:24px;text-align:center;margin-bottom:24px">
            <h1 style="color:#fff;margin:0;font-size:22px">🌿 CarbonX</h1>
            <p style="color:#bbf7d0;margin:8px 0 0;font-size:14px">Order Confirmed — Thank you!</p>
          </div>
          <p style="color:#374151">Hi <strong>{user.username}</strong>,</p>
          <p style="color:#374151;margin-bottom:16px">Your carbon credits have been confirmed. Your offset impact is now being tracked on your dashboard.</p>
          <div style="background:#fff;border-radius:8px;padding:16px 20px;margin:16px 0;border:1px solid #e5e7eb">
            <p style="margin:0 0 4px;color:#6b7280;font-size:12px;text-transform:uppercase;letter-spacing:.05em">Order Number</p>
            <p style="margin:0;font-size:22px;font-weight:700;color:#111;letter-spacing:2px">{order.order_number}</p>
          </div>
          <table style="width:100%;border-collapse:collapse;margin:16px 0">
            <thead><tr style="background:#f3f4f6">
              <th style="padding:8px 12px;text-align:left;font-size:12px;color:#6b7280">Project</th>
              <th style="padding:8px 12px;text-align:center;font-size:12px;color:#6b7280">Qty</th>
              <th style="padding:8px 12px;text-align:right;font-size:12px;color:#6b7280">Price</th>
              <th style="padding:8px 12px;text-align:right;font-size:12px;color:#16a34a">CO₂ Offset</th>
            </tr></thead>
            <tbody>{rows}</tbody>
          </table>
          <div style="display:flex;justify-content:space-between;padding:10px 0;border-top:2px solid #e5e7eb">
            <strong>Total</strong><strong>₹{order.total_inr:.2f}</strong>
          </div>
          <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:16px;margin:20px 0;text-align:center">
            <p style="margin:0;font-size:24px;font-weight:700;color:#16a34a">{order.total_co2_offset:.2f} tonnes CO₂</p>
            <p style="margin:4px 0 0;color:#166534;font-size:13px">Total carbon offset from this order</p>
          </div>
          <p style="color:#6b7280;font-size:12px;text-align:center">
            Track your full impact on your
            <a href="http://localhost:5000/profile" style="color:#16a34a">CarbonX Profile</a>
          </p>
        </div>"""
        msg = Message(
            subject=f"✅ Order {order.order_number} confirmed — CarbonX",
            recipients=[user.email],
            html=html
        )
        mail.send(msg)
        order.email_sent = True
        db.session.commit()
    except Exception as e:
        print(f"Email send failed: {e}")


# ─── LOGIN MANAGER ────────────────────────────────────
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ─── PAGES ────────────────────────────────────────────
@app.route("/")
def home():
    return render_template("home.html")

@app.route("/about")
def about():
    return render_template("about_us.html")
@app.route("/blog1")
def blog1():
    return render_template("blog1.html")

@app.route("/blog2")
def blog2():
    return render_template("blog2.html")

@app.route("/blog3")
def blog3():
    return render_template("blog3.html")

@app.route("/blog4")
def blog4():
    return render_template("blog4.html")

@app.route("/blog5")
def blog5():
    return render_template("blog5.html")

@app.route("/impact")
def impact():
    return render_template("impact.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form["email"]).first()
        if user and check_password_hash(user.password, request.form["password"]):
            login_user(user, remember=True)
            return redirect(request.args.get("next") or url_for("home"))
    return render_template("login.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        new_user = User(
            username=request.form["username"],
            email=request.form["email"],
            password=generate_password_hash(request.form["password"])
        )
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for("login"))
    return render_template("signup.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))

@app.route("/store")
@login_required
def store():
    cart_items = Cart.query.filter_by(user_id=current_user.id).all()
    cart_dict = {item.product_id: item.quantity for item in cart_items}
    return render_template("store.html", products=products, cart_dict=cart_dict)

@app.route("/product/<int:product_id>")
@login_required
def product_page(product_id):
    product = next((p for p in products if p["id"] == product_id), None)
    if not product:
        return "Product not found", 404
    related = [p for p in products if p["id"] != product_id][:4]
    cart_item = Cart.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    return render_template("product.html", product=product, related=related,
                           quantity=cart_item.quantity if cart_item else 0)

@app.route("/api/co2")
def get_co2():
    return jsonify({"value": int(START_CO2 + (time.time() - START_TIME) * 8)})

@app.route("/profile")
@login_required
def profile():
    orders = Order.query.filter_by(user_id=current_user.id)\
        .order_by(Order.created_at.desc()).all()
    cart_items = Cart.query.filter_by(user_id=current_user.id).all()
    return render_template("profile.html", user=current_user,
                           cart_items=cart_items, orders=orders,
                           recommended_products=products[:4])

@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        if not check_password_hash(current_user.password, request.form["current_password"]):
            return "Current password is incorrect"
        if request.form["new_password"] != request.form["confirm_password"]:
            return "Passwords do not match"
        current_user.password = generate_password_hash(request.form["new_password"])
        db.session.commit()
        return redirect(url_for("profile"))
    return render_template("changepass.html")


# ─── CART ─────────────────────────────────────────────
@app.route("/add_to_cart", methods=["POST"])
@login_required
def add_to_cart():
    data = request.get_json()
    product_id = int(data["product_id"])
    product = next((p for p in products if p["id"] == product_id), None)
    if not product:
        return jsonify({"error": "Product not found"}), 404
    item = Cart.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if item:
        item.quantity += 1
    else:
        item = Cart(user_id=current_user.id, product_id=product_id,
                    product_name=product["name"], price=product["price"],
                    image=product["image"], quantity=1)
        db.session.add(item)
    db.session.commit()
    return jsonify({"quantity": item.quantity})

@app.route("/update_cart", methods=["POST"])
@login_required
def update_cart():
    data = request.get_json()
    item = Cart.query.filter_by(user_id=current_user.id,
                                product_id=int(data["product_id"])).first()
    if not item:
        return jsonify({"quantity": 0, "total_price": 0})
    item.quantity += int(data["change"])
    if item.quantity <= 0:
        db.session.delete(item)
        db.session.commit()
        return jsonify({"quantity": 0, "total_price": 0})
    db.session.commit()
    return jsonify({"quantity": item.quantity,
                    "total_price": float(item.price) * item.quantity})

@app.route("/cart")
@login_required
def cart():
    items = Cart.query.filter_by(user_id=current_user.id).all()
    total_usd = sum((i.price or 0) * (i.quantity or 1) for i in items)
    return render_template("cart.html", cart_items=items, total=round(total_usd, 2))

@app.route("/remove_from_cart", methods=["POST"])
@login_required
def remove_from_cart():
    data = request.get_json()
    item = Cart.query.filter_by(user_id=current_user.id,
                                product_id=data["product_id"]).first()
    if item:
        db.session.delete(item)
        db.session.commit()
    return jsonify({"success": True})


# ─────────────────────────────────────────────────────
#  CHECKOUT PAGE  — shows cart summary + Razorpay button
# ─────────────────────────────────────────────────────
@app.route("/checkout-page")
@login_required
def checkout_page():
    items = Cart.query.filter_by(user_id=current_user.id).all()
    if not items:
        return redirect(url_for("cart"))

    total_usd = sum((i.price or 0) * (i.quantity or 1) for i in items)
    total_inr = usd_to_inr(total_usd)
    co2_total = sum(co2_from_product(
        next((p for p in products if p["id"] == i.product_id), None)) * i.quantity
        for i in items)

    return render_template("checkout.html",
                           cart_items=items,
                           total_usd=round(total_usd, 2),
                           total_inr=round(total_inr, 2),
                           co2_total=round(co2_total, 3),
                           razorpay_key=RAZORPAY_KEY_ID)



@app.route("/api/create-razorpay-order", methods=["POST"])
@login_required
def create_razorpay_order():
    """
    Creates a Razorpay order and returns order_id + amount.
    The frontend passes this to the Razorpay checkout popup.
    """
    items = Cart.query.filter_by(user_id=current_user.id).all()
    if not items:
        return jsonify({"error": "Cart is empty"}), 400

    total_usd = sum((i.price or 0) * (i.quantity or 1) for i in items)
    total_inr = usd_to_inr(total_usd)
    amount_paise = int(total_inr * 100)   # Razorpay requires paise (1 INR = 100 paise)

    if not RAZORPAY_ENABLED:
        # Dev fallback: simulate a Razorpay order ID
        return jsonify({
            "order_id": "order_DEMO_" + gen_order_number(),
            "amount":   amount_paise,
            "currency": "INR",
            "key":      RAZORPAY_KEY_ID,
            "name":     current_user.username,
            "email":    current_user.email,
        })

    rz_order = rz_client.order.create({
        "amount":   amount_paise,
        "currency": "INR",
        "receipt":  gen_order_number(),
        "notes": {
            "user_id":  current_user.id,
            "username": current_user.username,
        }
    })

    return jsonify({
        "order_id": rz_order["id"],
        "amount":   rz_order["amount"],
        "currency": rz_order["currency"],
        "key":      RAZORPAY_KEY_ID,
        "name":     current_user.username,
        "email":    current_user.email,
    })


# ─────────────────────────────────────────────────────
#  STEP 2 — Verify Razorpay payment signature + fulfill
# ─────────────────────────────────────────────────────
@app.route("/api/verify-payment", methods=["POST"])
@login_required
def verify_payment():
    """
    Called after the Razorpay popup succeeds.
    Verifies HMAC signature, creates Order, clears cart, sends email.
    """
    data = request.get_json()
    razorpay_order_id   = data.get("razorpay_order_id", "")
    razorpay_payment_id = data.get("razorpay_payment_id", "")
    razorpay_signature  = data.get("razorpay_signature", "")

    # ── Signature verification ───────────────────────
    if RAZORPAY_ENABLED and not razorpay_order_id.startswith("order_DEMO"):
        msg = f"{razorpay_order_id}|{razorpay_payment_id}"
        expected = hmac.new(
            RAZORPAY_KEY_SECRET.encode(),
            msg.encode(),
            hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, razorpay_signature):
            return jsonify({"error": "Payment verification failed"}), 400

    # ── Fulfill order ────────────────────────────────
    items = Cart.query.filter_by(user_id=current_user.id).all()
    if not items:
        return jsonify({"error": "Cart already cleared"}), 400

    total_usd = 0
    total_inr = 0
    co2_total = 0
    order_items = []

    for item in items:
        prod = next((p for p in products if p["id"] == item.product_id), None)
        co2v     = co2_from_product(prod) if prod else 0.5
        line_usd = (item.price or 0) * item.quantity
        line_inr = usd_to_inr(line_usd)
        co2_line = co2v * item.quantity

        total_usd += line_usd
        total_inr += line_inr
        co2_total += co2_line

        order_items.append(OrderItem(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=item.price or 0,
            unit_price_inr=usd_to_inr(item.price or 0),
            co2_offset_per_unit=co2v,
            total_offset=round(co2_line, 3),
        ))

        # Also write to Purchase for dashboard offset tracking
        db.session.add(Purchase(
            user_id=current_user.id,
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            co2_offset_per_unit=co2v,
            total_offset=round(co2_line, 3),
            price_paid=round(line_inr, 2),
        ))

        db.session.delete(item)  # clear cart

    order = Order(
        user_id=current_user.id,
        order_number=gen_order_number(),
        razorpay_order_id=razorpay_order_id,
        razorpay_payment_id=razorpay_payment_id,
        total_usd=round(total_usd, 2),
        total_inr=round(total_inr, 2),
        total_amount=round(total_usd, 2),
        total_co2_offset=round(co2_total, 3),
        status="paid",
    )
    order.items = order_items
    db.session.add(order)
    db.session.commit()

    send_order_email(current_user, order)

    return jsonify({
        "success": True,
        "order_number": order.order_number,
        "order_id": order.id,
        "co2_offset": order.total_co2_offset,
    })


# ─────────────────────────────────────────────────────
#  SIMPLE PAYMENT — no Razorpay needed
# ─────────────────────────────────────────────────────
@app.route("/process-payment", methods=["POST"])
@login_required
def process_payment():
    items = Cart.query.filter_by(user_id=current_user.id).all()
    if not items:
        return jsonify({"error": "Cart is empty"}), 400

    total_usd = 0
    total_inr = 0
    co2_total = 0
    order_items = []

    for item in items:
        prod = next((p for p in products if p["id"] == item.product_id), None)
        co2v     = co2_from_product(prod) if prod else 0.5
        line_usd = (item.price or 0) * item.quantity
        line_inr = usd_to_inr(line_usd)
        co2_line = co2v * item.quantity

        total_usd += line_usd
        total_inr += line_inr
        co2_total += co2_line

        order_items.append(OrderItem(
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=item.price or 0,
            unit_price_inr=usd_to_inr(item.price or 0),
            co2_offset_per_unit=co2v,
            total_offset=round(co2_line, 3),
        ))

        # Write to Purchase table for dashboard offset tracking
        db.session.add(Purchase(
            user_id=current_user.id,
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=item.quantity,
            co2_offset_per_unit=co2v,
            total_offset=round(co2_line, 3),
            price_paid=round(line_usd, 2),
        ))

        db.session.delete(item)  # clear cart

    order = Order(
        user_id=current_user.id,
        order_number=gen_order_number(),
        razorpay_order_id="",
        razorpay_payment_id="",
        total_usd=round(total_usd, 2),
        total_inr=round(total_inr, 2),
        total_amount=round(total_usd, 2),
        total_co2_offset=round(co2_total, 3),
        status="paid",
    )
    order.items = order_items
    db.session.add(order)
    db.session.commit()

    send_order_email(current_user, order)

    return jsonify({
        "success": True,
        "order_number": order.order_number,
        "order_id": order.id,
        "co2_offset": order.total_co2_offset,
    })


# ─── ORDER DETAIL PAGE ────────────────────────────────
@app.route("/order/<int:order_id>")
@login_required
def order_detail(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    return render_template("order_detail.html", order=order)

@app.route("/api/orders")
@login_required
def api_orders():
    orders = Order.query.filter_by(user_id=current_user.id)\
        .order_by(Order.created_at.desc()).all()
    return jsonify([o.to_dict() for o in orders])


# ─── CONTEXT PROCESSOR ───────────────────────────────
@app.context_processor
def inject_cart_count():
    count = Cart.query.filter_by(user_id=current_user.id).count() \
        if current_user.is_authenticated else 0
    return dict(cart_count=count)


register_calculator_routes(app)

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
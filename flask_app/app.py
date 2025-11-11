import pandas as pd
import flask
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from joblib import load
import numpy as np
from flask import Flask, request, render_template, session, send_file, redirect, url_for, flash, make_response
from flask_session import Session
from werkzeug.security import generate_password_hash, check_password_hash
from tempfile import mkdtemp
from flask_sqlalchemy import SQLAlchemy
import hmac, hashlib, uuid, base64, warnings, csv, re, os, io
from flask_migrate import Migrate
from datetime import timedelta
from io import StringIO
from collections import defaultdict


from esewa_payment import EsewaPayment
warnings.filterwarnings("ignore", category=UserWarning, module='pkg_resources')


app = Flask(__name__)
app.secret_key = "your_secret_key"

ESEWA_SECRET_KEY = "8gBm/:&EnhH.1/q"
ESEWA_PRODUCT_CODE = "EPAYTEST"
ESEWA_PAYMENT_URL = "https://rc-epay.esewa.com.np/api/epay/main/v2/form"
# ESEWA_ENDPOINT = "https://rc-epay.esewa.com.np/api/epay/main/v2/form"
# ESEWA_STATUS_URL = "https://rc.esewa.com.np/api/epay/transaction/status/"


# PostgreSQL connection string
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://pumpcare:ritisha0011@localhost:5432/pumpdb'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['TEMPLATES_AUTO_RELOAD'] = True


# Configure session
app.config['SESSION_FILE_DIR'] = mkdtemp()
app.config['SESSION_PERMANENT'] = False
app.config['SESSION_TYPE'] = 'filesystem'
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
Session(app)

db = SQLAlchemy(app)
admin = Admin(app, name='Admin Panel', template_mode='bootstrap4')
migrate = Migrate(app, db)

@app.after_request
def after_request(response):
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Expires'] = 0
    response.headers['Pragma'] = 'no-cache'
    return response

# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=True)  # <-- Add this line
    phone = db.Column(db.String(20), unique=True, nullable=True) 
    password_hash = db.Column(db.String(256), nullable=False)
    pump_type = db.Column(db.String(100))   # e.g., Centrifugal, Submersible
    pump_model = db.Column(db.String(100))  #

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    image = db.Column(db.String(300))
    pump_type = db.Column(db.String(100))   # optional
    pump_model = db.Column(db.String(100)) 
    category = db.Column(db.String(150))        # example: Impeller, Bearing, Seal
    material_type = db.Column(db.String(150))  

class CartItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    user_name = db.Column(db.String(255), nullable=False)
    product_name = db.Column(db.String(255), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    price = db.Column(db.Numeric(10, 2), nullable=False)

    user = db.relationship("User", backref="cart_items")
    product = db.relationship("Product")

    @property
    def subtotal(self):
        return self.price * self.quantity

    

    @property
    def subtotal(self):
        return self.product.price * self.quantity
    
class Pump(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50))
    
class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    customer_name = db.Column(db.String(100), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False)
    address = db.Column(db.Text, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), default="Pending")
    transaction_id = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    items = db.relationship("OrderItem", backref="order", lazy=True)

class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    
    
class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    user_name = db.Column(db.String(100), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)

# Create tables (only once, at app start or via python shell)
with app.app_context():
    db.create_all()


admin.add_view(ModelView(Product, db.session))
admin.add_view(ModelView(User, db.session))
admin.add_view(ModelView(CartItem, db.session))  # optional


# Load model and scaler
SCALER = load("model/minimax_scaler.joblib")
MODEL = load("model/random_forest.joblib")
FINAL_SENSORS = [
    "sensor_00", "sensor_04", "sensor_06", "sensor_07", "sensor_08",
    "sensor_09", "sensor_10", "sensor_11", "sensor_12"
]
    

def generate_signature(total_amount, transaction_uuid, product_code="EPAYTEST", key="8gBm/:&EnhH.1/q"):
    message = f"total_amount={total_amount},transaction_uuid={transaction_uuid},product_code={product_code}"
    hmac_sha256 = hmac.new(key.encode('utf-8'), message.encode('utf-8'), hashlib.sha256)
    digest = hmac_sha256.digest()
    signature = base64.b64encode(digest).decode('utf-8')
    return signature


# @app.route("/")
# def index():
#     # --- Fetch all products ---
#     products = Product.query.all()

#     # --- Get latest prediction and recommended products from session ---
#     latest_prediction = session.get("latest_prediction")
#     recommended_product_ids = session.get("recommended_product_ids", [])

#     recommended_products = []
#     if recommended_product_ids:
#         recommended_products = Product.query.filter(
#             Product.id.in_(recommended_product_ids)
#         ).all()

#     # --- Collaborative Filtering Products ---
#     cf_products = []
#     user = session.get("user")
#     if user:
#         user_id = user if isinstance(user, int) else user.get("id")
#         cf_products = collaborative_filtering(user_id=user_id)

#     return render_template(
#         "landing.html",
#         products=products,
#         recommended_products=recommended_products,
#         cf_products=cf_products,
#         latest_prediction=latest_prediction
#     )

@app.route("/")
def index():
    products = Product.query.all()
    latest_prediction = session.get("latest_prediction")
    recommended_product_ids = session.get("recommended_product_ids", [])

    user_id = session.get("user")
    cart_items = CartItem.query.filter_by(user_id=user_id).all() if user_id else []

    # Generate CF recommendations if user has items in cart
    cf_products = []
    if user_id and cart_items:
        cf_products = collaborative_filtering(user_id=user_id)
        # Store CF product ids in session
        session["cf_product_ids"] = [p.id for p in cf_products]

    recommended_products = Product.query.filter(Product.id.in_(recommended_product_ids)).all() if recommended_product_ids else []

    return render_template(
        "landing.html",
        products=products,
        recommended_products=recommended_products,
        cf_products=cf_products,
        latest_prediction=latest_prediction,
        cart_items=cart_items
    )

def is_strong_password(password):
    return (
        len(password) >= 8 and
        re.search(r"[A-Z]", password) and
        re.search(r"[a-z]", password) and
        re.search(r"\d", password) and
        re.search(r"[@$!%*?&#]", password)
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        email = request.form.get("email")
        phone = request.form.get("phone")  # ✅ New field
        password = request.form.get("password")
        re_password = request.form.get("confirm_password")
        pump_type = request.form.get("pump_type")
        pump_model = request.form.get("pump_model")

        if not username or not email or not password or not re_password or not phone:
            flash("All fields are required.", "danger")
            return render_template("register.html", username=username, email=email, phone=phone)

        # if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", username):
        #     flash("Username must start with a letter and contain only letters, numbers, or underscores.", "warning")
        #     return render_template("register.html", username=username, email=email, phone=phone)
        if not re.match(r"^[A-Za-z]+(?: [A-Za-z]+){0,2}$", username):
            flash("Username must be 1 to 3 words, only letters, separated by a space.", "warning")
            return render_template("register.html", username=username, email=email, phone=phone)


        if not re.match(r"[^@]+@[^@]+\.[a-zA-Z]{2,}$", email):
            flash("Invalid email format.", "warning")
            return render_template("register.html", username=username, email=email, phone=phone)

        if User.query.filter_by(username=username).first():
            flash("Username already taken.", "warning")
            return render_template("register.html", username=username, email=email, phone=phone)

        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "warning")
            return redirect(url_for("login"))

        if User.query.filter_by(phone=phone).first():
            flash("Phone number already registered.", "warning")
            return render_template("register.html", username=username, email=email, phone=phone)

        if password != re_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html", username=username, email=email, phone=phone)

        if not is_strong_password(password):
            flash("Password must be at least 8 characters long and include uppercase, lowercase, number, and special character.", "warning")
            return render_template("register.html", username=username, email=email, phone=phone)

        new_user = User(username=username, email=email, phone=phone, pump_type=pump_type, pump_model=pump_model)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")  # 🔄 Changed from username to email
        password = request.form.get("password")

        user = User.query.filter_by(email=email).first()  # 🔄 Query by email

        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            # return redirect(url_for("login"))
            return render_template("login.html",email=email)

        session.permanent = True 
        session["user"] = user.id
        session["username"] = user.username
        flash("Logged in successfully.", "success")
        return redirect(url_for("index"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))



@app.route("/load_data")
def load_data():
    if "user" not in session:
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("login"))
    return render_template("load_data.html")


# --- Cart Route ---
@app.route("/cart", methods=["GET", "POST"])
def cart():
    if "user" not in session:
        flash("Please log in to view your cart.", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]
    cart_items = CartItem.query.filter_by(user_id=user_id).all()
    total = sum(item.subtotal for item in cart_items) if cart_items else 0

    # Collaborative Filtering recommendations only if cart has items
    cf_products = []
    if cart_items:
        cf_products = collaborative_filtering(user_id=user_id)
        session["cf_product_ids"] = [p.id for p in cf_products]

    if request.method == "POST":
        payment_method = request.form.get("payment_method")
        if not payment_method:
            flash("Please select a payment method.", "warning")
            return redirect(url_for("cart"))

        if not cart_items:
            flash("Your cart is empty.", "warning")
            return redirect(url_for("cart"))

        if payment_method == "cash":
            # Example: Collect customer info from form or defaults
            customer_name = request.form.get("customer_name", "Customer Name")
            phone_number = request.form.get("phone_number", "1234567890")
            address = request.form.get("address", "Customer Address")

            # Create order
            new_order = Order(
                user_id=user_id,
                customer_name=customer_name,
                phone_number=phone_number,
                address=address,
                total_amount=total,
                status="Paid",
                transaction_id=str(uuid.uuid4())
            )
            db.session.add(new_order)
            db.session.commit()

            # Add items and clear cart
            for item in cart_items:
                order_item = OrderItem(
                    order_id=new_order.id,
                    product_id=item.product_id,
                    quantity=item.quantity
                )
                db.session.add(order_item)
                db.session.delete(item)
            db.session.commit()

            flash(f"Order placed successfully! Total: Rs {total}", "success")
            return redirect(url_for("cart"))

        elif payment_method == "esewa":
            transaction_uuid = str(uuid.uuid4())
            total_amount = total
            signature = generate_signature(total_amount, transaction_uuid)

            form_fields = {
                "amount": total,
                "tax_amount": 0,
                "total_amount": total_amount,
                "transaction_uuid": transaction_uuid,
                "product_code": ESEWA_PRODUCT_CODE,
                "product_delivery_charge": 0,
                "product_service_charge": 0,
                "success_url": url_for("esewa_success", _external=True),
                "failure_url": url_for("esewa_failure", _external=True),
                "signed_field_names": "total_amount,transaction_uuid,product_code",
                "signature": signature
            }

            return render_template(
                "esewa_payment_redirect.html",
                form_fields=form_fields,
                payment_url=ESEWA_PAYMENT_URL
            )

        else:
            flash("Invalid payment method.", "danger")
            return redirect(url_for("cart"))

    return render_template("cart.html", cart_items=cart_items, total=total, cf_products=cf_products)


# @app.route("/add_to_cart/<int:product_id>", methods=["POST"])
# def add_to_cart(product_id):
#     if "user" not in session:
#         flash("Please log in to add items to the cart", "warning")
#         return redirect(url_for("login"))

#     user_id = session["user"]
#     product = Product.query.get(product_id)  # get product details
#     if not product:
#         flash("Product not found", "danger")
#         return redirect(url_for("home"))

#     existing_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()

#     if existing_item:
#         flash("Product is already in the cart", "warning")
#     else:
#         cart_item = CartItem(
#             user_id=user_id,
#             product_id=product_id,
#             product_name=product.name,  # set product name here
#             quantity=1
#         )
#         db.session.add(cart_item)
#         db.session.commit()
#         flash("Product added to cart", "success")

#     return redirect(url_for("cart"))

@app.route("/add_to_cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    if "user" not in session:
        flash("Please log in to add items to the cart", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]
    existing_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()
    
    product = Product.query.get(product_id)
    user = User.query.get(user_id)

    if existing_item:
        flash("Product is already in the cart", "warning")
    else:
        cart_item = CartItem(
            user_id=user_id,
            product_id=product_id,
            user_name=user.username,
            product_name=product.name,
            quantity=1,
            price=product.price
        )
        db.session.add(cart_item)
        db.session.commit()
        flash("Product added to cart", "success")

    return redirect(url_for("cart"))


@app.route("/update_quantity/<int:product_id>", methods=["POST"])
def update_quantity(product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    action = request.form.get('action')
    user_id = session["user"]
    cart_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()

    if cart_item:
        if action == "increase":
            cart_item.quantity += 1
        elif action == "decrease":
            cart_item.quantity -= 1
            if cart_item.quantity < 1:
                db.session.delete(cart_item)
                db.session.commit()
                return redirect(url_for("cart"))
        db.session.commit()

    return redirect(url_for("cart"))

@app.route("/remove_from_cart/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    user_id = session["user"]
    cart_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()

    if cart_item:
        db.session.delete(cart_item)
        db.session.commit()
        flash("Product removed from cart", "success")

    return redirect(url_for("cart"))

# --- Collaborative Filtering Function ---

# --- Checkout Route ---
@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    if "user" not in session:
        flash("Please login to proceed to checkout.", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]

    if request.method == "POST":
        customer_name = request.form.get("customer_name")
        phone_number = request.form.get("phone_number")
        address = request.form.get("address")

        if not customer_name or not phone_number or not address:
            flash("All fields are required.", "danger")
            return redirect(url_for("checkout"))

        cart_items = CartItem.query.filter_by(user_id=user_id).all()
        if not cart_items:
            flash("Your cart is empty.", "warning")
            return redirect(url_for("index"))

        amount = sum(item.product.price * item.quantity for item in cart_items)
        delivery_charge = 50
        service_charge = 50
        total_amount = amount + delivery_charge + service_charge
        transaction_uuid = str(uuid.uuid4())

        esewa = EsewaPayment(
            amount=amount,
            total_amount=total_amount,
            product_service_charge=service_charge,
            product_delivery_charge=delivery_charge,
            transaction_uuid=transaction_uuid,
        )
        form_html = esewa.generate_form()

        session["pending_order"] = {
            "customer_name": customer_name,
            "phone_number": phone_number,
            "address": address,
            "user_id": user_id,
            "total_amount": total_amount,
            "transaction_uuid": transaction_uuid,
        }

        return render_template("checkout.html", form_html=form_html)

    return render_template("checkout_form.html")


# --- Success Route ---
@app.route("/success")
def esewa_success():
    if "user" not in session:
        flash("You need to login.", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]

    # Example: collect customer info from a form or defaults
    customer_name = "Customer Name"  # replace with actual
    phone_number = "1234567890"      # replace with actual
    address = "Customer Address"      # replace with actual

    # Get all cart items for this user
    cart_items = CartItem.query.filter_by(user_id=user_id).all()
    if not cart_items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("index"))

    # Calculate total including delivery/service charges
    total_amount = sum(item.product.price * item.quantity for item in cart_items) + 50 + 50

    # Create new order
    new_order = Order(
        user_id=user_id,
        customer_name=customer_name,
        phone_number=phone_number,
        address=address,
        total_amount=total_amount,
        status="Paid",
        transaction_id=str(uuid.uuid4())  # use actual eSewa transaction ID if available
    )
    db.session.add(new_order)
    db.session.commit()

    # Add items to OrderItem and remove from cart
    for item in cart_items:
        order_item = OrderItem(
            order_id=new_order.id,
            product_id=item.product_id,
            quantity=item.quantity
        )
        db.session.add(order_item)
        db.session.delete(item)  # <-- removes item from cart
    db.session.commit()

    # Update Collaborative Filtering recommendations
    cf_products = collaborative_filtering(user_id=user_id)
    session["cf_product_ids"] = [p.id for p in cf_products]

    flash("✅ Payment successful! Your order has been placed.", "success")
    return redirect(url_for("index"))


# --- Failure Route ---
@app.route("/failure")
def esewa_failure():
    flash("❌ Payment failed. Please try again.", "danger")
    return redirect(url_for("checkout"))


RECOMMENDATION_MAP = {
    "sensor_00": {"label": "Vibration", "product": "Anti- vibration mount, Wearing Ring "},
    "sensor_04": {"label": "Temperature", "product": "Pump Cooler"},
    "sensor_06": {"label": "Pressure", "product": "Pressure relief valve"},
    "sensor_07": {"label": "Flow Rate", "product": "Flow regulator"},
    "sensor_08": {"label": "Sound Intensity", "product": "Acoustic Box"},
    "sensor_09": {"label": "Motor Current", "product": "Motor controller"},
    "sensor_10": {"label": "Position Sensor", "product": "Position calibration tool"},
    "sensor_11": {"label": "Oil Quality", "product": "Oil replacement kit"},
    "sensor_12": {"label": "Additional Vibration", "product": "Wearing Ring"},
}

# --- Predict Route ---
@app.route("/predict", methods=["POST"])
def predict():
    user = session.get("user")
    if user is None:
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("login"))
    user_id = user if isinstance(user, int) else user.get("id")

    data_dict = request.form.to_dict()
    columns_order = ['sensor_00', 'sensor_04', 'sensor_06', 'sensor_07',
                     'sensor_08', 'sensor_09', 'sensor_10', 'sensor_11', 'sensor_12']

    # --- Validate Inputs ---
    for col in columns_order:
        val = data_dict.get(col)
        if val is None or val == "":
            flash(f"Missing value for {col}.", "danger")
            return redirect(url_for("load_data"))
        try:
            float(val)
        except ValueError:
            flash(f"Invalid input for {col}.", "danger")
            return redirect(url_for("load_data"))

    # --- Build DataFrame ---
    data_list = [float(data_dict[col]) for col in columns_order]
    df = pd.DataFrame([data_list], columns=columns_order)

    # --- Random Forest Prediction ---
    df_scaled = SCALER.transform(df)
    rf_status = int(MODEL.predict(df_scaled)[0])
    rf_prob = MODEL.predict_proba(df_scaled)[0][1]

    # --- Rule-Based Thresholds ---
    SAFE_RANGES = {
        "sensor_00": {"label": "Vibration", "min": 0.5, "max": 2.5},
        "sensor_04": {"label": "Temperature", "min": 40, "max": 75},
        "sensor_06": {"label": "Pressure", "min": 50, "max": 150},
        "sensor_07": {"label": "Flow Rate", "min": 20, "max": 70},
        "sensor_08": {"label": "Sound Intensity", "min": 30, "max": 70},
        "sensor_09": {"label": "Motor Current", "min": 5, "max": 10},
        "sensor_10": {"label": "Position Sensor", "min": 50, "max": 120},
        "sensor_11": {"label": "Oil Quality", "min": 30, "max": 100},
        "sensor_12": {"label": "Additional Vibration", "min": 0.5, "max": 2.5},
    }

    risk_contributors = {}
    high_count = 0
    total_sensors = len(columns_order)

    for sensor, value in df.iloc[0].items():
        s = SAFE_RANGES[sensor]
        if (sensor == "sensor_11" and value < s["min"]) or (sensor != "sensor_11" and (value < s["min"] or value > s["max"])):
            level = "High"
            high_count += 1
        else:
            level = "Moderate"
        risk_contributors[sensor] = {"label": s["label"], "value": f"{value:.2f}", "level": level}

    rule_prob = high_count / total_sensors
    final_prob = 0.5 * rf_prob + 0.5 * rule_prob
    final_prob_percent = round(final_prob * 100, 2)
    failure = final_prob_percent >= 50

    prediction = {
        "failure": failure,
        "status": "Failure" if failure else "Healthy",
        "probability": final_prob_percent,
        "risk_contributors": risk_contributors
    }
    session["latest_prediction"] = prediction

    # --- Recommendations: CF + Rule-Based ---
    recommendations = []

    if failure:
        # Collaborative Filtering
        cf_products = collaborative_filtering(user_id=user_id)
        recommendations.extend(cf_products)

        # Rule-Based Recommendations
        rb_products = rule_based_recommendation(risk_contributors)
        recommendations.extend([p for p in rb_products if p not in recommendations])  # avoid duplicates

        # Fallback
        if not recommendations:
            recommendations = Product.query.limit(5).all()

    session["recommended_product_ids"] = [p.id for p in recommendations]

    return render_template(
        "result.html",
        prediction=prediction,
        recommended_products=recommendations
    )


# --- Collaborative Filtering Function ---
def collaborative_filtering(user_id, top_n=5):
    user_products = defaultdict(set)

    for item in CartItem.query.all():
        user_products[item.user_id].add(item.product_id)

    for order in Order.query.all():
        for item in order.items:
            user_products[order.user_id].add(item.product_id)

    if user_id not in user_products:
        return []

    target_products = user_products[user_id]
    similarity_scores = defaultdict(float)

    for other_user, products in user_products.items():
        if other_user == user_id:
            continue
        score = len(target_products & products) / max(len(target_products | products), 1)
        if score > 0:
            for p in products - target_products:
                similarity_scores[p] += score

    recommended_ids = sorted(similarity_scores, key=similarity_scores.get, reverse=True)[:top_n]
    return Product.query.filter(Product.id.in_(recommended_ids)).all()


# --- Rule-Based Recommendation Function ---
def rule_based_recommendation(risk_contributors, top_n=5):
    high_sensors = [s for s, info in risk_contributors.items() if info["level"] == "High"]
    products = []

    for sensor in high_sensors:
        product_names = RECOMMENDATION_MAP.get(sensor, {}).get("product", "")
        for name in product_names.split(","):
            p = Product.query.filter_by(name=name).first()
            if p and p not in products:
                products.append(p)
            if len(products) >= top_n:
                break
        if len(products) >= top_n:
            break
    return products

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    reviews = Review.query.filter_by(product_id=product.id).all()
    user_review = None
    if "user" in session:
        # Use username from session if storing name, or id if using id
        user_name = session.get("username")  # safer
        user_review = Review.query.filter_by(product_id=product.id, user_name=user_name).first()
    return render_template("product_detail.html", product=product, reviews=reviews, user_review=user_review)


@app.route("/product/<int:product_id>/review", methods=["POST"])
def add_review(product_id):
    if "user" not in session:
        flash("Please log in to submit a review.", "warning")
        return redirect(url_for("login"))

    product = Product.query.get_or_404(product_id)

    rating = int(request.form.get("rating", 0))
    comment = request.form.get("review", "").strip()
    user_name = session["username"]  # use string, not integer

    existing_review = Review.query.filter_by(product_id=product.id, user_name=user_name).first()
    if existing_review:
        existing_review.rating = rating
        existing_review.comment = comment
        flash("Your review has been updated.", "success")
    else:
        review = Review(product_id=product.id, user_name=user_name, rating=rating, comment=comment)
        db.session.add(review)
        flash("Your review has been added.", "success")

    db.session.commit()
    return redirect(url_for("product_detail", product_id=product.id))



# 
# @app.route("/predict", methods=["POST"])
# def predict():
#     # --- Step 1: Ensure user is logged in ---
#     if "user" not in session:
#         flash("Please log in to access this page.", "warning")
#         return redirect(url_for("login"))

#     data_dict = request.form.to_dict()

#     # --- Step 2: Define expected sensors ---
#     columns_order = [
#         'sensor_00', 'sensor_04', 'sensor_06', 'sensor_07',
#         'sensor_08', 'sensor_09', 'sensor_10', 'sensor_11',
#         'sensor_12'
#     ]

#     # --- Step 3: Validate inputs ---
#     for col in columns_order:
#         val = data_dict.get(col, "")
#         if val == "":
#             flash(f"Missing value for {col}.", "danger")
#             return redirect(url_for("load_data"))
#         try:
#             float(val)
#         except ValueError:
#             flash(f"Invalid input for {col}.", "danger")
#             return redirect(url_for("load_data"))

#     # --- Step 4: Build dataframe ---
#     data_list = [float(data_dict[col]) for col in columns_order]
#     df = pd.DataFrame([data_list], columns=columns_order)

#     # --- Step 5: Random Forest Prediction ---
#     df_scaled = SCALER.transform(df)
#     rf_status = int(MODEL.predict(df_scaled)[0])
#     rf_prob = MODEL.predict_proba(df_scaled)[0][1]  # probability of failure

#     # --- Step 6: Rule-based thresholds & risk contributors ---
#     SAFE_RANGES = {
#         "sensor_00": {"label": "Vibration", "min": 0.5, "max": 2.5},
#         "sensor_04": {"label": "Temperature", "min": 40, "max": 75},
#         "sensor_06": {"label": "Pressure", "min": 50, "max": 150},
#         "sensor_07": {"label": "Flow Rate", "min": 20, "max": 70},
#         "sensor_08": {"label": "Sound Intensity", "min": 30, "max": 70},
#         "sensor_09": {"label": "Motor Current", "min": 5, "max": 10},
#         "sensor_10": {"label": "Position Sensor", "min": 50, "max": 120},
#         "sensor_11": {"label": "Oil Quality", "min": 30, "max": 100},
#         "sensor_12": {"label": "Additional Vibration", "min": 0.5, "max": 2.5},
#     }

#     risk_contributors = {}
#     high_count = 0
#     total_sensors = len(columns_order)

#     for sensor, value in df.iloc[0].items():
#         s = SAFE_RANGES[sensor]
#         # Risk if value outside safe range (high or low)
#         if (sensor == "sensor_11" and value < s["min"]) or (sensor != "sensor_11" and (value < s["min"] or value > s["max"])):
#             level = "High"
#             high_count += 1
#         else:
#             level = "Moderate"

#         risk_contributors[sensor] = {
#             "label": s["label"],
#             "value": f"{value:.2f}",
#             "level": level
#         }

#     # --- Step 7: Compute rule-based probability ---
#     rule_prob = high_count / total_sensors

#     # --- Step 8: Combine RF + Rule-based probability ---
#     # You can adjust weights (here 50-50)
#     final_prob = 0.5 * rf_prob + 0.5 * rule_prob
#     final_prob_percent = round(final_prob * 100, 2)

#     # Determine final failure status
#     failure = final_prob_percent >= 50

#     # --- Step 9: Build prediction dict ---
#     prediction = {
#         "failure": failure,
#         "status": "Failure" if failure else "Healthy",
#         "probability": final_prob_percent,
#         "risk_contributors": risk_contributors
#     }

#     # --- Step 10: Build recommendations ---
#     recommendations = []
#     for sensor, detail in risk_contributors.items():
#         if detail["level"] == "High":
#             product_name = RECOMMENDATION_MAP.get(sensor, {}).get("product")
#             if product_name and product_name not in recommendations:
#                 recommendations.append(product_name)

#     prediction["recommendations"] = recommendations
#     session["latest_prediction"] = prediction

#     # --- Step 11: Filter recommended products for pump type/model ---
#     user_pump_type = data_dict.get("pump_type")
#     user_pump_model = data_dict.get("pump_model")
#     recommended_products = []

#     if failure and recommendations:
#         query = Product.query.filter(Product.name.in_(recommendations))
#         if user_pump_type:
#             query = query.filter(Product.pump_type == user_pump_type)
#         if user_pump_model:
#             query = query.filter(Product.pump_model == user_pump_model)
#         recommended_products = query.all()
#         session["recommended_product_ids"] = [p.id for p in recommended_products]

#     # --- Step 12: Render result page ---
#     return render_template(
#         "result.html",
#         prediction=prediction,
#         recommended_products=recommended_products
#     )

#correct

# @app.route("/predict", methods=["POST"])
# def predict():
#     # --- Step 1: Ensure user is logged in ---
#     user = session.get("user")
#     if user is None:
#         flash("Please log in to access this page.", "warning")
#         return redirect(url_for("login"))
#     user_id = user if isinstance(user, int) else user.get("id")

#     data_dict = request.form.to_dict()

#     # --- Step 2: Define expected sensors ---
#     columns_order = [
#         'sensor_00', 'sensor_04', 'sensor_06', 'sensor_07',
#         'sensor_08', 'sensor_09', 'sensor_10', 'sensor_11',
#         'sensor_12'
#     ]

#     # --- Step 3: Validate inputs ---
#     for col in columns_order:
#         val = data_dict.get(col)
#         if val is None or val == "":
#             flash(f"Missing value for {col}.", "danger")
#             return redirect(url_for("load_data"))
#         try:
#             float(val)
#         except ValueError:
#             flash(f"Invalid input for {col}.", "danger")
#             return redirect(url_for("load_data"))

#     # --- Step 4: Build dataframe ---
#     data_list = [float(data_dict[col]) for col in columns_order]
#     df = pd.DataFrame([data_list], columns=columns_order)

#     # --- Step 5: Random Forest Prediction ---
#     df_scaled = SCALER.transform(df)
#     rf_status = int(MODEL.predict(df_scaled)[0])
#     rf_prob = MODEL.predict_proba(df_scaled)[0][1]  # probability of failure

#     # --- Step 6: Rule-based thresholds & risk contributors ---
#     SAFE_RANGES = {
#         "sensor_00": {"label": "Vibration", "min": 0.5, "max": 2.5},
#         "sensor_04": {"label": "Temperature", "min": 40, "max": 75},
#         "sensor_06": {"label": "Pressure", "min": 50, "max": 150},
#         "sensor_07": {"label": "Flow Rate", "min": 20, "max": 70},
#         "sensor_08": {"label": "Sound Intensity", "min": 30, "max": 70},
#         "sensor_09": {"label": "Motor Current", "min": 5, "max": 10},
#         "sensor_10": {"label": "Position Sensor", "min": 50, "max": 120},
#         "sensor_11": {"label": "Oil Quality", "min": 30, "max": 100},
#         "sensor_12": {"label": "Additional Vibration", "min": 0.5, "max": 2.5},
#     }

#     risk_contributors = {}
#     high_count = 0
#     total_sensors = len(columns_order)

#     for sensor, value in df.iloc[0].items():
#         s = SAFE_RANGES[sensor]
#         if (sensor == "sensor_11" and value < s["min"]) or (sensor != "sensor_11" and (value < s["min"] or value > s["max"])):
#             level = "High"
#             high_count += 1
#         else:
#             level = "Moderate"

#         risk_contributors[sensor] = {
#             "label": s["label"],
#             "value": f"{value:.2f}",
#             "level": level
#         }

#     # --- Step 7: Compute rule-based probability ---
#     rule_prob = high_count / total_sensors

#     # --- Step 8: Combine RF + Rule-based probability ---
#     final_prob = 0.5 * rf_prob + 0.5 * rule_prob
#     final_prob_percent = round(final_prob * 100, 2)
#     failure = final_prob_percent >= 50

#     # --- Step 9: Build prediction dict ---
#     prediction = {
#         "failure": failure,
#         "status": "Failure" if failure else "Healthy",
#         "probability": final_prob_percent,
#         "risk_contributors": risk_contributors
#     }
#     session["latest_prediction"] = prediction

#     # --- Step 10: Collaborative Filtering Recommendations ---
#     recommendations = []
#     if failure:
#         recommendations = collaborative_filtering(user_id=user_id)
#     session["recommended_product_ids"] = [p.id for p in recommendations]

#     # --- Step 11: Render result page ---
#     return render_template(
#         "result.html",
#         prediction=prediction,
#         recommended_products=recommendations
#     )



# def collaborative_filtering(user_id, top_n=5):
#     user_products = defaultdict(set)

#     # Build user-product mapping from cart items
#     for item in CartItem.query.all():
#         user_products[item.user_id].add(item.product_id)
#     # Include purchased products
#     for order in Order.query.all():
#         for item in order.items:
#             user_products[order.user_id].add(item.product_id)

#     if user_id not in user_products:
#         return []

#     target_products = user_products[user_id]
#     similarity_scores = defaultdict(float)

#     for other_user, products in user_products.items():
#         if other_user == user_id:
#             continue
#         # Jaccard similarity
#         score = len(target_products & products) / max(len(target_products | products), 1)
#         if score > 0:
#             for p in products - target_products:
#                 similarity_scores[p] += score

#     recommended_ids = sorted(similarity_scores, key=similarity_scores.get, reverse=True)[:top_n]
#     return Product.query.filter(Product.id.in_(recommended_ids)).all()
# # 
# 


@app.route("/download_prediction_result")
def download_prediction_result():
    prediction = session.get("last_prediction")

    if not prediction:
        return "No prediction available", 404

    # Flattened format for CSV
    output = StringIO()
    fieldnames = ["Sensor", "Label", "Value", "Level", "Failure", "Probability"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    for sensor, detail in prediction["risk_contributors"].items():
        writer.writerow({
            "Sensor": sensor,
            "Label": detail["label"],
            "Value": detail["value"],
            "Level": detail["level"],
            "Failure": "Yes" if prediction["failure"] else "No",
            "Probability": prediction["probability"]
        })

    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = "attachment; filename=prediction_result.csv"
    response.headers["Content-type"] = "text/csv"
    return response
    



if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=5000, debug=True)



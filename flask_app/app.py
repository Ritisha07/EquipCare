import pandas as pd
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from joblib import load
import numpy as np
from flask import Flask, request, render_template, session, send_file, redirect, url_for, flash
from flask_session import Session
from werkzeug.security import generate_password_hash, check_password_hash
from tempfile import mkdtemp
import os
import re
from flask_sqlalchemy import SQLAlchemy
import io
from flask import Flask, render_template, request, redirect, url_for
import hmac
import hashlib, uuid
import base64
from flask_migrate import Migrate
import warnings
import uuid
from datetime import timedelta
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

class CartItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Integer, default=1)

    user = db.relationship("User", backref="cart_items")
    product = db.relationship("Product")

    @property
    def subtotal(self):
        return self.product.price * self.quantity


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

with app.app_context():
    db.create_all()
    

def generate_signature(total_amount, transaction_uuid, product_code="EPAYTEST", key="8gBm/:&EnhH.1/q"):
    message = f"total_amount={total_amount},transaction_uuid={transaction_uuid},product_code={product_code}"
    hmac_sha256 = hmac.new(key.encode('utf-8'), message.encode('utf-8'), hashlib.sha256)
    digest = hmac_sha256.digest()
    signature = base64.b64encode(digest).decode('utf-8')
    return signature


@app.route("/")
def index():
    if not Product.query.first():
        sample_products = [
            Product(name="Bearing", description="Enables rotation or linear motion.", image="images/pump3.png", price=299.99),
            Product(name="Impeller", description="Transfers energy from motor to fluid.", image="images/pump3.png", price=450.00)
        ]
        db.session.add_all(sample_products)
        db.session.commit()

    products = Product.query.all()
    latest_prediction = session.get('latest_prediction')
    product_ids = session.get("recommended_product_ids", [])


    # ✅ Always define this to avoid NameError
    recommended_products = []

    if latest_prediction and 'recommendations' in latest_prediction:
        recommended_products = Product.query.filter(
            Product.name.in_(latest_prediction['recommendations'])
        ).all()

    
    return render_template(
        "landing.html",
        products=products,
        latest_prediction=latest_prediction,
        recommended_products=recommended_products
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

        new_user = User(username=username, email=email, phone=phone)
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
        return redirect(url_for("load_data"))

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

@app.route("/cart", methods=["GET", "POST"])
def cart():
    if "user" not in session:
        flash("Please log in to view your cart.", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]
    cart_items = CartItem.query.filter_by(user_id=user_id).all()

    total = int(sum(item.subtotal for item in cart_items)) if cart_items else 0

    if request.method == "POST":
        payment_method = request.form.get("payment_method")

        if not payment_method:
            flash("Please select a payment method.", "warning")
            return redirect(url_for("cart"))

        if payment_method == "cash":
            # Handle cash payment
            for item in cart_items:
                db.session.delete(item)
            db.session.commit()
            flash(f"Order placed successfully! Total: Rs {total}", "success")
            return redirect(url_for("cart"))

        elif payment_method == "esewa":
            # Redirect to eSewa
            if not cart_items:
                flash("Your cart is empty.", "warning")
                return redirect(url_for("cart"))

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

            return render_template("esewa_payment_redirect.html", form_fields=form_fields, payment_url=ESEWA_PAYMENT_URL)

        else:
            flash("Invalid payment method.", "danger")
            return redirect(url_for("cart"))

    # Always render cart template, even if empty
    return render_template("cart.html", cart_items=cart_items, total=total)

@app.route("/add_to_cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    if "user" not in session:
        flash("Please log in to add items to the cart", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]
    existing_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()

    if existing_item:
        flash("Product is already in the cart", "warning")
    else:
        cart_item = CartItem(user_id=user_id, product_id=product_id, quantity=1)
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



@app.route('/checkout')
def checkout():
    amount = 1000
    delivery_charge = 50
    service_charge = 50
    total_amount = amount + delivery_charge + service_charge
    transaction_uuid = str(uuid.uuid4())
    product_code = "EPAYTEST"
    secret_key = "8gBm/:&EnhH.1/q"

    # ✅ Generate base64 signature
    signature = generate_signature(total_amount, transaction_uuid, product_code, secret_key)

    # ✅ Prepare form data to render in template
    form_fields = {
        "amount": amount,
        "tax_amount": 0,
        "total_amount": total_amount,
        "transaction_uuid": transaction_uuid,
        "product_code": product_code,
        "product_delivery_charge": delivery_charge,
        "product_service_charge": service_charge,
        "success_url": "http://localhost:5000/success/",
        "failure_url": "http://localhost:5000/failure/",
        "signed_field_names": "total_amount,transaction_uuid,product_code",
        "signature": signature
    }

    return render_template("checkout.html", form_fields=form_fields)

@app.route("/success")
def esewa_success():
    if "user" not in session:
        flash("You need to login.", "warning")
        return redirect(url_for("login"))

    user_id = session["user"]

    # ✅ Clear cart after successful payment
    CartItem.query.filter_by(user_id=user_id).delete()
    db.session.commit()

    flash("✅ Payment successful! Thank you.", "success")
    return redirect(url_for("index"))  # or your homepage route

@app.route("/failure")
def esewa_failure():
    flash("❌ Payment failed. Please try again.", "danger")
    return redirect(url_for("cart"))  # back to cart or relevant page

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

@app.route("/predict", methods=["POST"])
def predict():
    if "user" not in session:
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("login"))

    data_dict = request.form.to_dict()

    # Define the expected sensor columns in correct order
    columns_order = [
        'sensor_00', 'sensor_04', 'sensor_06', 'sensor_07', 'sensor_08',
        'sensor_09', 'sensor_10', 'sensor_11', 'sensor_12'
    ]

    # Check if all expected inputs are present and valid numeric
    for col in columns_order:
        val = data_dict.get(col, "")
        if val == "":
            flash(f"Missing value for {col}. Please enter all sensor readings.", "danger")
            return redirect(url_for("load_data"))
        # Check if the value is a valid number
        try:
            float(val)
        except ValueError:
            flash(f"Invalid numeric input for {col}.", "danger")
            return redirect(url_for("load_data"))

    # Build DataFrame with ordered columns
    data_list = [float(data_dict[col]) for col in columns_order]
    df = pd.DataFrame([data_list], columns=columns_order)

    # Scale data using your pre-fitted scaler
    df_scaled = SCALER.transform(df)

    # Predict and get probabilities
    y = MODEL.predict(df_scaled)
    prob = MODEL.predict_proba(df_scaled)

    status = int(y[0])
    proba = prob[0][1]

    prediction = {
        "failure": status == 1,
        "probability": round(proba * 100, 2),
        "risk_contributors": {}
    }

    THRESHOLDS = {
        "sensor_00": {"label": "Vibration", "threshold": 2.5},
        "sensor_04": {"label": "Temperature", "threshold": 75},
        "sensor_06": {"label": "Pressure", "threshold": 150},
        "sensor_07": {"label": "Flow Rate", "threshold": 70},
        "sensor_08": {"label": "Sound Intensity", "threshold": 70},
        "sensor_09": {"label": "Motor Current", "threshold": 10},
        "sensor_10": {"label": "Position Sensor", "threshold": 120},
        "sensor_11": {"label": "Oil Quality", "threshold": 30},
        "sensor_12": {"label": "Additional Vibration", "threshold": 2.5},
    }

    # Determine risk levels
    for col, value in df.iloc[0].items():
        if col in THRESHOLDS:
            th = THRESHOLDS[col]
            level = "High" if (
                (col == "sensor_11" and value < th["threshold"]) or
                (col != "sensor_11" and value > th["threshold"])
            ) else "Moderate"
            prediction["risk_contributors"][col] = {
                "label": th["label"],
                "value": f"{value:.2f}",
                "level": level
            }

    # Build recommendations based on high-risk sensors
    recommendations = []
    for sensor, detail in prediction["risk_contributors"].items():
        if detail["level"] == "High":
            product_name = RECOMMENDATION_MAP.get(sensor, {}).get("product")
            if product_name and product_name not in recommendations:
                recommendations.append(product_name)

    prediction["recommendations"] = recommendations
    session['latest_prediction'] = prediction

    # Store recommended product IDs for homepage display
    recommended_products = []
    session["recommended_product_ids"] = []

    if recommendations:
        recommended_products = Product.query.filter(Product.name.in_(recommendations)).all()
        if recommended_products:
            session["recommended_product_ids"] = [p.id for p in recommended_products]
        else:
            flash("No matching recommended products found in the system.", "warning")
    else:
        flash("No high-risk contributors found.", "info")
    
    session["last_prediction"] = prediction

    # Stay on the same page with prediction results
    # return render_template("load_data.html", prediction=prediction, recommended_products=recommended_products)
    return render_template("result.html", prediction=prediction)

from flask import make_response
from io import StringIO
import csv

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
    




# @app.route("/predict", methods=["POST"])
# def predict():
#     if "user" not in session:
#         flash("Please log in to access this page.", "warning")
#         return redirect(url_for("login"))

#     data_dict = request.form.to_dict()

#     # List of sensor columns in correct order
#     sensor_columns = [
#         'sensor_00', 'sensor_04', 'sensor_06', 'sensor_07', 'sensor_08',
#         'sensor_09', 'sensor_10', 'sensor_11', 'sensor_12'
#     ]

#     # Validate sensor inputs
#     for col in sensor_columns:
#         val = data_dict.get(col, "")
#         if val == "":
#             flash(f"Missing value for {col}. Please enter all sensor readings.", "danger")
#             return redirect(url_for("load_data"))
#         try:
#             float(val)
#         except ValueError:
#             flash(f"Invalid numeric input for {col}.", "danger")
#             return redirect(url_for("load_data"))

#     # Validate categorical inputs
#     pump_type = data_dict.get("pump_type", None)
#     pump_model = data_dict.get("pump_model", None)
#     if pump_type is None or pump_model is None:
#         flash("Pump type and model must be selected.", "danger")
#         return redirect(url_for("load_data"))

#     # Convert sensors to float list
#     sensor_values = [float(data_dict[col]) for col in sensor_columns]

#     # Encode categorical features using your loaded encoders
#     try:
#         pump_type_encoded = pump_type_encoder.transform([pump_type])  # numpy array of shape (1,)
#         pump_model_encoded = pump_model_encoder.transform([pump_model])  # numpy array of shape (1,)
#     except Exception as e:
#         flash(f"Error encoding categorical features: {str(e)}", "danger")
#         return redirect(url_for("load_data"))

#     # Combine sensor data + encoded categorical features into one feature vector
#     import numpy as np
#     input_features = np.concatenate([
#         sensor_values,
#         pump_type_encoded,  # array with shape (1,)
#         pump_model_encoded  # array with shape (1,)
#     ]).reshape(1, -1)  # reshape to (1, num_features)

#     # Scale the combined features
#     input_scaled = SCALER.transform(input_features)

#     # Predict using your model
#     y = MODEL.predict(input_scaled)
#     prob = MODEL.predict_proba(input_scaled)

#     status = int(y[0])
#     proba = prob[0][status]

#     prediction = {
#         "failure": status == 1,
#         "probability": round(proba * 100, 2),
#         "risk_contributors": {}
#     }

#     # Your existing thresholds logic
#     THRESHOLDS = {
#         "sensor_00": {"label": "Vibration", "threshold": 2.5},
#         "sensor_04": {"label": "Temperature", "threshold": 75},
#         "sensor_06": {"label": "Pressure", "threshold": 150},
#         "sensor_07": {"label": "Flow Rate", "threshold": 70},
#         "sensor_08": {"label": "Sound Intensity", "threshold": 70},
#         "sensor_09": {"label": "Motor Current", "threshold": 10},
#         "sensor_10": {"label": "Position Sensor", "threshold": 120},
#         "sensor_11": {"label": "Oil Quality", "threshold": 30},
#         "sensor_12": {"label": "Additional Vibration", "threshold": 2.5},
#     }

#     # Map back sensor values for risk contributors
#     # Since input_features is combined, risk contributors use only sensor part:
#     for i, col in enumerate(sensor_columns):
#         value = sensor_values[i]
#         if col in THRESHOLDS:
#             th = THRESHOLDS[col]
#             level = "High" if (
#                 (col == "sensor_11" and value < th["threshold"]) or
#                 (col != "sensor_11" and value > th["threshold"])
#             ) else "Moderate"
#             prediction["risk_contributors"][col] = {
#                 "label": th["label"],
#                 "value": f"{value:.2f}",
#                 "level": level
#             }

#     # Build recommendations based on high-risk sensors
#     recommendations = []
#     for sensor, detail in prediction["risk_contributors"].items():
#         if detail["level"] == "High":
#             product_name = RECOMMENDATION_MAP.get(sensor, {}).get("product")
#             if product_name and product_name not in recommendations:
#                 recommendations.append(product_name)

#     prediction["recommendations"] = recommendations
#     session['latest_prediction'] = prediction

#     # Store recommended product IDs for homepage display
#     recommended_products = []
#     session["recommended_product_ids"] = []

#     if recommendations:
#         recommended_products = Product.query.filter(Product.name.in_(recommendations)).all()
#         if recommended_products:
#             session["recommended_product_ids"] = [p.id for p in recommended_products]
#         else:
#             flash("No matching recommended products found in the system.", "warning")
#     else:
#         flash("No high-risk contributors found.", "info")

#     # Return prediction page with results
#     return render_template("load_data.html", prediction=prediction, recommended_products=recommended_products)


# @app.route("/multi_predict", methods=["POST"])
# def multi_predict():
#     if "user" not in session:
#         flash("Please log in to access this page.", "warning")
#         return redirect(url_for("login"))
#     file = request.files.get("test_file")

#     if not file or not file.filename.endswith("csv"):
#         return render_template("load_data.html", type="danger", message="Please upload a valid CSV file.")

#     file_path = os.path.join("test", file.filename)
#     file.save(file_path)

#     try:
#         data = pd.read_csv(file_path)
#     except pd.errors.ParserError:
#         os.remove(file_path)
#         return render_template("load_data.html", type="danger", message="Unable to parse the CSV file.")

#     missing_sensors = [sensor for sensor in FINAL_SENSORS if sensor not in data.columns]
#     if missing_sensors:
#         os.remove(file_path)
#         return render_template("load_data.html", type="danger", message=f"File is missing the following sensors: {', '.join(missing_sensors)}")

#     data_df = data[FINAL_SENSORS].fillna(-1).astype(float)
#     X = SCALER.transform(data_df)
#     status = MODEL.predict(X)
#     probability = MODEL.predict_proba(X)

#     status_list = []
#     probability_list = []

#     for pred, pro in zip(status, probability):
#         y = int(pred)
#         p = pro[y]
#         status_list.append(y)
#         probability_list.append(p)

#     data_df["prediction"] = status_list
#     data_df["probability"] = probability_list

#     session["data_df"] = data_df.to_csv(index=False, header=True, sep=";")
#     os.remove(file_path)

#     if data_df.shape[0] == 1:
#         y, p = status_list[0], probability_list[0]
#         if y == 0:
#             return render_template("load_data.html", type="success", message=f"Pump will be okay with probability {round(p, 3)}")
#         else:
#             return render_template("load_data.html", type="danger", message=f"Pump is going to fail with probability {round(p, 3)}")
#     else:
#         return render_template("load_data.html", type="primary", message="Bulk prediction completed. Ready for download.")

# @app.route("/download", methods=["POST"])
# def download():
#     if "user" not in session:
#         flash("Please log in to access this page.", "warning")
#         return redirect(url_for("login"))
#     if "data_df" in session:
#         csv = session["data_df"]
#         buf_str = io.StringIO(csv)
#         buf_byt = io.BytesIO(buf_str.read().encode("utf-8"))
#         session.clear()
#         return send_file(
#             buf_byt,
#             mimetype="text/csv",
#             as_attachment=True,
#             download_name="prediction.csv",
#         )
#     else:
#         return render_template("load_data.html", type="danger", message="No data available to download.")




if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=5000, debug=True)



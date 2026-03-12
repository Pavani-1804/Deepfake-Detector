from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import secrets
import datetime
import mysql.connector
from mysql.connector import pooling

app = Flask(__name__)
CORS(app)

# ---------------------------
# SQLITE DATABASE (Users)
# ---------------------------
DATABASE = "users.db"
EMAIL_ADDRESS = "n210128@rguktn.ac.in"  # ← change this
EMAIL_PASSWORD = "vlpkzlwxzxqxbliw"     # ← use App Password if Gmail
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

def init_db():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # create users table if it doesn't exist
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # add optional columns if they don't already exist
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN reset_token TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN reset_token_expiry TEXT")
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()

init_db()

# ---------------------------
# MYSQL DATABASE (Reviews)
# ---------------------------
dbconfig = {
    "host": "localhost",
    "user": "root",            # your MySQL username
    "password": "WJ28@krhps",  # your MySQL password
    "database": "reviews_db"
}

pool = mysql.connector.pooling.MySQLConnectionPool(
    pool_name="reviewpool",
    pool_size=5,
    **dbconfig
)

# ---------------------------
# REVIEWS ROUTES
# ---------------------------

# Get all reviews
@app.route("/reviews", methods=["GET"])
def get_reviews():
    conn = pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM reviews ORDER BY created_at DESC")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify(rows)

# Add a review
@app.route("/reviews", methods=["POST"])
def add_review():
    data = request.get_json()
    name = data.get("name")
    review = data.get("review")
    rating = data.get("rating")
    
    if not name or not review or not rating:
        return jsonify({"error": "Missing fields"}), 400

    conn = pool.get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO reviews (name, review, rating) VALUES (%s, %s, %s)",
        (name, review, rating)
    )
    conn.commit()
    review_id = cursor.lastrowid
    cursor.close()
    conn.close()

    return jsonify({
        "id": review_id,
        "name": name,
        "review": review,
        "rating": rating,
        "created_at": datetime.datetime.now().isoformat()
    })

# ---------------------------
# SIGNUP ROUTE
# ---------------------------
@app.route("/signup", methods=["POST"])
def signup():
    data = request.get_json()
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")

    if not name or not email or not password:
        return jsonify({"success": False, "error": "All fields required"})

    hashed_password = generate_password_hash(password)

    try:
        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            (name, email, hashed_password)
        )
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "error": "Email already exists"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

# ---------------------------
# LOGIN ROUTE
# ---------------------------
@app.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({
            "success": False,
            "error": "missing_fields",
            "message": "Email and password are required"
        }), 400

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT password FROM users WHERE email = ?",
        (email,)
    )
    user = cursor.fetchone()
    conn.close()

    if user is None:
        return jsonify({
            "success": False,
            "error": "email_not_found",
            "message": "No account found with this email"
        }), 401

    if check_password_hash(user[0], password):
        return jsonify({"success": True}), 200
    else:
        return jsonify({
            "success": False,
            "error": "invalid_password",
            "message": "Incorrect password"
        }), 401

# ---------------------------
# FORGOT PASSWORD ROUTE
# ---------------------------
@app.route("/forgot-password", methods=["POST"])
def forgot_password():
    data = request.get_json()
    email = data.get("email")

    if not email:
        return jsonify({"success": False, "message": "Email is required"}), 400

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
    user = cursor.fetchone()

    if not user:
        conn.close()
        return jsonify({"success": True, "message": "If an account exists, a reset link has been sent."})

    reset_token = secrets.token_urlsafe(32)
    expiry = datetime.datetime.now() + datetime.timedelta(hours=1)

    cursor.execute(
        "UPDATE users SET reset_token = ?, reset_token_expiry = ? WHERE email = ?",
        (reset_token, expiry, email)
    )
    conn.commit()
    conn.close()

    reset_link = f"http://localhost:5173/reset-password?token={reset_token}&email={email}"
    msg = MIMEMultipart()
    msg['From'] = EMAIL_ADDRESS
    msg['To'] = email
    msg['Subject'] = "DeepReveal - Password Reset Request"
    body = f"""
    Hello,

    You requested a password reset for your DeepReveal account.

    Click the link below to reset your password (valid for 1 hour):
    {reset_link}

    If you didn't request this, ignore this email.

    Regards,
    DeepReveal Team
    """
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        return jsonify({"success": True, "message": "Reset link sent to your email."})
    except Exception as e:
        print("Email error:", e)
        return jsonify({"success": False, "message": "Failed to send email. Try again later."}), 500

# ---------------------------
# RESET PASSWORD ROUTE
# ---------------------------
@app.route("/reset-password", methods=["POST"])
def reset_password():
    data = request.get_json()
    token = data.get("token")
    email = data.get("email")
    new_password = data.get("new_password")

    if not all([token, email, new_password]):
        return jsonify({"success": False, "message": "All fields required"}), 400

    if len(new_password) < 6:
        return jsonify({"success": False, "message": "Password must be at least 6 characters"}), 400

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT reset_token_expiry FROM users WHERE email = ? AND reset_token = ?",
        (email, token)
    )
    result = cursor.fetchone()

    if not result:
        conn.close()
        return jsonify({"success": False, "message": "Invalid or expired token"}), 400

    expiry = datetime.datetime.strptime(result[0], "%Y-%m-%d %H:%M:%S.%f")
    if datetime.datetime.now() > expiry:
        conn.close()
        return jsonify({"success": False, "message": "Reset token has expired"}), 400

    hashed_pw = generate_password_hash(new_password)
    cursor.execute(
        "UPDATE users SET password = ?, reset_token = NULL, reset_token_expiry = NULL WHERE email = ?",
        (hashed_pw, email)
    )
    conn.commit()
    conn.close()

    return jsonify({"success": True, "message": "Password reset successfully. Please login."})

# ---------------------------
# CONTACT ROUTE
# ---------------------------
@app.route("/contact", methods=["POST"])
def contact():
    data = request.get_json()
    name = data.get("name")
    email = data.get("email")
    message = data.get("message")

    if not all([name, email, message]):
        return jsonify({"success": False, "message": "All fields are required"}), 400

    msg = MIMEMultipart()
    msg['From'] = EMAIL_ADDRESS
    msg['To'] = EMAIL_ADDRESS
    msg['Reply-To'] = email
    msg['Subject'] = f"New Contact Form Message from {name}"
    body = f"""
    Hello,

    You have a new contact form message:

    Name: {name}
    Email: {email}
    Message: {message}

    Regards,
    DeepReveal Team
    """
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        return jsonify({"success": True, "message": "Message sent successfully."})
    except Exception as e:
        print("Email error:", e)
        return jsonify({"success": False, "message": "Failed to send email. Try again later."}), 500

# ---------------------------
# RUN SERVER
# ---------------------------
if __name__ == "__main__":
    app.run(port=5002, debug=True)
from flask import Flask, render_template, request, redirect, url_for, session, flash
import os
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "change-this-to-a-random-string"  # needed for sessions

UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DATABASE = "cns_mechanics.db"

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                machine TEXT NOT NULL,
                problem TEXT NOT NULL,
                location TEXT,
                photo TEXT,
                claimed_by TEXT,
                status TEXT DEFAULT 'Open',
                user_id INTEGER,
                mechanic_id INTEGER
            )
        """)
        conn.commit()

init_db()

@app.route("/")
def home():
    return render_template("index.html")

# ---------- Auth ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        role = request.form.get("role")

        if not username or not password or role not in ("customer", "mechanic"):
            flash("Please fill out all fields.")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)

        try:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                    (username, password_hash, role)
                )
                conn.commit()
            flash("Account created. Please log in.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already taken.")
            return redirect(url_for("register"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        with get_db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            flash("Logged in successfully.")
            return redirect(url_for("home"))
        else:
            flash("Invalid username or password.")

    return render_template("login.html")
    
@app.route("/edit/<int:job_id>", methods=["GET", "POST"])
def edit_job(job_id):
    if "user_id" not in session or session.get("role") != "customer":
        flash("Please log in as a customer.")
        return redirect(url_for("login"))

    with get_db() as conn:
        job = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, session["user_id"])
        ).fetchone()

        if not job:
            flash("Job not found or you don't have permission.")
            return redirect(url_for("my_jobs"))

        if request.method == "POST":
            machine = request.form.get("machine")
            problem = request.form.get("problem")
            location = request.form.get("location")

            photo_filename = job["photo"]  # keep old photo by default

            if "photo" in request.files:
                photo = request.files["photo"]
                if photo.filename != "":
                    # Delete old photo if it exists
                    if job["photo"]:
                        old_path = os.path.join(app.config["UPLOAD_FOLDER"], job["photo"])
                        if os.path.exists(old_path):
                            os.remove(old_path)
                    # Save new photo
                    filename = secure_filename(photo.filename)
                    photo.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
                    photo_filename = filename

            if machine and problem:
                conn.execute(
                    """UPDATE jobs 
                       SET machine = ?, problem = ?, location = ?, photo = ? 
                       WHERE id = ?""",
                    (machine, problem, location or "Not specified", photo_filename, job_id)
                )
                conn.commit()
                flash("Job updated.")
                return redirect(url_for("my_jobs"))

    return render_template("edit_job.html", job=job)

@app.route("/delete/<int:job_id>", methods=["POST"])
def delete_job(job_id):
    if "user_id" not in session:
        flash("Please log in.")
        return redirect(url_for("login"))

    with get_db() as conn:
        # Only the customer who posted the job can delete it
        job = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, session["user_id"])
        ).fetchone()

        if job:
            # Optional: delete the photo file if it exists
            if job["photo"]:
                photo_path = os.path.join(app.config["UPLOAD_FOLDER"], job["photo"])
                if os.path.exists(photo_path):
                    os.remove(photo_path)

            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            conn.commit()
            flash("Job deleted.")
        else:
            flash("You can only delete your own jobs.")

    return redirect(url_for("my_jobs"))

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.")
    return redirect(url_for("home"))

# ---------- Jobs ----------
@app.route("/jobs")
def jobs_page():
    with get_db() as conn:
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE claimed_by IS NULL AND (status IS NULL OR status != 'Complete') ORDER BY id DESC"
        ).fetchall()
    return render_template("jobs.html", jobs=jobs)

@app.route("/my-jobs")
def my_jobs():
    if "user_id" not in session or session.get("role") != "customer":
        flash("Please log in as a customer.")
        return redirect(url_for("login"))

    with get_db() as conn:
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE user_id = ? ORDER BY id DESC",
            (session["user_id"],)
        ).fetchall()
    return render_template("my_jobs.html", jobs=jobs)

@app.route("/post", methods=["GET", "POST"])
def post_job():
    if "user_id" not in session or session.get("role") != "customer":
        flash("Please log in as a customer to post a job.")
        return redirect(url_for("login"))

    if request.method == "POST":
        machine = request.form.get("machine")
        problem = request.form.get("problem")
        location = request.form.get("location")

        photo_filename = None
        if "photo" in request.files:
            photo = request.files["photo"]
            if photo.filename != "":
                filename = secure_filename(photo.filename)
                photo.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
                photo_filename = filename

        if machine and problem:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO jobs (machine, problem, location, photo, user_id, status) VALUES (?, ?, ?, ?, ?, 'Open')",
                    (machine, problem, location or "Not specified", photo_filename, session["user_id"])
                )
                conn.commit()
            return redirect(url_for("my_jobs"))

    return render_template("post.html")

@app.route("/pick/<int:job_id>", methods=["POST"])
def pick_job(job_id):
    if "user_id" not in session or session.get("role") != "mechanic":
        flash("Please log in as a mechanic to pick a job.")
        return redirect(url_for("login"))

    with get_db() as conn:
        conn.execute(
            "UPDATE jobs SET claimed_by = ?, mechanic_id = ?, status = 'Claimed' WHERE id = ? AND claimed_by IS NULL",
            (session["username"], session["user_id"], job_id)
        )
        conn.commit()
    return redirect(url_for("jobs_page"))

@app.route("/picked-jobs")
def picked_jobs():
    if "user_id" not in session or session.get("role") != "mechanic":
        flash("Please log in as a mechanic.")
        return redirect(url_for("login"))

    with get_db() as conn:
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE mechanic_id = ? ORDER BY id DESC",
            (session["user_id"],)
        ).fetchall()
    return render_template("picked_jobs.html", jobs=jobs)

@app.route("/complete/<int:job_id>", methods=["POST"])
def complete_job(job_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    with get_db() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'Complete' WHERE id = ?",
            (job_id,)
        )
        conn.commit()
    return redirect(request.referrer or url_for("jobs_page"))

if __name__ == "__main__":
    app.run(debug=True)


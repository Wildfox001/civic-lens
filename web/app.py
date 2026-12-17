from __future__ import annotations

import csv
import io
import os
import re
from contextlib import contextmanager
from datetime import datetime

import mysql.connector
from flask import Flask, Response, flash, jsonify, redirect, render_template, request, url_for
from mysql.connector import Error

for env_line in open(os.path.join(os.path.dirname(__file__), ".env"), encoding="utf-8") if os.path.exists(os.path.join(os.path.dirname(__file__), ".env")) else []:
    env_line = env_line.strip()
    if env_line and not env_line.startswith("#") and "=" in env_line:
        env_key, env_value = env_line.split("=", 1)
        env_key = env_key.strip()
        env_value = env_value.strip().strip(chr(34))
        if not os.environ.get(env_key):
            os.environ[env_key] = env_value
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "civic-lens-local-development-key")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "bengaluru_civic_complaints_demo"),
    "connection_timeout": 5,
}


@contextmanager
def db_cursor(dictionary=True):
    connection = mysql.connector.connect(**DB_CONFIG)
    cursor = connection.cursor(dictionary=dictionary)
    try:
        yield connection, cursor
    finally:
        cursor.close()
        connection.close()


def lookup_data():
    with db_cursor() as (_, cur):
        cur.execute("SELECT ward_id, ward_title FROM Wards ORDER BY ward_title")
        wards = cur.fetchall()
        cur.execute("SELECT category_id, category_title FROM Categories ORDER BY category_title")
        categories = cur.fetchall()
        cur.execute("SELECT sub_category_id, sub_category_title, category_id FROM SubCategories ORDER BY sub_category_title")
        subcategories = cur.fetchall()
        cur.execute("SELECT civic_agency_id, civic_agency_title FROM CivicAgencies ORDER BY civic_agency_title")
        agencies = cur.fetchall()
        cur.execute("SELECT status_id, status_title FROM ComplaintStatuses ORDER BY status_id")
        statuses = cur.fetchall()
    return wards, categories, subcategories, agencies, statuses


def complaint_form_data():
    wards, categories, subcategories, agencies, statuses = lookup_data()
    return {"wards": wards, "categories": categories, "subcategories": subcategories,
            "agencies": agencies, "statuses": statuses}


def read_complaint_form():
    fields = ("created_at", "ward_id", "sub_category_id", "civic_agency_id", "status_id",
              "title", "description", "location", "address", "latitude", "longitude")
    data = {name: request.form.get(name, "").strip() for name in fields}
    required = ("created_at", "ward_id", "sub_category_id", "civic_agency_id", "status_id", "title", "description", "latitude", "longitude")
    if any(not data[name] for name in required):
        raise ValueError("Fill in all required fields.")
    data["created_at"] = datetime.fromisoformat(data["created_at"])
    for key in ("ward_id", "sub_category_id", "civic_agency_id", "status_id"):
        data[key] = int(data[key])
    data["latitude"] = float(data["latitude"])
    data["longitude"] = float(data["longitude"])
    if not 12.7 <= data["latitude"] <= 13.3 or not 77.35 <= data["longitude"] <= 77.85:
        raise ValueError("Coordinates must be within Bengaluru (latitude 12.7–13.3, longitude 77.35–77.85).")
    if len(data["title"]) > 255:
        raise ValueError("Title must be 255 characters or fewer.")
    for key in ("location", "address"):
        data[key] = data[key] or None
    return data


CATEGORY_RULES = [
    (("road", "roads", "footpath", "footpaths"), ("pothole", "potholes", "road", "roads", "roadwork", "footpath", "footpaths", "speed breaker", "sidewalk", "pavement", "asphalt")),
    (("drain", "drainage", "sewer", "sewage"), ("drain", "drains", "drainage", "blocked drain", "sewer", "sewage", "waterlogging", "water logging", "storm water", "manhole", "flooded", "flooding")),
    (("street light", "street lighting", "lighting"), ("street light", "street lights", "streetlight", "streetlights", "lamp post", "street lamp", "dark at night", "light pole", "lighting")),
    (("solid waste", "waste", "garbage", "sanitation"), ("garbage", "rubbish", "trash", "solid waste", "dustbin", "litter", "waste collection", "uncollected waste", "dumping", "dump")),
    (("water supply", "water"), ("water leakage", "water leak", "no water", "water supply", "tap water", "pipeline leak", "pipe burst", "contaminated water", "water")),
]
STOP_WORDS = {"the", "and", "for", "with", "from", "near", "there", "this", "that", "not", "are", "was", "have", "has", "been", "being", "very", "please", "complaint", "issue", "problem", "area"}


def normalized_words(value):
    return re.findall(r"[a-z0-9]+", (value or "").lower())


def classify_complaint(cur, complaint_text):
    text = " ".join(normalized_words(complaint_text))
    words = set(normalized_words(complaint_text)) - STOP_WORDS
    cur.execute("SELECT category_id, category_title FROM Categories ORDER BY category_title")
    categories = cur.fetchall()
    if not categories:
        raise ValueError("No complaint categories are configured in the database.")

    def category_matches(category, phrases):
        title = " ".join(normalized_words(category["category_title"]))
        title_words = set(title.split())
        for phrase in phrases:
            phrase_words = normalized_words(phrase)
            if phrase in title or (phrase_words and set(phrase_words).issubset(title_words)):
                return True
        return False

    chosen = None
    rule_hit = False
    best_rule_score = 0
    for category_phrases, issue_phrases in CATEGORY_RULES:
        matched = [phrase for phrase in issue_phrases if " " + phrase + " " in " " + text + " "]
        choices = [row for row in categories if category_matches(row, category_phrases)]
        score = sum(2 + len(phrase.split()) * 3 + len(phrase) / 20 for phrase in matched)
        if choices and score > best_rule_score:
            chosen = choices[0]
            best_rule_score = score
    rule_hit = chosen is not None

    if chosen is None:
        scored = []
        for row in categories:
            title_words = set(normalized_words(row["category_title"])) - STOP_WORDS
            scored.append((len(words & title_words), row))
        best_score = max(score for score, _ in scored)
        if best_score:
            chosen = next(row for score, row in scored if score == best_score)
        else:
            cur.execute("""SELECT sc.category_id, COUNT(*) total FROM Complaints c
                JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                GROUP BY sc.category_id ORDER BY total DESC, sc.category_id LIMIT 1""")
            common = cur.fetchone()
            if common:
                chosen = next((row for row in categories if row["category_id"] == common["category_id"]), None)
            chosen = chosen or next((row for row in categories if "other" in row["category_title"].lower()), categories[0])

    cur.execute("SELECT sub_category_id, sub_category_title FROM SubCategories WHERE category_id=%s ORDER BY sub_category_title", (chosen["category_id"],))
    subcategories = cur.fetchall()
    if not subcategories:
        raise ValueError("The selected category has no subcategories configured.")
    scored_subcategories = []
    for row in subcategories:
        title_words = set(normalized_words(row["sub_category_title"])) - STOP_WORDS
        score = len(words & title_words)
        phrase = " ".join(normalized_words(row["sub_category_title"]))
        if phrase and phrase in text:
            score += 5
        scored_subcategories.append((score, row))
    best_subcategory_score = max(score for score, _ in scored_subcategories)
    if best_subcategory_score:
        subcategory = next(row for score, row in scored_subcategories if score == best_subcategory_score)
    else:
        subcategory = next((row for row in subcategories if "other" in row["sub_category_title"].lower()), subcategories[0])
    return {
        "category_id": chosen["category_id"],
        "category_title": chosen["category_title"],
        "sub_category_id": subcategory["sub_category_id"],
        "sub_category_title": subcategory["sub_category_title"],
        "confidence": 0.9 if rule_hit else 0.55,
    }


@app.get("/")
def dashboard():
    try:
        with db_cursor() as (_, cur):
            cur.execute("SELECT ward_id, ward_title FROM Wards ORDER BY ward_title")
            wards = cur.fetchall()
            cur.execute("SELECT category_id, category_title FROM Categories ORDER BY category_title")
            categories = cur.fetchall()
            cur.execute("SELECT civic_agency_id, civic_agency_title FROM CivicAgencies ORDER BY civic_agency_title")
            agencies = cur.fetchall()
            cur.execute("SELECT status_id, status_title FROM ComplaintStatuses ORDER BY status_id")
            statuses = cur.fetchall()
    except Error:
        wards, categories, agencies, statuses = [], [], [], []
    return render_template("dashboard.html", wards=wards, categories=categories,
                           agencies=agencies, statuses=statuses)


@app.get("/api/classify")
def classify_preview():
    text = request.args.get("text", "").strip()
    if len(text) < 4:
        return jsonify({"ready": False})
    try:
        with db_cursor() as (_, cur):
            return jsonify({"ready": True, **classify_complaint(cur, text)})
    except (Error, ValueError) as exc:
        return jsonify({"error": str(exc)}), 503


def complaint_filter_parts(args):
    clauses, params = [], []
    search = args.get("q", "").strip()
    if search:
        clauses.append("(c.title LIKE %s OR c.description LIKE %s OR CAST(c.complaint_id AS CHAR) LIKE %s)")
        params.extend([f"%{search}%"] * 3)
    for name, column in (("ward", "c.ward_id"), ("status", "c.status_id"),
                         ("category", "sc.category_id"), ("agency", "c.civic_agency_id")):
        value = args.get(name, "").strip()
        if value:
            try:
                value = int(value)
                if value <= 0:
                    raise ValueError
            except ValueError:
                raise ValueError(f"Invalid {name} filter.")
            clauses.append(f"{column}=%s")
            params.append(value)
    date_from = args.get("from", "").strip()
    date_to = args.get("to", "").strip()
    try:
        if date_from:
            datetime.strptime(date_from, "%Y-%m-%d")
            clauses.append("DATE(c.created_at)>=%s")
            params.append(date_from)
        if date_to:
            datetime.strptime(date_to, "%Y-%m-%d")
            clauses.append("DATE(c.created_at)<=%s")
            params.append(date_to)
    except ValueError:
        raise ValueError("Use valid dates in YYYY-MM-DD format.")
    if date_from and date_to and date_from > date_to:
        raise ValueError("The start date must be on or before the end date.")
    sort = args.get("sort", "newest")
    ordering = {
        "newest": "c.created_at DESC,c.complaint_id DESC",
        "oldest": "c.created_at ASC,c.complaint_id ASC",
        "title": "c.title ASC,c.complaint_id DESC",
        "ward": "w.ward_title ASC,c.created_at DESC",
        "status": "st.status_title ASC,c.created_at DESC",
    }
    if sort not in ordering:
        raise ValueError("Invalid sort order.")
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), params, ordering[sort]


COMPLAINTS_FROM = """ FROM Complaints c
    JOIN Wards w ON w.ward_id=c.ward_id
    JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
    JOIN Categories cat ON cat.category_id=sc.category_id
    JOIN CivicAgencies a ON a.civic_agency_id=c.civic_agency_id
    JOIN ComplaintStatuses st ON st.status_id=c.status_id"""


@app.get("/api/complaints")
def complaint_data():
    try:
        page = max(1, int(request.args.get("page", "1")))
        where, params, order_by = complaint_filter_parts(request.args)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    page_size = 25
    try:
        with db_cursor() as (_, cur):
            cur.execute("""SELECT COUNT(*) total,
                COALESCE(SUM(st.status_title='Resolved'),0) resolved,
                COALESCE(SUM(st.status_title NOT IN ('Resolved','Closed','Rejected')),0) active""" +
                COMPLAINTS_FROM + where, params)
            totals = cur.fetchone()
            cur.execute("""SELECT c.complaint_id,c.created_at,c.title,c.description,c.location,
                DATEDIFF(CURDATE(),DATE(c.created_at)) age_days,w.ward_title,cat.category_id,
                cat.category_title,a.civic_agency_id,a.civic_agency_title,st.status_id,st.status_title""" +
                COMPLAINTS_FROM + where + " ORDER BY " + order_by + " LIMIT %s OFFSET %s",
                params + [page_size, (page - 1) * page_size])
            rows = cur.fetchall()
            total = totals["total"]
            return jsonify({"rows": rows, "total": total, "resolved": totals["resolved"],
                            "active": totals["active"], "page": page,
                            "pages": max(1, (total + page_size - 1) // page_size), "page_size": page_size})
    except Error as exc:
        return jsonify({"error": "Database unavailable. Check MySQL and your .env settings.", "detail": str(exc)}), 503


@app.get("/complaints/export.csv")
def export_complaints():
    try:
        where, params, order_by = complaint_filter_parts(request.args)
        with db_cursor() as (_, cur):
            cur.execute("""SELECT c.complaint_id,c.created_at,c.title,c.description,w.ward_title,
                cat.category_title,a.civic_agency_title,st.status_title""" + COMPLAINTS_FROM + where +
                " ORDER BY " + order_by, params)
            rows = cur.fetchall()
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(["Complaint ID", "Reported at", "Title", "Description", "Ward", "Category", "Agency", "Status"])
        for row in rows:
            writer.writerow([row["complaint_id"], row["created_at"], row["title"], row["description"],
                             row["ward_title"], row["category_title"], row["civic_agency_title"], row["status_title"]])
        return Response("\ufeff" + stream.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=civic-lens-complaints.csv"})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Error as exc:
        return jsonify({"error": "Database unavailable. Check MySQL and your .env settings.", "detail": str(exc)}), 503


@app.get("/api/dashboard")
def dashboard_data():
    window = request.args.get("window", "all")
    ranges = {"30d": 30, "90d": 90, "365d": 365}
    if window not in ("all", *ranges):
        return jsonify({"error": "Invalid dashboard date range."}), 400
    days = ranges.get(window)
    scoped = " WHERE c.created_at >= DATE_SUB(CURDATE(), INTERVAL %s DAY)" if days else ""
    scoped_params = [days] if days else []
    try:
        with db_cursor() as (_, cur):
            cur.execute("""SELECT COUNT(*) total,
                COALESCE(SUM(st.status_title = 'Resolved'), 0) resolved,
                COALESCE(SUM(st.status_title IN ('Submitted','In Progress','Pending')), 0) pending
                FROM Complaints c JOIN ComplaintStatuses st ON st.status_id=c.status_id""" + scoped, scoped_params)
            kpi = cur.fetchone()
            kpi["resolution_rate"] = round(100 * kpi["resolved"] / kpi["total"], 1) if kpi["total"] else 0
            cur.execute("""SELECT COUNT(*) backlog_30 FROM Complaints c
                JOIN ComplaintStatuses st ON st.status_id=c.status_id
                WHERE st.status_title NOT IN ('Resolved','Closed','Rejected')
                AND c.created_at < DATE_SUB(CURDATE(), INTERVAL 30 DAY)""")
            kpi["backlog_30"] = cur.fetchone()["backlog_30"]
            cur.execute("SELECT COUNT(DISTINCT c.ward_id) covered_wards FROM Complaints c" + scoped, scoped_params)
            kpi["covered_wards"] = cur.fetchone()["covered_wards"]
            cur.execute("""SELECT w.ward_id id,w.ward_title label, COUNT(*) value,
                COALESCE(SUM(st.status_title='Resolved'),0) resolved,
                ROUND(100*COALESCE(SUM(st.status_title='Resolved'),0)/COUNT(*),1) rate
                FROM Complaints c JOIN Wards w ON w.ward_id=c.ward_id
                JOIN ComplaintStatuses st ON st.status_id=c.status_id""" + scoped +
                " GROUP BY w.ward_id,w.ward_title ORDER BY value DESC LIMIT 12", scoped_params)
            wards = cur.fetchall()
            cur.execute("""SELECT cat.category_id id,cat.category_title label, COUNT(*) value FROM Complaints c
                JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                JOIN Categories cat ON cat.category_id=sc.category_id""" + scoped +
                " GROUP BY cat.category_id,cat.category_title ORDER BY value DESC", scoped_params)
            categories = cur.fetchall()
            cur.execute("""SELECT a.civic_agency_title label, COUNT(*) total,
                COALESCE(SUM(st.status_title='Resolved'),0) resolved,
                ROUND(100*COALESCE(SUM(st.status_title='Resolved'),0)/COUNT(*),1) rate
                FROM Complaints c JOIN CivicAgencies a ON a.civic_agency_id=c.civic_agency_id
                JOIN ComplaintStatuses st ON st.status_id=c.status_id""" + scoped +
                " GROUP BY a.civic_agency_id,a.civic_agency_title ORDER BY total DESC", scoped_params)
            agencies = cur.fetchall()
            cur.execute("""SELECT st.status_id id,st.status_title label, COUNT(*) value FROM Complaints c
                JOIN ComplaintStatuses st ON st.status_id=c.status_id""" + scoped +
                " GROUP BY st.status_id,st.status_title ORDER BY value DESC", scoped_params)
            statuses = cur.fetchall()
            cur.execute("""SELECT DATE_FORMAT(c.created_at,'%Y-%m') month, COUNT(*) value
                FROM Complaints c""" + scoped + " GROUP BY DATE_FORMAT(c.created_at,'%Y-%m') ORDER BY month", scoped_params)
            monthly = cur.fetchall()
            cur.execute("""SELECT c.complaint_id,c.created_at,c.title,w.ward_title,cat.category_title,
                a.civic_agency_title,st.status_title FROM Complaints c
                JOIN Wards w ON w.ward_id=c.ward_id JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                JOIN Categories cat ON cat.category_id=sc.category_id
                JOIN CivicAgencies a ON a.civic_agency_id=c.civic_agency_id
                JOIN ComplaintStatuses st ON st.status_id=c.status_id""" + scoped +
                " ORDER BY c.created_at DESC,c.complaint_id DESC LIMIT 6", scoped_params)
            recent = cur.fetchall()
            cur.execute("""SELECT c.complaint_id,c.created_at,c.title,w.ward_title,st.status_title,
                DATEDIFF(CURDATE(),DATE(c.created_at)) age_days FROM Complaints c
                JOIN Wards w ON w.ward_id=c.ward_id JOIN ComplaintStatuses st ON st.status_id=c.status_id
                WHERE st.status_title NOT IN ('Resolved','Closed','Rejected')
                ORDER BY c.created_at ASC,c.complaint_id ASC LIMIT 6""")
            aging = cur.fetchall()
        return jsonify({"window": window, "kpi": kpi, "wards": wards, "categories": categories,
                        "agencies": agencies, "statuses": statuses, "monthly": monthly,
                        "recent": recent, "aging": aging})
    except Error as exc:
        return jsonify({"error": "Database unavailable. Check MySQL and your .env settings.", "detail": str(exc)}), 503


@app.get("/complaints")
def complaints():
    try:
        wards, categories, _, agencies, statuses = lookup_data()
        return render_template("complaints.html", wards=wards, categories=categories,
            agencies=agencies, statuses=statuses, q=request.args.get("q", ""),
            selected_status=request.args.get("status", ""), selected_ward=request.args.get("ward", ""))
    except Error as exc:
        return render_template("error.html", message=str(exc)), 503


@app.route("/complaints/new", methods=["GET", "POST"])
def add_complaint():
    if request.method == "POST":
        try:
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            if not title or not description:
                raise ValueError("Add a title and describe the issue.")
            if len(title) > 255:
                raise ValueError("Title must be 255 characters or fewer.")
            ward_id = int(request.form.get("ward_id", ""))
            lat_raw = request.form.get("latitude", "").strip()
            lon_raw = request.form.get("longitude", "").strip()
            if bool(lat_raw) != bool(lon_raw):
                raise ValueError("Enter both coordinates or leave both blank.")
            latitude = float(lat_raw) if lat_raw else 12.9716
            longitude = float(lon_raw) if lon_raw else 77.5946
            if not 12.7 <= latitude <= 13.3 or not 77.35 <= longitude <= 77.85:
                raise ValueError("Coordinates must be within Bengaluru (latitude 12.7–13.3, longitude 77.35–77.85).")
            location = request.form.get("location", "").strip() or None
            address = request.form.get("address", "").strip() or None
            with db_cursor() as (conn, cur):
                cur.execute("SELECT GET_LOCK(%s, 10) AS acquired", ("civic_lens_complaint_id",))
                if cur.fetchone()["acquired"] != 1:
                    raise ValueError("Could not reserve a complaint number. Please retry.")
                try:
                    classification = classify_complaint(cur, title + " " + description)
                    cur.execute("SELECT status_id FROM ComplaintStatuses WHERE status_title='Submitted' LIMIT 1")
                    status = cur.fetchone()
                    if not status:
                        raise ValueError("The Submitted status is missing from ComplaintStatuses.")
                    cur.execute("""SELECT c.civic_agency_id FROM Complaints c
                        JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                        WHERE sc.category_id=%s AND c.civic_agency_id<>0
                        GROUP BY c.civic_agency_id ORDER BY COUNT(*) DESC,c.civic_agency_id LIMIT 1""",
                        (classification["category_id"],))
                    agency = cur.fetchone()
                    if not agency:
                        cur.execute("SELECT civic_agency_id FROM CivicAgencies WHERE LOWER(civic_agency_title) LIKE '%unassigned%' ORDER BY civic_agency_id LIMIT 1")
                        agency = cur.fetchone()
                    if not agency:
                        cur.execute("SELECT civic_agency_id FROM CivicAgencies ORDER BY civic_agency_id LIMIT 1")
                        agency = cur.fetchone()
                    if not agency:
                        raise ValueError("No civic agencies are configured in the database.")
                    cur.execute("SELECT COALESCE(MAX(complaint_id),0)+1 AS next_id FROM Complaints")
                    complaint_id = cur.fetchone()["next_id"]
                    cur.execute("""INSERT INTO Complaints
                        (complaint_id,created_at,ward_id,sub_category_id,civic_agency_id,status_id,
                         title,description,location,address,latitude,longitude)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (complaint_id, datetime.now().replace(microsecond=0), ward_id,
                         classification["sub_category_id"], agency["civic_agency_id"], status["status_id"],
                         title, description, location, address, latitude, longitude))
                    conn.commit()
                finally:
                    cur.execute("SELECT RELEASE_LOCK(%s)", ("civic_lens_complaint_id",))
            flash(f"Complaint #{complaint_id} submitted · {classification['category_title']} / {classification['sub_category_title']}.", "success")
            return redirect(url_for("dashboard") + "#complaints")
        except (ValueError, Error) as exc:
            flash(str(exc), "danger")
            return redirect(url_for("dashboard") + "#complaints")
    try:
        with db_cursor() as (_, cur):
            cur.execute("SELECT ward_id, ward_title FROM Wards ORDER BY ward_title")
            wards = cur.fetchall()
        return render_template("complaint_form.html", wards=wards, complaint=None, page_title="Add complaint")
    except Error as exc:
        return render_template("error.html", message=str(exc)), 503


@app.route("/complaints/<int:complaint_id>/edit", methods=["GET", "POST"])
def edit_complaint(complaint_id):
    try:
        with db_cursor() as (_, cur):
            cur.execute("""SELECT c.*, sc.category_id, cat.category_title, sc.sub_category_title
                FROM Complaints c JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                JOIN Categories cat ON cat.category_id=sc.category_id WHERE c.complaint_id=%s""", (complaint_id,))
            complaint = cur.fetchone()
        if not complaint:
            return "Complaint not found", 404
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            if not title or not description:
                raise ValueError("Add a title and describe the issue.")
            if len(title) > 255:
                raise ValueError("Title must be 255 characters or fewer.")
            ward_id = int(request.form.get("ward_id", ""))
            status_id = int(request.form.get("status_id", ""))
            lat_raw = request.form.get("latitude", "").strip()
            lon_raw = request.form.get("longitude", "").strip()
            if bool(lat_raw) != bool(lon_raw):
                raise ValueError("Enter both coordinates or leave both blank.")
            latitude = float(lat_raw) if lat_raw else 12.9716
            longitude = float(lon_raw) if lon_raw else 77.5946
            if not 12.7 <= latitude <= 13.3 or not 77.35 <= longitude <= 77.85:
                raise ValueError("Coordinates must be within Bengaluru (latitude 12.7–13.3, longitude 77.35–77.85).")
            location = request.form.get("location", "").strip() or None
            address = request.form.get("address", "").strip() or None
            with db_cursor() as (conn, cur):
                classification = classify_complaint(cur, title + " " + description)
                cur.execute("""SELECT c.civic_agency_id FROM Complaints c
                    JOIN SubCategories sc ON sc.sub_category_id=c.sub_category_id
                    WHERE sc.category_id=%s AND c.complaint_id<>%s AND c.civic_agency_id<>0
                    GROUP BY c.civic_agency_id ORDER BY COUNT(*) DESC,c.civic_agency_id LIMIT 1""",
                    (classification["category_id"], complaint_id))
                agency = cur.fetchone()
                if not agency:
                    cur.execute("SELECT civic_agency_id FROM CivicAgencies WHERE LOWER(civic_agency_title) LIKE '%unassigned%' ORDER BY civic_agency_id LIMIT 1")
                    agency = cur.fetchone()
                if not agency:
                    cur.execute("SELECT civic_agency_id FROM CivicAgencies ORDER BY civic_agency_id LIMIT 1")
                    agency = cur.fetchone()
                if not agency:
                    raise ValueError("No civic agencies are configured in the database.")
                cur.execute("""UPDATE Complaints SET ward_id=%s,sub_category_id=%s,civic_agency_id=%s,
                    status_id=%s,title=%s,description=%s,location=%s,address=%s,latitude=%s,longitude=%s
                    WHERE complaint_id=%s""", (ward_id,classification["sub_category_id"],agency["civic_agency_id"],status_id,
                    title,description,location,address,latitude,longitude,complaint_id))
                conn.commit()
            flash(f"Complaint #{complaint_id} updated · {classification['category_title']} / {classification['sub_category_title']}.", "success")
            return redirect(url_for("complaints"))
        return render_template("complaint_form.html", **complaint_form_data(), complaint=complaint, page_title="Edit complaint")
    except Error as exc:
        return render_template("error.html", message=str(exc)), 503
    except ValueError as exc:
        flash(str(exc), "danger")
        try:
            return render_template("complaint_form.html", **complaint_form_data(), complaint=complaint, page_title="Edit complaint")
        except Error as db_exc:
            return render_template("error.html", message=str(db_exc)), 503


@app.post("/complaints/<int:complaint_id>/delete")
def delete_complaint(complaint_id):
    try:
        with db_cursor() as (conn, cur):
            cur.execute("DELETE FROM Complaints WHERE complaint_id=%s", (complaint_id,))
            conn.commit()
            deleted = cur.rowcount
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": bool(deleted), "complaint_id": complaint_id}), 200 if deleted else 404
        flash(f"Complaint #{complaint_id} deleted." if deleted else "Complaint not found.", "success" if deleted else "warning")
    except Error as exc:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": str(exc)}), 503
        flash(f"Could not delete complaint: {exc}", "danger")
    return redirect(url_for("dashboard") + "#complaints")


@app.get("/health/db")
def database_health():
    try:
        with db_cursor() as (_, cur):
            cur.execute("SELECT COUNT(*) AS complaint_count FROM Complaints")
            return jsonify({"ok": True, "database": DB_CONFIG["database"], **cur.fetchone()})
    except Error as exc:
        return jsonify({"ok": False, "database": DB_CONFIG["database"], "error": str(exc)}), 503


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5001")), debug=False)








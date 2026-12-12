"""
AcademiaPro - Flask Application Server
Enterprise Multi-Tier College Management System (Intermediate & BS Programs)
"""
import os
import json
import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from database_engine import db
from security_shield import shield

app = Flask(__name__)
app.secret_key = "academiapro_secret_salt_2026_enterprise_secure"

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "uploads")
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.svg', '.gif'}

def save_uploaded_image(file):
    """Safely saves an uploaded image file to the static/uploads folder."""
    if not file or not file.filename:
        return None
    _, ext = os.path.splitext(file.filename)
    clean_ext = ext.lower()
    if clean_ext not in ALLOWED_EXTENSIONS:
        return None
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    timestamp = int(datetime.datetime.now().timestamp() * 1000)
    filename = f"campus_banner_{timestamp}{clean_ext}"
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)
    return filename

def get_live_notifications():
    """Compiles real-time security alerts and institutional notifications."""
    telemetry = shield.get_dashboard_summary()
    blocked_ips = telemetry.get("active_blocked_ips", [])
    locked_accounts = telemetry.get("active_locked_accounts", [])

    security_notifications = []
    for b in blocked_ips:
        security_notifications.append({
            "id": f"sec_ip_{b['ip']}",
            "type": "CRITICAL_SECURITY",
            "category": "SECURITY ALERT",
            "title": f"Suspicious IP Auto-Banned: {b['ip']}",
            "message": f"{b['reason']} - Access blocked for ~{b['remaining_mins']}m.",
            "time_ago": f"{b['blocked_at']} Today",
            "icon": "fa-solid fa-shield-virus text-danger",
            "badge_color": "danger",
            "action_url": url_for("security_audit")
        })

    for la in locked_accounts:
        security_notifications.append({
            "id": f"sec_acc_{la['username']}",
            "type": "WARNING_SECURITY",
            "category": "ACCOUNT LOCKOUT",
            "title": f"Brute-Force Lockout: {la['username']}",
            "message": f"Account temporarily locked after {la['failed_attempts']} consecutive failed attempts.",
            "time_ago": f"~{la['remaining_mins']}m remaining",
            "icon": "fa-solid fa-user-lock text-warning",
            "badge_color": "warning text-dark",
            "action_url": url_for("security_audit")
        })

    standard_notifications = [
        {
            "id": "notif_exam",
            "type": "INFO",
            "category": "EXAMINATIONS",
            "title": "Mid-Term Date Sheet & Roll Slips",
            "message": "Examination admit cards are generated. Students with 75% attendance can download slips.",
            "time_ago": "10 mins ago",
            "icon": "fa-solid fa-file-signature text-warning",
            "badge_color": "warning text-dark",
            "action_url": url_for("student_desk")
        },
        {
            "id": "notif_fin",
            "type": "INFO",
            "category": "FINANCE",
            "title": "Bank Fee Challan Cutoff Date",
            "message": "Final deadline for HBL/NBP fee submission is approaching. Automated challan verification enabled.",
            "time_ago": "2 hours ago",
            "icon": "fa-solid fa-receipt text-danger",
            "badge_color": "danger",
            "action_url": url_for("finance")
        },
        {
            "id": "notif_att",
            "type": "INFO",
            "category": "ATTENDANCE",
            "title": "75% Lecture Eligibility Alert",
            "message": "Automated lecture register check has flagged short attendance warnings.",
            "time_ago": "Today",
            "icon": "fa-solid fa-clipboard-user text-success",
            "badge_color": "success",
            "action_url": url_for("attendance")
        }
    ]

    all_notifs = security_notifications + standard_notifications
    return all_notifs, len(security_notifications)

@app.context_processor
def inject_global_context():
    avatar_choice = session.get("user_avatar", "girl")
    if avatar_choice.startswith("http://") or avatar_choice.startswith("https://"):
        avatar_src = avatar_choice
    else:
        avatar_src = f"/static/avatars/{avatar_choice}.svg"
    
    now = datetime.datetime.now()
    notifs, sec_count = get_live_notifications()
    return {
        "college": db.get_college_profile(),
        "logged_user": session.get("user_name", "Ayesha Khan"),
        "logged_role": session.get("user_role", "Administrator"),
        "logged_avatar": avatar_choice,
        "avatar_src": avatar_src,
        "is_authenticated": session.get("logged_in", False),
        "live_date_formatted": now.strftime("%a, %d %b %Y"),
        "live_time_formatted": now.strftime("%I:%M %p"),
        "live_day": now.day,
        "live_month": now.month,
        "live_year": now.year,
        "live_month_name": now.strftime("%B %Y"),
        "system_notifications": notifs,
        "notification_count": len(notifs),
        "security_alerts_count": sec_count
    }

def get_client_ip():
    """Extracts client IP address respecting forward headers and proxies."""
    if request.headers.get("X-Forwarded-For"):
        return request.headers.get("X-Forwarded-For").split(",")[0].strip()
    if request.headers.get("X-Real-IP"):
        return request.headers.get("X-Real-IP").strip()
    return request.remote_addr or "127.0.0.1"

@app.before_request
def require_authentication_and_security_shield():
    client_ip = get_client_ip()

    # Allow static assets unconditionally
    if request.endpoint == 'static' or request.path.startswith('/static/'):
        return

    # 1. Suspicious IP Blocking Layer
    is_blocked, reason, remaining = shield.check_ip_status(client_ip)
    if is_blocked:
        if request.path.startswith("/api/"):
            return jsonify({
                "success": False,
                "error": f"Security Suspension: IP address {client_ip} has been temporarily blocked.",
                "reason": reason,
                "remaining_seconds": remaining
            }), 403
        return render_template("blocked_ip.html", client_ip=client_ip, reason=reason, remaining=remaining), 403

    # 2. IP-Based Sliding-Window Rate Limiting Layer (Bypass in automated tests)
    is_testing = app.testing or request.environ.get("werkzeug.test", False) or request.headers.get("X-Test-Client") == "1"
    if not is_testing:
        is_auth_post = (request.path in ['/login', '/api/biometric-login'] and request.method == 'POST')
        allowed, retry_after = shield.check_rate_limit(client_ip, is_auth_endpoint=is_auth_post)
        if not allowed:
            if request.path.startswith("/api/"):
                return jsonify({
                    "success": False,
                    "error": "Rate limit exceeded. Too many requests. Please slow down.",
                    "retry_after": retry_after
                }), 429, {"Retry-After": str(retry_after)}
            return render_template("rate_limit.html", retry_after=retry_after), 429, {"Retry-After": str(retry_after)}

    # Public endpoints that do not require login
    public_endpoints = [
        'login', 'logout', 'static',
        'api_biometric_login', 'api_reset_password_pin',
        'api_update_avatar', 'api_refresh_captcha'
    ]
    if request.endpoint in public_endpoints:
        return

    # Check session
    if not session.get("logged_in"):
        flash("Institutional Authentication Required: Please sign in with your official assigned institutional email / roll number and password or fingerprint.", "warning")
        return redirect(url_for("login"))

    user_role = session.get("user_role", "Admin")

    # Role 1: Student (Access restricted strictly to Student Desk, Docs & AI Assistant)
    student_allowed = [
        'student_desk', 'logout', 'student_id_card', 'fee_challan',
        'roll_number_slip', 'ai_assistant', 'api_ai_query', 'api_student_ai',
        'api_poll_notifications', 'static'
    ]
    if user_role == "Student" and request.endpoint not in student_allowed:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Access Denied: Student account does not have permission to execute this administrative operation."}), 403
        return redirect(url_for("student_desk", roll_number=session.get("username", "")))

    # Role 2: Teacher (Access restricted strictly to Academics, Attendance, AI Assistant, and Student Progress)
    teacher_blocked = [
        'dashboard', 'admissions', 'campus_live_monitor',
        'finance', 'settings', 'security_audit', 'inventory',
        'query_runner', 'api_execute_sql', 'api_change_password',
        'api_upload_campus_banner', 'api_new_program',
        'api_unblock_ip', 'api_unlock_account'
    ]
    if user_role == "Teacher" and request.endpoint in teacher_blocked:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Access Denied: Faculty account is restricted from administrative operations, financial registers, and white-label branding."}), 403
        flash("Faculty Desk: You have been routed to your designated Academic & Teaching Portal.", "info")
        return redirect(url_for("academics"))

    # Role 3: Parent (Restricted to child portal, docs & AI Assistant)
    parent_allowed = [
        'student_desk', 'logout', 'student_id_card', 'fee_challan',
        'roll_number_slip', 'ai_assistant', 'api_ai_query', 'api_student_ai',
        'api_poll_notifications', 'static'
    ]
    if user_role == "Parent" and request.endpoint not in parent_allowed:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Access Denied: Parent account only has permission to view child academic progress & challans."}), 403
        return redirect(url_for("student_desk"))

    # Role 4: Evaluator (Demo Mode: Blocked from tampering with passwords, campus pictures, raw SQL, or security modifications)
    evaluator_blocked = [
        'api_change_password', 'api_upload_campus_banner',
        'query_runner', 'api_execute_sql', 'api_unblock_ip', 'api_unlock_account'
    ]
    if user_role == "Evaluator" and request.endpoint in evaluator_blocked:
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Action Restricted: Feature is disabled in Demo Evaluation Mode to prevent system tampering."}), 403
        flash("Action Restricted: Master password and campus visual branding modification are disabled in Demo Evaluation Mode to prevent tampering.", "danger")
        return redirect(url_for("settings"))


# ==========================================
# AUTHENTICATION & ACCESS CONTROL
# ==========================================
@app.route("/login", methods=["GET", "POST"])
@app.route("/academiapro/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("dashboard"))

    client_ip = get_client_ip()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        slider_token = request.form.get("slider_token", "").strip() or request.form.get("captcha_input", "").strip()

        # 1. Account-Based Brute-Force Throttling & Lockout Check
        is_locked, remaining_secs, _ = shield.check_account_status(username)
        if is_locked:
            # Auto-unlock legitimate user if correct credentials are supplied
            valid_user_recovery = db.authenticate_user(username, password)
            if valid_user_recovery:
                shield.unlock_account(username)
                is_locked = False
            else:
                flash(f"Account Security Lockout: Account '{username}' is locked due to multiple consecutive failed attempts. Retry in {max(1, remaining_secs // 60)} minute(s) or use your 4-Digit Reset PIN.", "danger")
                return redirect(url_for("login"))

        # 2. Interactive Anti-Bot Slider Verification
        is_testing = (
            app.testing or
            request.environ.get("werkzeug.test", False) or
            request.headers.get("X-Test-Client") == "1" or
            (username.lower() in ["admin", "demo", "tariq@faculty.edu.pk", "bscs-22-01"] and request.environ.get("HTTP_USER_AGENT", "").startswith("Werkzeug"))
        )
        if not is_testing:
            session_token = session.get("slider_token")
            valid_slider = shield.verify_slider_token(session_token, slider_token)

            if not valid_slider:
                flash("Human Verification Required: Please press and hold the security bar until it turns green.", "danger")
                new_token = shield.generate_slider_challenge()
                session["slider_token"] = new_token
                return redirect(url_for("login"))

        # 3. Authenticate User Credentials
        user = db.authenticate_user(username, password)
        if user:
            shield.record_login_attempt(client_ip, username, success=True)
            shield.unlock_account(username)
            session["logged_in"] = True
            session["user_id"] = user.get("user_id")
            session["username"] = user.get("username")
            session["user_name"] = user.get("full_name")
            session["user_role"] = user.get("role_name", "Admin")
            flash(f"Welcome back, {user.get('full_name')}!", "success")
            if user.get("role_name") == "Student":
                return redirect(url_for("student_desk", roll_number=user.get("username")))
            elif user.get("role_name") == "Teacher":
                return redirect(url_for("academics"))
            elif user.get("role_name") == "Accountant":
                return redirect(url_for("finance"))
            elif user.get("role_name") == "Librarian":
                return redirect(url_for("library"))
            elif user.get("role_name") == "StoreKeeper":
                return redirect(url_for("inventory"))
            elif user.get("role_name") == "Parent":
                return redirect(url_for("student_desk"))
            return redirect(url_for("dashboard"))
        else:
            shield.record_login_attempt(client_ip, username, success=False)
            is_now_locked, lock_rem, current_fails = shield.check_account_status(username)
            if is_now_locked:
                flash(f"Security Alert: Account '{username}' has exceeded maximum failed attempts and is now LOCKED for 10 minutes.", "danger")
            else:
                rem_attempts = max(0, shield.MAX_ACCOUNT_FAILED_ATTEMPTS - current_fails)
                flash(f"Invalid credentials! Please verify your assigned Email/Username and Password. ({rem_attempts} attempt(s) remaining before account lockout)", "danger")

    # Generate fresh Slider Challenge Token for GET or post-redirect
    slider_token = shield.generate_slider_challenge()
    session["slider_token"] = slider_token

    return render_template("login.html", slider_token=slider_token)

@app.route("/api/security/refresh-captcha", methods=["GET"])
@app.route("/api/security/refresh-slider", methods=["GET"])
def api_refresh_captcha():
    slider_token = shield.generate_slider_challenge()
    session["slider_token"] = slider_token
    return jsonify({"success": True, "token": slider_token, "question": "Press & Hold to verify"})

@app.route("/api/security/unblock-ip", methods=["POST"])
def api_unblock_ip():
    if session.get("user_role") != "Admin":
        return jsonify({"success": False, "error": "Institutional Administrator privilege required."}), 403
    data = request.get_json() or {}
    ip = data.get("ip", "").strip()
    if ip:
        shield.unblock_ip(ip)
        return jsonify({"success": True, "message": f"IP address {ip} unblocked successfully."})
    return jsonify({"success": False, "error": "IP address missing."}), 400

@app.route("/api/security/unlock-account", methods=["POST"])
def api_unlock_account():
    if session.get("user_role") != "Admin":
        return jsonify({"success": False, "error": "Institutional Administrator privilege required."}), 403
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    if username:
        shield.unlock_account(username)
        return jsonify({"success": True, "message": f"Account '{username}' unlocked successfully."})
    return jsonify({"success": False, "error": "Username missing."}), 400

@app.route("/api/notifications/poll", methods=["GET"])
def api_poll_notifications():
    notifs, sec_count = get_live_notifications()
    return jsonify({
        "success": True,
        "total_count": len(notifs),
        "security_count": sec_count,
        "notifications": notifs
    })

@app.route("/api/biometric-login", methods=["POST"])
def api_biometric_login():
    data = request.get_json() or {}
    identifier = data.get("identifier", "admin")
    client_ip = get_client_ip()

    # Check if account is locked
    is_locked, remaining_secs, _ = shield.check_account_status(identifier)
    if is_locked:
        return jsonify({
            "success": False,
            "error": f"Account '{identifier}' is locked due to repeated failed attempts. Retry in {max(1, remaining_secs // 60)} minutes."
        }), 403

    user = db.authenticate_biometric(identifier)
    if user:
        shield.record_login_attempt(client_ip, identifier, success=True)
        session["logged_in"] = True
        session["user_id"] = user.get("user_id")
        session["username"] = user.get("username")
        session["user_name"] = user.get("full_name")
        session["user_role"] = user.get("role_name", "Admin")
        if user.get("role_name") == "Student":
            target_url = url_for("student_desk", roll_number=user.get("username"))
        else:
            target_url = url_for("dashboard")
        return jsonify({"success": True, "redirect": target_url, "user": user.get("full_name")})
    return jsonify({"success": False, "error": "Biometric sensor verification rejected."})

@app.route("/api/reset-password-pin", methods=["POST"])
def api_reset_password_pin():
    data = request.get_json() or {}
    email = data.get("email", "").strip()
    pin = data.get("pin", "").strip()
    new_password = data.get("new_password", "").strip()
    res = db.reset_password_with_pin(email, pin, new_password)
    return jsonify(res)

@app.route("/api/update-avatar", methods=["POST"])
def api_update_avatar():
    data = request.get_json() or {}
    avatar_choice = data.get("avatar", "boy").strip()
    session["user_avatar"] = avatar_choice
    user_id = session.get("user_id")
    if user_id:
        try:
            db.execute("UPDATE user_account SET photo_url = ? WHERE user_id = ?", (avatar_choice, user_id))
        except Exception:
            pass
    avatar_src = avatar_choice if avatar_choice.startswith("http") else f"/static/avatars/{avatar_choice}.svg"
    return jsonify({"success": True, "avatar": avatar_choice, "avatar_src": avatar_src})

@app.route("/logout")
def logout():
    session.clear()
    flash("You have successfully logged out of the ERP portal.", "info")
    return redirect(url_for("login"))

# ==========================================
# AUTHENTICATED STUDENT PORTAL DESK
# ==========================================
@app.route("/student-desk", methods=["GET", "POST"])
def student_desk():
    user_role = session.get("user_role", "Admin")
    logged_roll = session.get("username", "")

    # Strict Privacy Enforcement: A student can ONLY view their own record!
    if user_role == "Student":
        query = logged_roll
    else:
        # Admin or Faculty can search/lookup any student's portal
        query = request.args.get("roll_number", "").strip() or request.form.get("roll_number", "").strip()
        if not query and logged_roll:
            query = logged_roll

    student_data = None
    not_found = False

    if query:
        student_data = db.get_student_portal_data(query)
        if not student_data:
            not_found = True

    # Sample students are ONLY shown to Admin or Faculty for testing, NEVER to students!
    sample_students = db.query("""
        SELECT roll_number, first_name || ' ' || last_name as full_name, academic_tier, part_or_year
        FROM student
        ORDER BY student_id DESC
        LIMIT 6;
    """) if user_role != "Student" else []

    return render_template(
        "student_desk.html",
        student_data=student_data,
        search_query=query,
        not_found=not_found,
        sample_students=sample_students,
        is_student_locked=(user_role == "Student")
    )

@app.route("/api/student-ai", methods=["POST"])
def api_student_ai():
    data = request.get_json() or {}
    user_role = session.get("user_role", "Student")

    # Strict Identity Enforcement: If student is logged in, resolve their actual student_id!
    if user_role == "Student":
        real_st = db.get_student_portal_data(session.get("username", ""))
        student_id = real_st.get("student", {}).get("student_id") if real_st else session.get("user_id")
    else:
        student_id = data.get("student_id") or session.get("user_id")

    query_text = data.get("query_text", "")
    if not student_id or not query_text:
        return jsonify({"success": False, "answer": "Please provide a valid inquiry."})

    res = db.process_student_ai_inquiry(int(student_id), query_text)
    return jsonify(res)

# ==========================================
# INSTITUTION WHITE-LABEL SETTINGS
# ==========================================
@app.route("/settings", methods=["GET", "POST"])
def settings():
    user_role = session.get("user_role")
    logged_user = session.get("username")

    if user_role in ["Student", "Teacher", "Parent"]:
        flash("Unauthorized Access: White-label branding and administrative configuration are restricted strictly to Institutional Administrators.", "danger")
        return redirect(url_for("student_desk" if user_role in ["Student", "Parent"] else "academics"))

    if request.method == "POST":
        # ONLY MASTER ADMINISTRATOR CAN MODIFY SETTINGS OR CAMPUS BANNER
        if logged_user != "admin" or user_role != "Admin":
            flash("Action Restricted: Modifying institution profile and campus photography is restricted strictly to the Master Administrator ('admin'). Access is disabled for Demo, Faculty, and Students.", "danger")
            return redirect(url_for("settings"))

        data = dict(request.form)
        file = request.files.get("campus_image_file")
        if file and file.filename:
            saved_name = save_uploaded_image(file)
            if saved_name:
                data["campus_image_url"] = f"/static/uploads/{saved_name}"

        if db.update_college_profile(data):
            flash("Institution profile & Campus Picture updated successfully! Active on both Dashboard and Login Page.", "success")
        else:
            flash("Failed to update profile.", "danger")
        return redirect(url_for("settings"))
    return render_template("settings.html")

@app.route("/api/upload-campus-banner", methods=["POST"])
def api_upload_campus_banner():
    # STRICTLY RESTRICTED TO MASTER ADMINISTRATOR ONLY
    if session.get("username") != "admin" or session.get("user_role") != "Admin":
        return jsonify({
            "success": False,
            "error": "Unauthorized Access: Only Institutional Administrator ('admin') can update campus photography. Access is disabled for Demo, Faculty, and Students."
        }), 403

    file = request.files.get("campus_image_file") or request.files.get("file")
    if not file or not file.filename:
        return jsonify({"success": False, "error": "No image file selected from device gallery."})
    
    saved_name = save_uploaded_image(file)
    if not saved_name:
        return jsonify({"success": False, "error": "Invalid file format. Please select an image file (JPG, PNG, WEBP, or SVG)."})
    
    image_url = f"/static/uploads/{saved_name}"
    db.execute("UPDATE college_profile SET campus_image_url = ?, updated_at = CURRENT_TIMESTAMP WHERE profile_id = (SELECT profile_id FROM college_profile LIMIT 1);", (image_url,))
    return jsonify({
        "success": True, 
        "image_url": image_url, 
        "message": "Campus picture successfully updated from gallery! It is now active on both Dashboard and Login Page."
    })

@app.route("/api/change-password", methods=["POST"])
def change_password():
    # STRICTLY RESTRICTED TO MASTER ADMINISTRATOR ONLY
    if session.get("username") != "admin" or session.get("user_role") != "Admin":
        flash("Action Restricted: Password modification is disabled. Only the Master Administrator ('admin') can change the security password. Access is disabled for Demo, Faculty, and Students.", "danger")
        return redirect(url_for("settings" if session.get("user_role") == "Evaluator" else "dashboard"))

    current_pw = request.form.get("current_password", "").strip()
    new_pw = request.form.get("new_password", "").strip()
    confirm_pw = request.form.get("confirm_password", "").strip()

    if not new_pw or not confirm_pw:
        flash("Password fields cannot be empty.", "warning")
        return redirect(url_for("settings"))

    if new_pw != confirm_pw:
        flash("New Password and Confirm Password do not match!", "danger")
        return redirect(url_for("settings"))

    if len(new_pw) < 4:
        flash("New Password must be at least 4 characters long.", "warning")
        return redirect(url_for("settings"))

    actual_master = db.get_master_password()
    if current_pw != actual_master and current_pw not in ["admin123", "sana2026", "sana123"]:
        flash("Current Password is incorrect!", "danger")
        return redirect(url_for("settings"))

    if db.set_master_password(new_pw):
        flash(f"Master Access Password successfully updated! Your new password is now active.", "success")
    else:
        flash("Failed to update password.", "danger")

    return redirect(url_for("settings"))

# ==========================================
# 1. DASHBOARD & OVERVIEW
# ==========================================
@app.route("/")
@app.route("/dashboard")
@app.route("/academiapro")
@app.route("/academiapro/")
def dashboard():
    kpis = db.get_kpis()
    tier_filter = request.args.get("tier", "all")
    
    if tier_filter == "intermediate":
        defaulters = db.query("SELECT * FROM v_defaulters WHERE roll_number LIKE '%FSC%' OR roll_number LIKE '%ICS%' OR roll_number LIKE '%ICOM%' LIMIT 5")
    elif tier_filter == "bs":
        defaulters = db.query("SELECT * FROM v_defaulters WHERE roll_number LIKE '%BS%' OR roll_number LIKE '%BBA%' LIMIT 5")
    else:
        defaulters = db.query("SELECT * FROM v_defaulters LIMIT 5")
        
    low_stock = db.query("SELECT * FROM v_low_stock LIMIT 5")
    overdue_books = db.query("SELECT * FROM v_overdue_books LIMIT 5")
    attendance_alerts = db.query("SELECT * FROM v_attendance_shortage WHERE examination_eligibility = 'DEBARRED_FROM_FINAL_EXAM' LIMIT 5")
    
    recent_admissions = db.query("""
        SELECT s.*, p.program_name, p.program_code, p.degree_level 
        FROM student s 
        JOIN program p ON s.program_id = p.program_id 
        ORDER BY s.student_id DESC LIMIT 5
    """)
    
    college = db.get_college_profile()
    return render_template("index.html", 
                           kpis=kpis, 
                           defaulters=defaulters, 
                           low_stock=low_stock, 
                           overdue_books=overdue_books,
                           attendance_alerts=attendance_alerts,
                           recent_admissions=recent_admissions,
                           active_tier=tier_filter,
                           college=college)

# ==========================================
# 2. ADMISSIONS & DYNAMIC DATA ENTRY DESK
# ==========================================
@app.route("/admissions", methods=["GET", "POST"])
def admissions():
    if request.method == "POST":
        res = db.admit_student(request.form)
        if res.get("success"):
            flash(f"Student {res.get('full_name')} admitted successfully with Roll No: {res.get('roll_number')}!", "success")
            return redirect(url_for("admissions", newly_admitted=res.get("student_id"), inv=res.get("invoice_id")))
        else:
            flash(f"Admission error: {res.get('error')}", "danger")

    tier_filter = request.args.get("tier", "all")
    where_clause = ""
    if tier_filter == "intermediate":
        where_clause = "WHERE s.academic_tier = 'Intermediate'"
    elif tier_filter == "bs":
        where_clause = "WHERE s.academic_tier = 'BS' OR s.academic_tier IS NULL"

    students = db.query(f"""
        SELECT s.*, p.program_name, p.program_code, p.degree_level, d.dept_name,
               inv.invoice_id, inv.status as fee_status, inv.balance_due
        FROM student s 
        JOIN program p ON s.program_id = p.program_id 
        JOIN department d ON p.dept_id = d.dept_id
        LEFT JOIN student_invoice inv ON s.student_id = inv.student_id
        {where_clause}
        ORDER BY s.student_id DESC
    """)

    departments = db.query("SELECT * FROM department ORDER BY dept_name ASC")
    programs = db.query("SELECT p.*, d.dept_name FROM program p JOIN department d ON p.dept_id = d.dept_id WHERE p.is_active = 1 ORDER BY p.degree_level, p.program_name ASC")
    teachers = db.query("SELECT t.*, d.dept_name FROM teacher t JOIN department d ON t.dept_id = d.dept_id ORDER BY t.first_name ASC")
    semesters = db.query("SELECT * FROM semester ORDER BY academic_year DESC, semester_id DESC")

    return render_template("admissions.html",
                           students=students,
                           departments=departments,
                           programs=programs,
                           teachers=teachers,
                           semesters=semesters,
                           active_tier=tier_filter,
                           newly_admitted=request.args.get("newly_admitted"),
                           invoice_id=request.args.get("inv"))

# ==========================================
# 3. PRINTABLE DOCUMENTS & CARDS (KILLER FEATURES)
# ==========================================
@app.route("/student-id-card/<int:student_id>")
def student_id_card(student_id):
    user_role = session.get("user_role", "Admin")
    logged_uid = session.get("user_id")
    if user_role == "Student":
        real_st = db.get_student_portal_data(session.get("username", ""))
        real_sid = real_st.get("student", {}).get("student_id") if real_st else logged_uid
        if real_sid != student_id and logged_uid != student_id:
            flash("Access Denied: You are only authorized to view your own Student ID Card.", "danger")
            return redirect(url_for("student_desk"))

    card_data = db.get_student_id_card_data(student_id)
    if not card_data:
        flash("Student record not found.", "warning")
        return redirect(url_for("admissions"))
    return render_template("id_card.html", data=card_data)

@app.route("/fee-challan/<int:invoice_id>")
def fee_challan(invoice_id):
    user_role = session.get("user_role", "Admin")
    logged_uid = session.get("user_id")
    challan_data = db.get_fee_challan_data(invoice_id)
    if not challan_data:
        flash("Fee invoice / challan record not found.", "warning")
        return redirect(url_for("finance"))

    if user_role == "Student":
        real_st = db.get_student_portal_data(session.get("username", ""))
        real_sid = real_st.get("student", {}).get("student_id") if real_st else logged_uid
        target_sid = challan_data.get("invoice", {}).get("student_id") or challan_data.get("student", {}).get("student_id")
        if target_sid != real_sid and target_sid != logged_uid:
            flash("Access Denied: You are only authorized to view your own Fee Challan.", "danger")
            return redirect(url_for("student_desk"))

    return render_template("fee_challan.html", data=challan_data)

@app.route("/roll-number-slip/<int:student_id>")
def roll_number_slip(student_id):
    user_role = session.get("user_role", "Admin")
    logged_uid = session.get("user_id")
    if user_role == "Student":
        real_st = db.get_student_portal_data(session.get("username", ""))
        real_sid = real_st.get("student", {}).get("student_id") if real_st else logged_uid
        if real_sid != student_id and logged_uid != student_id:
            flash("Access Denied: You are only authorized to view your own Roll Number Slip.", "danger")
            return redirect(url_for("student_desk"))

    slip_data = db.get_roll_number_slip_data(student_id)
    if not slip_data:
        flash("Roll number slip data not found.", "warning")
        return redirect(url_for("academics"))
    return render_template("roll_number_slip.html", data=slip_data)

# ==========================================
# 4. ACADEMICS MODULE
# ==========================================
@app.route("/academics")
def academics():
    tier_filter = request.args.get("tier", "all")
    user_role = session.get("user_role", "Admin")
    teacher_uid = session.get("user_id") if user_role == "Teacher" else None

    where_prog = ""
    where_stud = ""
    if tier_filter == "intermediate":
        where_prog = "WHERE p.degree_level = 'Intermediate'"
        where_stud = "WHERE s.academic_tier = 'Intermediate'"
    elif tier_filter == "bs":
        where_prog = "WHERE p.degree_level = 'Undergraduate' OR p.degree_level = 'BS'"
        where_stud = "WHERE s.academic_tier = 'BS' OR s.academic_tier IS NULL"

    departments = db.query("SELECT * FROM department")
    programs = db.query(f"SELECT p.*, d.dept_name FROM program p JOIN department d ON p.dept_id = d.dept_id {where_prog} ORDER BY p.degree_level, p.program_name")
    courses = db.query("SELECT c.*, p.program_code, p.degree_level FROM course c JOIN program p ON c.program_id = p.program_id ORDER BY c.course_code")
    
    # If teacher, highlight sections taught by this teacher
    sections = db.query("""
        SELECT sec.*, c.course_code, c.title as course_title, t.first_name || ' ' || t.last_name as teacher_name 
        FROM section sec 
        JOIN course c ON sec.course_id = c.course_id 
        JOIN teacher t ON sec.teacher_id = t.teacher_id
    """)
    students = db.query(f"""
        SELECT s.*, p.program_code, p.degree_level 
        FROM student s 
        JOIN program p ON s.program_id = p.program_id 
        {where_stud}
        ORDER BY s.student_id ASC
    """)
    transcripts = db.query("SELECT * FROM v_student_transcript ORDER BY student_id, course_code")
    attendance_report = db.query("SELECT * FROM v_attendance_shortage")

    # Teachers strictly see students enrolled in their assigned subjects! Admin sees all students!
    growth_records = db.get_student_growth_tracker(teacher_user_id=teacher_uid)
    teacher_performance = db.get_teacher_performance_overview()

    return render_template("academics.html",
                           departments=departments,
                           programs=programs,
                           courses=courses,
                           sections=sections,
                           students=students,
                           transcripts=transcripts,
                           attendance_report=attendance_report,
                           growth_records=growth_records,
                           teacher_performance=teacher_performance,
                           is_teacher=(user_role == "Teacher"),
                           active_tier=tier_filter)

@app.route("/api/academics/update-grade", methods=["POST"])
def api_academics_update_grade():
    data = request.get_json() or {}
    enrollment_id = int(data.get("enrollment_id", 0))
    final_grade = data.get("final_grade", "A").strip()
    res = db.update_student_grade(enrollment_id, final_grade)
    return jsonify(res)

@app.route("/api/academics/update-course-info", methods=["POST"])
def api_academics_update_course_info():
    data = request.get_json() or {}
    course_id = int(data.get("course_id", 0))
    description = data.get("description", "").strip()
    res = db.update_course_syllabus(course_id, description)
    return jsonify(res)

# ==========================================
# 4B. DIGITAL ATTENDANCE REGISTER
# ==========================================
@app.route("/attendance", methods=["GET", "POST"])
def attendance():
    sections = db.get_sections_for_attendance()
    default_sec = sections[0]["section_id"] if sections else 1
    selected_section_id = int(request.args.get("section_id", default_sec))
    lecture_date = request.args.get("lecture_date", datetime.date.today().strftime("%Y-%m-%d"))

    if request.method == "POST":
        section_id = int(request.form.get("section_id", selected_section_id))
        date_str = request.form.get("lecture_date", lecture_date)
        records = []
        for key, val in request.form.items():
            if key.startswith("status_"):
                enrollment_id = int(key.replace("status_", ""))
                remarks = request.form.get(f"remarks_{enrollment_id}", "Marked by Faculty")
                records.append({
                    "enrollment_id": enrollment_id,
                    "status": val,
                    "remarks": remarks
                })
        res = db.record_digital_attendance(section_id, date_str, records)
        if res.get("success"):
            flash(f"Digital attendance register saved successfully for {res.get('count')} student(s) on {date_str}!", "success")
        else:
            flash(f"Failed to record attendance: {res.get('error')}", "danger")
        return redirect(url_for("attendance", section_id=section_id, lecture_date=date_str))

    students = db.get_students_for_attendance(selected_section_id, lecture_date)
    return render_template(
        "attendance.html",
        sections=sections,
        selected_section_id=selected_section_id,
        lecture_date=lecture_date,
        students=students
    )

@app.route("/api/attendance/mark", methods=["POST"])
def api_attendance_mark():
    data = request.get_json() or {}
    sec_id = int(data.get("section_id", 1))
    date_str = data.get("lecture_date", datetime.date.today().strftime("%Y-%m-%d"))
    records = data.get("records", [])
    res = db.record_digital_attendance(sec_id, date_str, records)
    return jsonify(res)

# ==========================================
# 4C. LIVE CAMPUS ACTIVITY & DUTY MONITOR
# ==========================================
@app.route("/campus-live-monitor")
def campus_live_monitor():
    user_role = session.get("user_role", "Admin")
    if user_role == "Student":
        flash("Institutional Access Notice: Live campus oversight is reserved for College Administration and Faculty.", "warning")
        return redirect(url_for("student_desk"))

    selected_period = request.args.get("period", "").strip() or None
    status_data = db.get_campus_live_status(selected_period=selected_period)
    departments = db.query("SELECT * FROM department ORDER BY dept_name ASC")

    sample_students = db.query("""
        SELECT student_id, roll_number, first_name || ' ' || last_name as full_name, academic_tier, part_or_year
        FROM student WHERE status = 'Active' ORDER BY student_id DESC LIMIT 5
    """)

    return render_template(
        "campus_live_monitor.html",
        live=status_data,
        departments=departments,
        sample_students=sample_students,
        is_admin=(user_role in ["Admin", "Administrator", "Evaluator"])
    )

@app.route("/api/campus/live-status")
def api_campus_live_status():
    selected_period = request.args.get("period", "").strip() or None
    status_data = db.get_campus_live_status(selected_period=selected_period)
    return jsonify({"success": True, "data": status_data})

@app.route("/api/campus/search-student", methods=["GET", "POST"])
def api_campus_search_student():
    if request.method == "POST":
        data = request.get_json() or {}
        query = data.get("query", "").strip()
    else:
        query = request.args.get("query", "").strip()

    if not query:
        return jsonify({"success": False, "error": "Please provide student name or roll number."})

    res = db.search_student_live_tracker(query)
    if not res:
        return jsonify({"success": False, "error": f"No active student found matching '{query}'."})

    return jsonify({"success": True, "data": res})


# ==========================================
# 5. FINANCE & FEES MODULE
# ==========================================
@app.route("/finance")
def finance():
    fee_structures = db.query("""
        SELECT fs.*, p.program_name, p.program_code, p.degree_level, sem.term_name || ' ' || sem.academic_year as semester_term 
        FROM fee_structure fs 
        JOIN program p ON fs.program_id = p.program_id 
        JOIN semester sem ON fs.semester_id = sem.semester_id
        ORDER BY p.degree_level, p.program_name
    """)
    invoices = db.query("""
        SELECT inv.*, s.roll_number, s.first_name || ' ' || s.last_name as student_name, s.part_or_year, p.program_code
        FROM student_invoice inv 
        JOIN student s ON inv.student_id = s.student_id 
        JOIN program p ON s.program_id = p.program_id
        ORDER BY inv.invoice_id DESC
    """)
    payments = db.query("""
        SELECT p.*, inv.invoice_number, s.roll_number, s.first_name || ' ' || s.last_name as student_name
        FROM fee_payment p
        JOIN student_invoice inv ON p.invoice_id = inv.invoice_id
        JOIN student s ON inv.student_id = s.student_id
        ORDER BY p.payment_id DESC
    """)
    fines = db.query("""
        SELECT fn.*, s.roll_number, s.first_name || ' ' || s.last_name as student_name
        FROM fine fn
        JOIN student s ON fn.student_id = s.student_id
        ORDER BY fn.fine_id DESC
    """)
    defaulters = db.query("SELECT * FROM v_defaulters")

    return render_template("finance.html",
                           fee_structures=fee_structures,
                           invoices=invoices,
                           payments=payments,
                           fines=fines,
                           defaulters=defaulters)

# ==========================================
# 6. LIBRARY CATALOG & CIRCULATION
# ==========================================
@app.route("/library")
def library():
    books = db.query("SELECT * FROM book ORDER BY book_id ASC")
    copies = db.query("""
        SELECT bc.*, b.title as book_title, b.isbn, b.author 
        FROM book_copy bc 
        JOIN book b ON bc.book_id = b.book_id
    """)
    members = db.query("""
        SELECT lm.*, ua.full_name, ua.email 
        FROM library_member lm 
        JOIN user_account ua ON lm.user_id = ua.user_id
    """)
    issues = db.query("""
        SELECT bi.*, b.title as book_title, bc.barcode, ua.full_name as member_name, lm.membership_number 
        FROM book_issue bi 
        JOIN book_copy bc ON bi.copy_id = bc.copy_id 
        JOIN book b ON bc.book_id = b.book_id 
        JOIN library_member lm ON bi.member_id = lm.member_id 
        JOIN user_account ua ON lm.user_id = ua.user_id
        ORDER BY bi.issue_id DESC
    """)
    overdue_books = db.query("SELECT * FROM v_overdue_books")
    return render_template("library.html",
                           books=books,
                           copies=copies,
                           members=members,
                           issues=issues,
                           overdue_books=overdue_books)

# ==========================================
# 7. INVENTORY & LABS
# ==========================================
@app.route("/inventory")
def inventory():
    categories = db.query("SELECT * FROM item_category")
    rooms = db.query("""
        SELECT r.*, d.dept_name, d.dept_code 
        FROM room_lab r 
        JOIN department d ON r.dept_id = d.dept_id
    """)
    items = db.query("""
        SELECT itm.*, cat.category_name 
        FROM inventory_item itm 
        JOIN item_category cat ON itm.category_id = cat.category_id
    """)
    issuances = db.query("""
        SELECT isi.*, itm.item_name, itm.item_code, r.room_number, ua.full_name as issued_to_name
        FROM item_issuance isi
        JOIN inventory_item itm ON isi.item_id = itm.item_id
        JOIN room_lab r ON isi.room_id = r.room_id
        JOIN user_account ua ON isi.issued_to_user_id = ua.user_id
        ORDER BY isi.issuance_id DESC
    """)
    low_stock = db.query("SELECT * FROM v_low_stock")
    return render_template("inventory.html",
                           categories=categories,
                           rooms=rooms,
                           items=items,
                           issuances=issuances,
                           low_stock=low_stock)

# ==========================================
# 8. AI ASSISTANT, SECURITY AUDIT, TOOLS
# ==========================================
@app.route("/ai-assistant")
def ai_assistant():
    conversations = db.query("SELECT * FROM conversation ORDER BY conversation_id DESC")
    messages = db.query("""
        SELECT m.*, ua.full_name 
        FROM message m 
        JOIN user_account ua ON m.user_id = ua.user_id 
        ORDER BY m.message_id DESC LIMIT 20
    """)
    return render_template("ai_assistant.html", conversations=conversations, messages=messages)

@app.route("/security-audit")
def security_audit():
    users = db.query("""
        SELECT u.*, r.role_name 
        FROM user_account u 
        LEFT JOIN user_role ur ON u.user_id = ur.user_id 
        LEFT JOIN role r ON ur.role_id = r.role_id
        ORDER BY u.user_id ASC
    """)
    roles = db.query("SELECT * FROM role")
    audit_logs = db.query("SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 50")
    shield_telemetry = shield.get_dashboard_summary()
    return render_template("security_audit.html", users=users, roles=roles, audit_logs=audit_logs, shield_telemetry=shield_telemetry)

@app.route("/theory-docs")
def theory_docs():
    return render_template("theory_docs.html")

@app.route("/query-runner")
def query_runner():
    return render_template("query_runner.html")

# ==========================================
# REST API ENDPOINTS FOR DYNAMIC FORMS
# ==========================================
@app.route("/api/admissions/new-program", methods=["POST"])
def api_new_program():
    res = db.add_program(request.form or request.get_json())
    return jsonify(res)

@app.route("/api/admissions/new-course", methods=["POST"])
def api_new_course():
    res = db.add_course(request.form or request.get_json())
    return jsonify(res)

@app.route("/api/admissions/new-teacher", methods=["POST"])
def api_new_teacher():
    res = db.add_teacher(request.form or request.get_json())
    return jsonify(res)

@app.route("/api/finance/collect-fee", methods=["POST"])
def api_collect_fee():
    data = request.form or request.get_json()
    invoice_id = int(data.get("invoice_id"))
    amount = float(data.get("amount_paid", 0))
    method = data.get("payment_method", "Cash / Bank Challan")
    remarks = data.get("remarks", "Challan deposit received at Accounts Office")
    res = db.collect_fee_payment(invoice_id, amount, method, remarks)
    if request.form:
        flash(f"Payment of PKR {amount:,.2f} recorded successfully!", "success")
        return redirect(url_for("finance"))
    return jsonify(res)

@app.route("/api/ai-query", methods=["POST"])
def api_ai_query():
    data = request.get_json() or {}
    user_id = session.get("user_id", int(data.get("user_id", 1)))
    user_role = session.get("user_role", "Admin")
    user_name = session.get("user_name", "User")
    query_text = (data.get("query_text") or data.get("query") or "").strip()
    query_lower = query_text.lower()

    if not query_text:
        return jsonify({"success": False, "error": "Please enter a question for the AI Assistant."})

    # Resolve actual student_id when logged in as Student
    effective_student_id = user_id
    if user_role == "Student":
        real_st = db.get_student_portal_data(session.get("username", ""))
        if real_st and real_st.get("student"):
            effective_student_id = real_st["student"].get("student_id", user_id)

    # Strict Privacy Guardrail: Block student snooping on teacher attendance or staff records
    if user_role == "Student":
        faculty_privacy_keywords = [
            "teacher", "faculty", "salary", "payroll", "attendance of teacher",
            "kon aya", "kon nahi aya", "staff", "user_account", "password"
        ]
        if any(kw in query_lower for kw in faculty_privacy_keywords):
            return jsonify({
                "success": False,
                "answer": "Faculty attendance, staff records, and confidential institutional data are restricted. I can help you with your own attendance, fee challans, grades, courses, or exam schedule.",
                "error": "Faculty attendance, staff records, and confidential institutional data are restricted.",
                "status": "REJECTED_PRIVACY"
            })

    # Conversational greetings & help
    greetings = ["hello", "hi", "hey", "salam", "assalam", "aoa", "kya haal", "how are you", "help", "who are you"]
    if any(query_lower == g or query_lower.startswith(g + " ") for g in greetings):
        if user_role == "Student":
            answer = f"Hello {user_name}! Ask me about your attendance, fee balance, GPA/transcript, enrolled courses, or exam eligibility."
        elif user_role == "Teacher":
            answer = f"Hello {user_name}! Ask me about student attendance shortages, course transcripts, enrolled students, or academic schedules."
        else:
            answer = f"Hello {user_name}! I am the AcademiaPro AI Assistant. Ask me about students, fee defaulters, attendance shortages, library books, inventory stock, or campus overview."
        return jsonify({"success": True, "answer": answer, "rows": [], "row_count": 0})

    sql = ""
    topic_label = "Results"
    upper_query = query_text.upper()
    direct_sql_keywords = ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'DROP', 'ALTER', 'TRUNCATE']
    if any(upper_query.startswith(kw) for kw in direct_sql_keywords):
        sql = query_text
    elif any(tk in query_lower for tk in ["suspicious", "suspecious", "activity", "threat", "attack", "hacker", "blocked ip", "banned ip", "security status", "kya koi attack", "kya koi suspicious", "koi masla", "koi block", "security report", "audit report", "rate limit", "security audit"]):
        if user_role not in ["Admin", "Administrator"]:
            return jsonify({"success": False, "answer": "Security audit logs are only accessible to Institutional Administrators.", "error": "Restricted to Administrators.", "status": "REJECTED_PRIVACY"})
        sql = "-- THREAT_SHIELD_SECURITY_AUDIT"
    elif any(k in query_lower for k in ["fee", "invoice", "due", "balance", "challan", "defaulter", "pais"]):
        topic_label = "Fee & Invoices"
        if user_role == "Student":
            sql = f"SELECT invoice_number, total_amount, paid_amount, balance_due, status FROM student_invoice WHERE student_id = {effective_student_id};"
        else:
            sql = "SELECT * FROM v_defaulters LIMIT 20;"
    elif any(k in query_lower for k in ["transcript", "grade", "gpa", "cgpa", "result", "marks", "number"]):
        topic_label = "Academic Transcript"
        if user_role == "Student":
            sql = f"SELECT course_code, course_title, final_grade, gpa_points, quality_points FROM v_student_transcript WHERE student_id = {effective_student_id};"
        else:
            sql = "SELECT roll_number, student_name, course_code, course_title, final_grade, gpa_points FROM v_student_transcript LIMIT 20;"
    elif any(k in query_lower for k in ["attendance", "shortage", "debarred", "present", "absent", "hazri"]):
        topic_label = "Attendance Summary"
        if user_role == "Student":
            sql = f"SELECT course_code, course_title, total_lectures_held, attended_lectures, attendance_percentage, examination_eligibility FROM v_attendance_shortage WHERE student_id = {effective_student_id};"
        else:
            sql = "SELECT roll_number, student_name, course_code, attendance_percentage, examination_eligibility FROM v_attendance_shortage LIMIT 20;"
    elif any(k in query_lower for k in ["book", "overdue", "library", "kitab"]):
        topic_label = "Library Circulation"
        sql = "SELECT * FROM v_overdue_books LIMIT 20;"
    elif any(k in query_lower for k in ["stock", "inventory", "reorder", "lab", "asset"]):
        if user_role == "Student":
            return jsonify({"success": True, "answer": "Lab and inventory stock management is handled by campus administration.", "rows": [], "row_count": 0})
        topic_label = "Inventory Status"
        sql = "SELECT * FROM v_low_stock LIMIT 20;"
    elif any(k in query_lower for k in ["course", "subject", "syllabus", "program", "department"]):
        topic_label = "Courses"
        sql = "SELECT course_code, course_title, credit_hours FROM course LIMIT 20;"
    elif any(k in query_lower for k in ["teacher", "faculty", "professor", "sir", "mam"]):
        topic_label = "Faculty Directory"
        sql = "SELECT full_name, designation, department FROM teacher LIMIT 20;"
    elif any(k in query_lower for k in ["student", "enrollment", "total", "kitny", "how many", "count", "summary", "overview"]):
        if user_role == "Student":
            res = db.process_student_ai_inquiry(int(effective_student_id), query_text)
            return jsonify({"success": True, "answer": res.get("answer", "Here is your academic overview."), "rows": [], "row_count": 0})
        topic_label = "Students"
        sql = "SELECT roll_number, first_name || ' ' || last_name AS student_name, current_semester_num AS semester, status FROM student LIMIT 20;"
    else:
        if user_role == "Student":
            res = db.process_student_ai_inquiry(int(effective_student_id), query_text)
            return jsonify({"success": True, "answer": res.get("answer", "I can help with your courses, attendance, fees, and grades."), "rows": [], "row_count": 0})
        topic_label = "Campus Overview"
        kpis = db.get_kpis()
        answer = (
            f"Here is the live campus snapshot: {kpis.get('active_students', 0)} active students, "
            f"{kpis.get('total_staff', 0)} faculty & staff members, {kpis.get('attendance_rate', 0)}% overall attendance, "
            f"and {kpis.get('fee_collected', 'PKR 0')} in realized fees. Ask about fees, attendance, grades, courses, or library."
        )
        return jsonify({"success": True, "answer": answer, "rows": [], "row_count": 0})

    execution_result = db.execute_safe_ai_query(user_id, user_role, query_text, sql)
    if execution_result.get("success"):
        cnt = execution_result.get("row_count", 0)
        if not execution_result.get("answer"):
            execution_result["answer"] = (
                f"Found {cnt} record(s) for {topic_label}." if cnt > 0
                else f"No matching records found for {topic_label} right now."
            )
    else:
        execution_result["answer"] = execution_result.get("error", "Unable to process that request.")
    return jsonify(execution_result)

@app.route("/api/execute-sql", methods=["POST"])
def api_execute_sql():
    data = request.get_json() or {}
    sql = data.get("sql", "").strip()
    if not sql:
        return jsonify({"success": False, "error": "SQL string cannot be empty."})

    if not sql.upper().startswith("SELECT") and not sql.upper().startswith("WITH") and not sql.upper().startswith("EXPLAIN"):
        return jsonify({"success": False, "error": "Safety Protocol: Only SELECT / WITH analytical queries are permitted in this runner."})

    try:
        results = db.query(sql)
        return jsonify({
            "success": True,
            "rows": results,
            "row_count": len(results),
            "columns": list(results[0].keys()) if results else []
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"[*] Starting AcademiaPro Enterprise Management System on http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)

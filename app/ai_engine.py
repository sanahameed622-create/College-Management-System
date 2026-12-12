"""
AcademiaPro Intelligent AI Engine
Handles:
1. Optional LLM integration (GEMINI_API_KEY / OPENAI_API_KEY if configured)
2. Deep Dynamic Relational Database Querying (students, faculty, courses, fees, attendance, library, inventory, analytics)
3. Math Evaluator + Live Knowledge Lookup (Wikipedia REST / DuckDuckGo) for any general or study question
"""
import re
import json
import urllib.request
import urllib.parse
from typing import Dict, Any, List, Optional


def _safe_math_eval(text: str) -> Optional[str]:
    """Safely evaluates simple arithmetic expressions in user questions."""
    cleaned = text.lower().strip()
    # Handle percentage questions like "15% of 2000"
    pct_match = re.search(r'(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)', cleaned)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        val = (pct / 100.0) * base
        return f"{pct:g}% of {base:g} = {val:g}"

    # Extract pure math expression if present
    expr = re.sub(r'^(what is|calculate|compute|solve|eval|evaluate|=)\s*', '', cleaned)
    expr = expr.replace('x', '*').replace('×', '*').replace('÷', '/').strip(' ?=')
    if re.fullmatch(r'[\d\s\+\-\*\/\(\)\.]{3,50}', expr) and any(op in expr for op in ['+', '-', '*', '/']):
        try:
            result = eval(expr, {"__builtins__": {}}, {})
            if isinstance(result, (int, float)):
                return f"{expr} = {round(result, 4) if isinstance(result, float) else result}"
        except Exception:
            pass
    return None


def _clean_topic_for_search(query: str) -> str:
    q = query.strip()
    prefixes = [
        r'^what is (a |an |the )?',
        r'^who is (a |an |the )?',
        r'^who was (a |an |the )?',
        r'^explain (me )?(about )?(the )?',
        r'^define (the )?',
        r'^tell me about (the )?',
        r'^how does ',
        r'^what are (the )?',
        r'^kya hai ',
    ]
    low = q.lower()
    for p in prefixes:
        low = re.sub(p, '', low)
    low = re.sub(r'[?!.]+$', '', low).strip()
    return low


def _fetch_live_knowledge(query: str) -> Optional[str]:
    """Fetches a concise factual summary from Wikipedia REST or DuckDuckGo Instant Answer."""
    topic = _clean_topic_for_search(query)
    if not topic or len(topic) < 2:
        return None

    headers = {'User-Agent': 'AcademiaPro-AI/1.0 (Educational ERP)'}

    # 1. Try Wikipedia Search (ranked by relevance) + Summary API
    try:
        search_url = (
            "https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=1&format=json&srsearch="
            + urllib.parse.quote(topic)
        )
        req = urllib.request.Request(search_url, headers=headers)
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            search_data = json.loads(resp.read().decode("utf-8"))
            hits = search_data.get("query", {}).get("search", [])
            if hits:
                best_title = hits[0]["title"]
                sum_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(best_title.replace(" ", "_"))
                req2 = urllib.request.Request(sum_url, headers=headers)
                with urllib.request.urlopen(req2, timeout=2.5) as resp2:
                    summary_json = json.loads(resp2.read().decode("utf-8"))
                    extract = summary_json.get("extract", "").strip()
                    if extract and len(extract) > 25:
                        sentences = re.split(r'(?<=[.!?])\s+', extract)
                        return " ".join(sentences[:3])
    except Exception:
        pass

    # 2. Try DuckDuckGo Instant Answer
    try:
        ddg_url = "https://api.duckduckgo.com/?q=" + urllib.parse.quote(topic) + "&format=json&no_html=1&skip_disambig=1"
        req = urllib.request.Request(ddg_url, headers=headers)
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            ddg = json.loads(resp.read().decode("utf-8"))
            abstract = (ddg.get("AbstractText") or "").strip()
            if abstract:
                return abstract
    except Exception:
        pass

    return None


def answer_any_question(db, user_id: int, user_role: str, user_name: str, query_text: str, username: str = "") -> Dict[str, Any]:
    """
    Processes ANY natural language question from any role and returns a conversational
    AI response (plus optional structured table rows).
    """
    q = query_text.strip()
    ql = q.lower()

    if not q:
        return {"success": False, "answer": "Please type a question.", "rows": [], "row_count": 0}

    # Resolve student_id if Student
    effective_student_id = user_id
    if user_role == "Student":
        real_st = db.get_student_portal_data(username or "")
        if real_st and real_st.get("student"):
            effective_student_id = real_st["student"].get("student_id", user_id)

    # Privacy Guardrail for Students
    if user_role == "Student":
        privacy_kw = ["salary", "payroll", "password", "user_account", "teacher attendance", "attendance of teacher", "staff attendance", "kon aya", "kon nahi aya"]
        if any(kw in ql for kw in privacy_kw):
            return {
                "success": False,
                "status": "REJECTED_PRIVACY",
                "answer": "Confidential staff payroll, passwords, and teacher attendance records are restricted. I can help you with your own attendance, fees, grades, courses, or study questions.",
                "error": "Restricted institutional data.",
                "rows": [],
                "row_count": 0
            }

    # 1. Greetings
    greetings = ["hello", "hi", "hey", "salam", "assalam", "aoa", "kya haal", "how are you", "good morning", "good evening"]
    if any(ql == g or ql.startswith(g + " ") for g in greetings) and len(ql.split()) <= 4:
        return {
            "success": True,
            "answer": f"Hello {user_name}! Ask me anything — campus records, specific students, fees, attendance, grades, math calculations, or any study topic.",
            "rows": [],
            "row_count": 0
        }

    # 2. Direct SQL (Admin/Teacher/Staff read-only)
    if any(ql.upper().startswith(kw) for kw in ["SELECT ", "INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE "]):
        res = db.execute_safe_ai_query(user_id, user_role, q, q)
        if res.get("success"):
            res["answer"] = f"Executed query and returned {res.get('row_count', 0)} record(s)."
        else:
            res["answer"] = res.get("error", "Query blocked by security protocol.")
        return res

    # 3. Math Calculation
    math_ans = _safe_math_eval(q)
    if math_ans:
        return {"success": True, "answer": math_ans, "rows": [], "row_count": 0}

    # 4. Security Audit (Admin only)
    if any(k in ql for k in ["suspicious", "threat", "attack", "hacker", "blocked ip", "banned ip", "locked account", "security"]):
        if user_role not in ["Admin", "Administrator"]:
            return {"success": False, "status": "REJECTED_PRIVACY", "answer": "Security audit logs are restricted to Administrators.", "rows": [], "row_count": 0}
        res = db.execute_safe_ai_query(user_id, user_role, q, "-- THREAT_SHIELD_SECURITY_AUDIT")
        res["answer"] = res.get("summary") or "Security audit status retrieved."
        return res

    # 4b. Absent Teachers & Their Scheduled Lectures / Classes (English + Roman Urdu)
    absent_markers = ["nhi ay", "nahi ay", "nahi aye", "nhi aaye", "nahi aaye", "absent", "on leave", "chutti", "not present", "missing", "leave"]
    teacher_markers = ["teacher", "teachers", "faculty", "sir", "madam", "ustad", "lecturer", "professor"]
    lecture_markers = ["lecture", "lectures", "class", "classes", "timetable", "schedule", "room", "hall", "section", "parhata", "teaches", "period"]

    if any(a in ql for a in absent_markers) and (any(t in ql for t in teacher_markers) or any(l in ql for l in lecture_markers)):
        # Check if user named a specific teacher
        teachers = db.query("SELECT teacher_id, first_name, last_name FROM teacher")
        matched_teacher = None
        for t in teachers:
            fn = (t.get("first_name") or "").lower()
            ln = (t.get("last_name") or "").lower()
            if (fn and fn in ql) or (ln and ln in ql):
                matched_teacher = t
                break

        if matched_teacher:
            rows = db.query(
                """
                SELECT t.first_name || ' ' || t.last_name AS teacher_name,
                       c.course_code, c.title AS course_title,
                       p.program_code, s.section_name AS class_section,
                       s.room_number, s.enrolled_count
                FROM section s
                JOIN teacher t ON s.teacher_id = t.teacher_id
                JOIN course c ON s.course_id = c.course_id
                LEFT JOIN program p ON c.program_id = p.program_id
                WHERE t.teacher_id = ?
                ORDER BY c.course_code, s.section_name
                """,
                (matched_teacher["teacher_id"],)
            )
            t_full = f"{matched_teacher['first_name']} {matched_teacher['last_name']}"
            return {
                "success": True,
                "answer": f"{t_full} ke {len(rows)} assigned lecture(s)/class(es) hain (room aur section details niche table mein hain). Note: System mein daily teacher attendance register alag se mark nahi hua, is liye unke sab scheduled lectures dikhaye ja rahe hain.",
                "rows": rows,
                "row_count": len(rows)
            }

        rows = db.query(
            """
            SELECT t.employee_code, t.first_name || ' ' || t.last_name AS teacher_name,
                   c.course_code, c.title AS course_title,
                   p.program_code, s.section_name AS class_section,
                   s.room_number, s.enrolled_count
            FROM section s
            JOIN teacher t ON s.teacher_id = t.teacher_id
            JOIN course c ON s.course_id = c.course_id
            LEFT JOIN program p ON c.program_id = p.program_id
            ORDER BY t.first_name, c.course_code
            """
        )
        return {
            "success": True,
            "answer": f"System mein abhi daily teacher attendance (absent/present) log alag se mark nahi hota (sirf student lecture attendance track hoti hai). Niche sab {len(rows)} scheduled faculty lectures, classes/sections aur rooms ki complete list hai taaki aap absent teacher ke lectures aur class dekh sakein.",
            "rows": rows,
            "row_count": len(rows)
        }

    # 4c. Lectures / Classes / Timetable / Rooms Schedule
    if any(l in ql for l in lecture_markers):
        rows = db.query(
            """
            SELECT c.course_code, c.title AS course_title,
                   p.program_code, s.section_name AS class_section,
                   s.room_number,
                   t.first_name || ' ' || t.last_name AS teacher_name,
                   s.enrolled_count
            FROM section s
            JOIN course c ON s.course_id = c.course_id
            LEFT JOIN teacher t ON s.teacher_id = t.teacher_id
            LEFT JOIN program p ON c.program_id = p.program_id
            ORDER BY c.course_code, s.section_name
            LIMIT 25
            """
        )
        return {
            "success": True,
            "answer": f"Found {len(rows)} scheduled lecture section(s) with assigned teachers, classes, and rooms.",
            "rows": rows,
            "row_count": len(rows)
        }

    # 4d. Student Absent / Not Present / Late / Present Lists (English + Roman Urdu)
    negation_markers = ["nhi", "nahi", "na ", "not ", "absent", "ghair", "chutti", "missing", "bunk", "miss"]
    presence_markers = ["present", "hazir", "aya", "ay", "aye", "aaye", "attendance", "hazri"]
    student_markers = ["student", "students", "bachy", "bachon", "talba", "class", "roll", "list"]

    asks_absent_students = (
        ("absent" in ql and not any(t in ql for t in teacher_markers))
        or (any(n in ql for n in negation_markers) and any(p in ql for p in presence_markers) and not any(t in ql for t in teacher_markers))
        or ("late" in ql and any(s in ql for s in student_markers))
    )
    asks_present_students = (
        any(p in ql for p in ["present", "hazir"])
        and any(s in ql for s in student_markers)
        and not any(n in ql for n in negation_markers)
        and not any(t in ql for t in teacher_markers)
    )

    if asks_absent_students or asks_present_students:
        if user_role == "Student":
            rows = db.query("SELECT course_code, course_title, total_lectures_held, attended_lectures, attendance_percentage, examination_eligibility FROM v_attendance_shortage WHERE student_id = ?", (effective_student_id,))
            return {"success": True, "answer": f"Here is your personal attendance record across {len(rows)} course(s)." if rows else "No attendance records found for your account yet.", "rows": rows, "row_count": len(rows)}

        import datetime as _dt
        today_iso = _dt.date.today().isoformat()
        want_status = ("Present",) if asks_present_students else (("Late",) if "late" in ql and "absent" not in ql and "nhi" not in ql and "nahi" not in ql else ("Absent", "Late"))
        placeholders = ",".join("?" for _ in want_status)

        rows_today = db.query(
            f"""
            SELECT st.roll_number, st.first_name || ' ' || st.last_name AS student_name,
                   c.course_code, c.title AS course_title, s.section_name AS class_section,
                   s.room_number, a.lecture_date, a.status, a.remarks
            FROM attendance a
            JOIN enrollment e ON a.enrollment_id = e.enrollment_id
            JOIN student st ON e.student_id = st.student_id
            JOIN section s ON e.section_id = s.section_id
            JOIN course c ON s.course_id = c.course_id
            WHERE a.lecture_date = ? AND a.status IN ({placeholders})
            ORDER BY st.roll_number ASC
            """,
            (today_iso, *want_status)
        )
        if rows_today:
            label = "present" if asks_present_students else "absent / late"
            return {
                "success": True,
                "answer": f"Aaj ({today_iso}) {len(rows_today)} {label} student record(s) mile hain:",
                "rows": rows_today,
                "row_count": len(rows_today)
            }

        # Fallback to latest marked attendance records so user always gets real data
        rows_latest = db.query(
            f"""
            SELECT st.roll_number, st.first_name || ' ' || st.last_name AS student_name,
                   c.course_code, c.title AS course_title, s.section_name AS class_section,
                   s.room_number, a.lecture_date, a.status, a.remarks
            FROM attendance a
            JOIN enrollment e ON a.enrollment_id = e.enrollment_id
            JOIN student st ON e.student_id = st.student_id
            JOIN section s ON e.section_id = s.section_id
            JOIN course c ON s.course_id = c.course_id
            WHERE a.status IN ({placeholders})
            ORDER BY a.lecture_date DESC, st.roll_number ASC
            LIMIT 25
            """,
            want_status
        )
        label = "present" if asks_present_students else "absent / late"
        if rows_latest:
            latest_dt = rows_latest[0]["lecture_date"]
            return {
                "success": True,
                "answer": f"Aaj ({today_iso}) ki attendance abhi mark nahi hui, lekin latest marked records (as of {latest_dt}) mein {len(rows_latest)} {label} student(s) hain:",
                "rows": rows_latest,
                "row_count": len(rows_latest)
            }
        return {
            "success": True,
            "answer": f"Abhi tak kisi student ka {label} record mark nahi hua.",
            "rows": [],
            "row_count": 0
        }

    # 4e. Parent Alerts / Weekly Progress Reports
    if any(k in ql for k in ["parent", "guardian", "whatsapp", "weekly report", "progress report", "walid", "waldain"]):
        db._ensure_parent_tables()
        rows = db.query("""
            SELECT a.alert_type, st.roll_number, st.first_name || ' ' || st.last_name AS student_name,
                   a.course_code, a.lecture_timing, a.lecture_date, a.channel, a.delivery_status
            FROM parent_alert_log a
            JOIN student st ON a.student_id = st.student_id
            ORDER BY a.alert_id DESC LIMIT 20
        """)
        return {
            "success": True,
            "answer": f"Found {len(rows)} parent portal alert(s) / weekly progress report(s).",
            "rows": rows,
            "row_count": len(rows)
        }

    # 5. Top / Highest / Best Rankings
    if any(k in ql for k in ["top student", "highest gpa", "best student", "topper", "highest grade"]):
        rows = db.query("SELECT roll_number, student_name, course_code, final_grade, gpa_points FROM v_student_transcript ORDER BY gpa_points DESC LIMIT 10")
        if rows:
            top = rows[0]
            return {"success": True, "answer": f"Top academic performance: {top['student_name']} ({top['roll_number']}) scored {top['final_grade']} ({top['gpa_points']} GPA) in {top['course_code']}.", "rows": rows, "row_count": len(rows)}

    if any(k in ql for k in ["lowest attendance", "short attendance", "debarred", "shortage", "attendance", "hazri", "kam hazri"]):
        if user_role == "Student":
            rows = db.query("SELECT course_code, course_title, total_lectures_held, attended_lectures, attendance_percentage, examination_eligibility FROM v_attendance_shortage WHERE student_id = ?", (effective_student_id,))
            return {"success": True, "answer": f"Here is your attendance record across {len(rows)} course(s)." if rows else "No attendance records found for your account yet.", "rows": rows, "row_count": len(rows)}
        rows = db.query("SELECT roll_number, student_name, course_code, attendance_percentage, examination_eligibility FROM v_attendance_shortage ORDER BY attendance_percentage ASC LIMIT 20")
        return {"success": True, "answer": f"Found {len(rows)} student attendance record(s) sorted from lowest percentage.", "rows": rows, "row_count": len(rows)}

    # 6. Fees / Invoices / Defaulters
    if any(k in ql for k in ["fee", "fees", "invoice", "due", "balance", "challan", "defaulter", "paid", "revenue", "collected", "baqi", "paisay", "jama"]):
        if user_role == "Student":
            rows = db.query("SELECT invoice_number, total_amount, paid_amount, balance_due, status FROM student_invoice WHERE student_id = ?", (effective_student_id,))
            return {"success": True, "answer": f"Found {len(rows)} fee invoice(s) on your account." if rows else "You have no pending fee invoices.", "rows": rows, "row_count": len(rows)}
        kpis = db.get_kpis()
        rows = db.query("SELECT * FROM v_defaulters LIMIT 20")
        return {
            "success": True,
            "answer": f"Total realized fees: {kpis.get('fee_collected', 'PKR 0')}, Receivable dues: {kpis.get('fee_receivable', 'PKR 0')}. Showing {len(rows)} defaulter record(s).",
            "rows": rows,
            "row_count": len(rows)
        }

    # 7. Grades / Transcript / GPA
    if any(k in ql for k in ["transcript", "grade", "gpa", "cgpa", "result", "marks", "number", "pass", "fail"]):
        if user_role == "Student":
            rows = db.query("SELECT course_code, course_title, final_grade, gpa_points, quality_points FROM v_student_transcript WHERE student_id = ?", (effective_student_id,))
            return {"success": True, "answer": f"Found {len(rows)} graded course(s) in your transcript." if rows else "No graded courses recorded yet.", "rows": rows, "row_count": len(rows)}
        rows = db.query("SELECT roll_number, student_name, course_code, course_title, final_grade, gpa_points FROM v_student_transcript LIMIT 20")
        return {"success": True, "answer": f"Showing {len(rows)} student grade record(s).", "rows": rows, "row_count": len(rows)}

    # 8. Library / Books
    if any(k in ql for k in ["book", "books", "kitab", "kitabein", "overdue", "library", "author", "isbn"]):
        rows = db.query("SELECT * FROM v_overdue_books LIMIT 20")
        if not rows:
            rows = db.query("SELECT book_id, title, author, publisher, category FROM book LIMIT 15")
        return {"success": True, "answer": f"Found {len(rows)} library book record(s).", "rows": rows, "row_count": len(rows)}

    # 9. Inventory / Stock
    if any(k in ql for k in ["stock", "inventory", "reorder", "lab", "asset", "equipment", "saman"]):
        if user_role == "Student":
            return {"success": True, "answer": "Lab & inventory management is handled by administration.", "rows": [], "row_count": 0}
        rows = db.query("SELECT * FROM v_low_stock LIMIT 20")
        if not rows:
            rows = db.query("SELECT item_code, item_name, total_stock, available_stock, min_reorder_level FROM inventory_item LIMIT 15")
        return {"success": True, "answer": f"Found {len(rows)} inventory item(s).", "rows": rows, "row_count": len(rows)}

    # 10. Courses / Programs
    if any(k in ql for k in ["course", "courses", "subject", "subjects", "program", "bs ", "fsc", "ics", "degree", "semester", "credit"]):
        rows = db.query("SELECT course_code, title AS course_title, credit_hours FROM course LIMIT 25")
        progs = db.query("SELECT program_code, program_name, degree_level FROM program LIMIT 15")
        if "program" in ql or "degree" in ql:
            return {"success": True, "answer": f"The college offers {len(progs)} academic program(s).", "rows": progs, "row_count": len(progs)}
        return {"success": True, "answer": f"Found {len(rows)} course(s) in the curriculum.", "rows": rows, "row_count": len(rows)}

    # 11. Teachers / Faculty
    if any(k in ql for k in ["teacher", "teachers", "faculty", "professor", "lecturer", "sir", "dr ", "teaches", "ustad"]):
        rows = db.query("SELECT employee_code, first_name || ' ' || last_name AS full_name, designation, qualification, email FROM teacher LIMIT 20")
        return {"success": True, "answer": f"Found {len(rows)} faculty member(s).", "rows": rows, "row_count": len(rows)}

    # 12. Campus Overview / Counts
    if any(k in ql for k in ["overview", "summary", "how many", "total student", "kitny", "kitne", "campus", "dashboard", "stats", "bachy", "talba"]):
        kpis = db.get_kpis()
        return {
            "success": True,
            "answer": (
                f"Campus Summary: {kpis.get('active_students', 0)} active students "
                f"(Inter: {kpis.get('inter_students', 0)}, BS: {kpis.get('bs_students', 0)}), "
                f"{kpis.get('total_staff', 0)} staff members ({kpis.get('faculty_members', 0)} faculty), "
                f"{kpis.get('attendance_rate', 0)}% attendance rate, and {kpis.get('fee_collected', 'PKR 0')} collected."
            ),
            "rows": [],
            "row_count": 0
        }

    # 12b. Conceptual / General Knowledge Questions (run before fuzzy DB word match so "What is database normalization?" explains the concept)
    conceptual_prefixes = ("what is ", "what are ", "explain ", "define ", "who was ", "how does ", "why is ", "difference between ", "tell me about ")
    campus_nouns = ("student", "roll", "teacher", "faculty", "course", "subject", "college", "campus", "fee", "attendance", "gpa", "cgpa", "library", "book", "inventory")
    if ql.startswith(conceptual_prefixes) and not any(cn in ql for cn in campus_nouns):
        live_ans = _fetch_live_knowledge(q)
        if live_ans:
            return {"success": True, "answer": live_ans, "rows": [], "row_count": 0}

    # 13. Dynamic Entity Search (Check if user mentioned a specific student name, roll number, or course)
    if user_role != "Student":
        stopwords = {
            "who", "what", "where", "when", "show", "find", "tell", "about", "give", "list",
            "the", "are", "is", "was", "were", "student", "students", "info", "details", "data",
            "kon", "kya", "kis", "ky", "ke", "ka", "ki", "mein", "nhi", "nahi", "aaj", "thy",
            "the", "hain", "hai", "aur", "bhi", "sab", "un", "unke", "unko", "ay", "aye", "aaye"
        }
        words = [w for w in re.findall(r'[a-zA-Z0-9\-_]{3,}', q) if w.lower() not in stopwords]
        for w in words[:3]:
            like = f"%{w}%"
            st_rows = db.query(
                "SELECT roll_number, first_name || ' ' || last_name AS student_name, current_semester_num AS semester, email, status FROM student WHERE roll_number LIKE ? OR first_name LIKE ? OR last_name LIKE ? LIMIT 10",
                (like, like, like)
            )
            if st_rows:
                return {"success": True, "answer": f"Found {len(st_rows)} student match(es) for '{w}'.", "rows": st_rows, "row_count": len(st_rows)}

            tc_rows = db.query(
                "SELECT employee_code, first_name || ' ' || last_name AS full_name, designation, email FROM teacher WHERE first_name LIKE ? OR last_name LIKE ? OR designation LIKE ? LIMIT 10",
                (like, like, like)
            )
            if tc_rows:
                return {"success": True, "answer": f"Found {len(tc_rows)} faculty match(es) for '{w}'.", "rows": tc_rows, "row_count": len(tc_rows)}

            cr_rows = db.query(
                "SELECT course_code, title AS course_title, credit_hours FROM course WHERE course_code LIKE ? OR title LIKE ? LIMIT 10",
                (like, like)
            )
            if cr_rows:
                return {"success": True, "answer": f"Found {len(cr_rows)} course match(es) for '{w}'.", "rows": cr_rows, "row_count": len(cr_rows)}

        if any(s in ql for s in ["student", "students", "bachy", "bachon", "talba"]):
            all_st = db.query("SELECT roll_number, first_name || ' ' || last_name AS student_name, academic_tier, current_semester_num AS semester, status FROM student ORDER BY student_id ASC LIMIT 25")
            return {"success": True, "answer": f"Showing {len(all_st)} active/enrolled student(s).", "rows": all_st, "row_count": len(all_st)}

    # 14. Live General Knowledge & Study Assistant (Wikipedia / DuckDuckGo)
    live_ans = _fetch_live_knowledge(q)
    if live_ans:
        return {"success": True, "answer": live_ans, "rows": [], "row_count": 0}

    # 15. Helpful conversational fallback if nothing matched
    return {
        "success": True,
        "answer": f"I checked our campus records and knowledge base for '{q}', but couldn't find an exact match. Try asking about a student name/roll number, courses, fees, attendance, math calculations, or a specific study topic.",
        "rows": [],
        "row_count": 0
    }

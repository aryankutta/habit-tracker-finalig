from flask import Flask, render_template, request, redirect, session, flash
import sqlite3
from datetime import date, datetime

app = Flask(__name__)
app.secret_key = "habitflow_secret_2024"
DATABASE = "database.db"

# ── DB HELPERS ──────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    db = get_db()

    db.execute('''CREATE TABLE IF NOT EXISTS users (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT)''')

    # Daily habits (fixed chores that reset every day)
    db.execute('''CREATE TABLE IF NOT EXISTS daily_habits (
        id      INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        name    TEXT)''')

    # Daily habit completions (one row per habit per day)
    db.execute('''CREATE TABLE IF NOT EXISTS daily_completions (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        daily_habit_id INTEGER,
        date          TEXT)''')

    # Extra tasks / tracked habits
    db.execute('''CREATE TABLE IF NOT EXISTS habits (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER,
        name       TEXT,
        category   TEXT,
        kind       TEXT,   -- 'good' or 'bad'
        has_time   INTEGER DEFAULT 0)''')

    # Habit log entries
    db.execute('''CREATE TABLE IF NOT EXISTS tracking (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        habit_id   INTEGER,
        date       TEXT,
        time_start TEXT,
        duration   INTEGER,  -- minutes, 0 if no time
        status     INTEGER DEFAULT 1)''')

    db.commit()

init_db()

# ── SUGGESTIONS ─────────────────────────────────────────────
SUGGESTIONS = {
    "Study":    ["Read a textbook", "Revise notes", "Practice coding", "Watch a lecture", "Solve problems"],
    "Fitness":  ["Go to the gym", "Morning run", "Do yoga", "Take a walk", "Home workout"],
    "Personal": ["Read a book", "Journal writing", "Meditate", "Clean workspace", "Call a friend"],
    "Mood":     ["Listen to music", "Watch a movie", "Spend time with family", "Cook a meal", "Go outside"],
}

DEFAULT_DAILY = [
    "Wake up on time", "Drink water", "Morning stretch", "Take a shower", "Make the bed"
]

# ── PRODUCTIVITY SCORE ───────────────────────────────────────
def get_productivity_score(user_id, today):
    db = get_db()
    logs = db.execute('''
        SELECT h.kind FROM tracking t
        JOIN habits h ON t.habit_id = h.id
        WHERE h.user_id=? AND t.date=?
    ''', (user_id, today)).fetchall()

    score = 50  # neutral start
    for log in logs:
        if log['kind'] == 'good':
            score = min(100, score + 10)
        else:
            score = max(0, score - 10)
    return score

# ── ROUTES ──────────────────────────────────────────────────

@app.route('/')
def home():
    return redirect('/dashboard' if 'user_id' in session else '/login')

# ── AUTH ────────────────────────────────────────────────────

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        db = get_db()
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            flash("Username already taken. Please choose another.", "error")
            return render_template('register.html')
        db.execute("INSERT INTO users (username, password) VALUES (?,?)", (username, password))
        db.commit()
        flash("Account created! Please sign in.", "success")
        return redirect('/login')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (request.form['username'], request.form['password'])
        ).fetchone()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            return redirect('/dashboard')
        flash("Incorrect username or password. Please try again.", "error")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

# ── DAILY HABITS ────────────────────────────────────────────

@app.route('/add_daily', methods=['POST'])
def add_daily():
    if 'user_id' not in session:
        return redirect('/login')
    name = request.form.get('daily_name', '').strip()
    if name:
        db = get_db()
        db.execute("INSERT INTO daily_habits (user_id, name) VALUES (?,?)",
                   (session['user_id'], name))
        db.commit()
    return redirect('/dashboard#daily')

@app.route('/delete_daily/<int:id>')
def delete_daily(id):
    if 'user_id' not in session:
        return redirect('/login')
    db = get_db()
    db.execute("DELETE FROM daily_habits WHERE id=? AND user_id=?",
               (id, session['user_id']))
    db.execute("DELETE FROM daily_completions WHERE daily_habit_id=?", (id,))
    db.commit()
    return redirect('/dashboard#daily')

@app.route('/toggle_daily/<int:id>')
def toggle_daily(id):
    if 'user_id' not in session:
        return redirect('/login')
    db = get_db()
    today = date.today().isoformat()
    existing = db.execute(
        "SELECT id FROM daily_completions WHERE daily_habit_id=? AND date=?",
        (id, today)
    ).fetchone()
    if existing:
        db.execute("DELETE FROM daily_completions WHERE id=?", (existing['id'],))
    else:
        db.execute("INSERT INTO daily_completions (daily_habit_id, date) VALUES (?,?)",
                   (id, today))
    db.commit()
    return redirect('/dashboard#daily')

# ── EXTRA HABITS ─────────────────────────────────────────────

@app.route('/dashboard', methods=['GET', 'POST'])
def dashboard():
    if 'user_id' not in session:
        return redirect('/login')

    db = get_db()
    today = date.today().isoformat()

    if request.method == 'POST':
        name     = request.form.get('habit', '').strip()
        category = request.form.get('category', 'Personal')
        kind     = request.form.get('kind', 'good')
        has_time = 1 if request.form.get('has_time') == '1' else 0
        if name:
            db.execute(
                "INSERT INTO habits (user_id, name, category, kind, has_time) VALUES (?,?,?,?,?)",
                (session['user_id'], name, category, kind, has_time)
            )
            db.commit()
        return redirect('/dashboard')

    # ── DAILY HABITS DATA ──
    daily_habits_raw = db.execute(
        "SELECT * FROM daily_habits WHERE user_id=?", (session['user_id'],)
    ).fetchall()

    daily_data = []
    daily_done = 0
    for dh in daily_habits_raw:
        done = db.execute(
            "SELECT id FROM daily_completions WHERE daily_habit_id=? AND date=?",
            (dh['id'], today)
        ).fetchone() is not None
        if done:
            daily_done += 1
        daily_data.append({"id": dh['id'], "name": dh['name'], "done": done})

    daily_total   = len(daily_data)
    daily_progress = round((daily_done / daily_total) * 100) if daily_total > 0 else 0

    # First-time setup: seed default daily habits
    if daily_total == 0:
        for name in DEFAULT_DAILY:
            db.execute("INSERT INTO daily_habits (user_id, name) VALUES (?,?)",
                       (session['user_id'], name))
        db.commit()
        return redirect('/dashboard')

    # ── EXTRA HABITS DATA ──
    habits_raw = db.execute(
        "SELECT * FROM habits WHERE user_id=?", (session['user_id'],)
    ).fetchall()

    habits_data = []
    for h in habits_raw:
        logs_today = db.execute(
            "SELECT * FROM tracking WHERE habit_id=? AND date=? ORDER BY id DESC",
            (h['id'], today)
        ).fetchall()

        week_count = db.execute('''
            SELECT COUNT(*) as cnt FROM tracking
            WHERE habit_id=? AND date >= date('now','-7 days')
        ''', (h['id'],)).fetchone()['cnt']

        total_minutes = sum(row['duration'] or 0 for row in logs_today)

        habits_data.append({
            "id":           h['id'],
            "name":         h['name'],
            "category":     h['category'],
            "kind":         h['kind'],
            "has_time":     h['has_time'],
            "logs_today":   len(logs_today),
            "week_count":   week_count,
            "total_minutes": total_minutes,
        })

    # ── STATS ──
    good_count = db.execute('''
        SELECT COUNT(*) as cnt FROM tracking t
        JOIN habits h ON t.habit_id = h.id
        WHERE h.user_id=? AND t.date=? AND h.kind='good'
    ''', (session['user_id'], today)).fetchone()['cnt']

    bad_count = db.execute('''
        SELECT COUNT(*) as cnt FROM tracking t
        JOIN habits h ON t.habit_id = h.id
        WHERE h.user_id=? AND t.date=? AND h.kind='bad'
    ''', (session['user_id'], today)).fetchone()['cnt']

    score = get_productivity_score(session['user_id'], today)
    suggestions = SUGGESTIONS

    return render_template('dashboard.html',
        now           = datetime.now(),
        username      = session.get('username', ''),
        daily_data    = daily_data,
        daily_total   = daily_total,
        daily_done    = daily_done,
        daily_progress= daily_progress,
        habits        = habits_data,
        good_count    = good_count,
        bad_count     = bad_count,
        score         = score,
        suggestions   = suggestions,
        today         = today,
    )

@app.route('/log_habit/<int:id>', methods=['POST'])
def log_habit(id):
    if 'user_id' not in session:
        return redirect('/login')
    db   = get_db()
    today = date.today().isoformat()
    duration = int(request.form.get('duration', 0) or 0)
    now  = datetime.now().strftime("%H:%M")
    db.execute(
        "INSERT INTO tracking (habit_id, date, time_start, duration, status) VALUES (?,?,?,?,1)",
        (id, today, now, duration)
    )
    db.commit()
    return redirect('/dashboard#extra')

@app.route('/delete_habit/<int:id>')
def delete_habit(id):
    if 'user_id' not in session:
        return redirect('/login')
    db = get_db()
    db.execute("DELETE FROM habits WHERE id=? AND user_id=?", (id, session['user_id']))
    db.execute("DELETE FROM tracking WHERE habit_id=?", (id,))
    db.commit()
    return redirect('/dashboard#extra')

if __name__ == '__main__':
    app.run(debug=True)

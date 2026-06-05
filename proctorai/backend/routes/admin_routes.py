from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for
import os
from functools import wraps
from database import get_db
import sqlite3

admin_bp = Blueprint('admin', __name__)

ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@proctorai.com')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'admin123')

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('admin_logged_in'):
            return redirect(url_for('admin.login_page'))
        return f(*args, **kwargs)
    return decorated

# ===================== AUTH =====================

@admin_bp.route('/login', methods=['GET', 'POST'])
def login_page():
    if session.get('admin_logged_in'):
        return redirect(url_for('admin.dashboard'))
    error = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        if email == ADMIN_EMAIL.lower() and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            session['admin_email'] = email
            return redirect(url_for('admin.dashboard'))
        else:
            error = 'Invalid email or password'
    return render_template('admin_login.html', error=error)

@admin_bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('admin.login_page'))

# ===================== DASHBOARD =====================

@admin_bp.route('/')
@login_required
def dashboard():
    conn = get_db()
    candidates = conn.execute('SELECT * FROM candidates ORDER BY created_at DESC').fetchall()
    results = conn.execute('SELECT * FROM results ORDER BY created_at DESC').fetchall()
    roles = conn.execute('SELECT DISTINCT role FROM questions').fetchall()
    total_questions = conn.execute('SELECT COUNT(*) as c FROM questions').fetchone()['c']
    conn.close()
    return render_template('admin_dashboard.html',
                           candidates=candidates,
                           results=results,
                           roles=[r['role'] for r in roles],
                           total_questions=total_questions,
                           admin_email=session.get('admin_email'))

# ===================== CANDIDATES API =====================

@admin_bp.route('/candidates', methods=['GET'])
@login_required
def get_candidates():
    conn = get_db()
    candidates = conn.execute('SELECT * FROM candidates ORDER BY created_at DESC').fetchall()
    conn.close()
    return jsonify([dict(c) for c in candidates])

@admin_bp.route('/candidates/add', methods=['POST'])
@login_required
def add_candidate():
    data = request.get_json()
    name = data.get('name', '').strip()
    role = data.get('role', '').strip()
    if not name or not role:
        return jsonify({'success': False, 'error': 'Name and role are required'})
    try:
        conn = get_db()
        conn.execute('INSERT INTO candidates (name, interview_role) VALUES (?, ?)', (name, role))
        conn.commit()
        row = conn.execute('SELECT * FROM candidates WHERE name = ? COLLATE NOCASE', (name,)).fetchone()
        conn.close()
        return jsonify({'success': True, 'message': f'Candidate "{name}" added', 'candidate': dict(row)})
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'error': f'Candidate "{name}" already exists'})

@admin_bp.route('/candidates/delete/<int:cid>', methods=['DELETE'])
@login_required
def delete_candidate(cid):
    conn = get_db()
    conn.execute('DELETE FROM candidates WHERE id = ?', (cid,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@admin_bp.route('/candidates/reset/<int:cid>', methods=['POST'])
@login_required
def reset_candidate(cid):
    conn = get_db()
    conn.execute("UPDATE candidates SET status = 'pending', completed_at = NULL WHERE id = ?", (cid,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

# ===================== QUESTIONS API =====================

@admin_bp.route('/questions', methods=['GET'])
@login_required
def get_questions():
    role = request.args.get('role', '')
    conn = get_db()
    if role:
        qs = conn.execute('SELECT * FROM questions WHERE role = ? ORDER BY id', (role,)).fetchall()
    else:
        qs = conn.execute('SELECT * FROM questions ORDER BY role, id').fetchall()
    conn.close()
    return jsonify([dict(q) for q in qs])

@admin_bp.route('/questions/add', methods=['POST'])
@login_required
def add_question():
    data = request.get_json()
    role = data.get('role', '').strip()
    question_text = data.get('question_text', '').strip()
    category = data.get('category', 'General').strip()
    difficulty = data.get('difficulty', 'Medium').strip()
    if not role or not question_text:
        return jsonify({'success': False, 'error': 'Role and question text are required'})
    conn = get_db()
    conn.execute(
        'INSERT INTO questions (role, question_text, category, difficulty) VALUES (?, ?, ?, ?)',
        (role, question_text, category, difficulty)
    )
    conn.commit()
    row = conn.execute('SELECT * FROM questions WHERE rowid = last_insert_rowid()').fetchone()
    conn.close()
    return jsonify({'success': True, 'question': dict(row)})

@admin_bp.route('/questions/delete/<int:qid>', methods=['DELETE'])
@login_required
def delete_question(qid):
    conn = get_db()
    conn.execute('DELETE FROM questions WHERE id = ?', (qid,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@admin_bp.route('/questions/roles', methods=['GET'])
@login_required
def get_roles():
    conn = get_db()
    roles = conn.execute('SELECT DISTINCT role FROM questions ORDER BY role').fetchall()
    conn.close()
    return jsonify([r['role'] for r in roles])

# ===================== RESULTS API =====================

@admin_bp.route('/results', methods=['GET'])
@login_required
def get_results():
    conn = get_db()
    results = conn.execute('SELECT * FROM results ORDER BY created_at DESC').fetchall()
    conn.close()
    return jsonify([dict(r) for r in results])

@admin_bp.route('/logs/clear', methods=['POST'])
@login_required
def clear_logs():
    conn = get_db()
    conn.execute('DELETE FROM cheat_logs')
    conn.commit()
    conn.close()
    return jsonify({'success': True})

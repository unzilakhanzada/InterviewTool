from flask import Blueprint, render_template, request, jsonify, session
import json
import datetime
import threading
import urllib.request
import os
from database import get_db

candidate_bp = Blueprint('candidate', __name__)

cheat_logs = []
logs_lock = threading.Lock()

# ===================== HELPERS =====================

def log_cheat_event(candidate_name, event_type, details):
    with logs_lock:
        event = {
            'id': len(cheat_logs) + 1,
            'timestamp': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'candidate': candidate_name,
            'event_type': event_type,
            'details': details
        }
        cheat_logs.append(event)
        try:
            conn = get_db()
            conn.execute(
                'INSERT INTO cheat_logs (candidate_name, event_type, details) VALUES (?, ?, ?)',
                (candidate_name, event_type, details)
            )
            conn.commit()
            conn.close()
        except:
            pass
    return event

def call_groq_api(messages, system_prompt=""):
    api_key = os.environ.get('GROQ_API_KEY', '')
    if not api_key:
        return None
    groq_messages = []
    if system_prompt:
        groq_messages.append({"role": "system", "content": system_prompt})
    groq_messages.extend(messages)
    payload = {
        "model": "llama3-8b-8192",
        "max_tokens": 1024,
        "messages": groq_messages
    }
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        'https://api.groq.com/openai/v1/chat/completions',
        data=data,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}'
        },
        method='POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode('utf-8'))
            return result['choices'][0]['message']['content']
    except:
        return None

def analyze_frame(frame_data, candidate_name):
    import cv2
    import numpy as np
    import base64
    results = {
        'face_count': 0, 'face_visible': False,
        'looking_away': False, 'phone_detected': False,
        'multiple_faces': False, 'alerts': []
    }
    try:
        img_data = base64.b64decode(frame_data.split(',')[1])
        np_arr = np.frombuffer(img_data, np.uint8)
        frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if frame is None:
            return results
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(50, 50))
        results['face_count'] = len(faces)
        results['face_visible'] = len(faces) > 0
        results['multiple_faces'] = len(faces) > 1
        if len(faces) == 0:
            results['alerts'].append({'type': 'NO_FACE', 'severity': 'HIGH', 'message': 'Face not visible!'})
            log_cheat_event(candidate_name, 'NO_FACE', 'Face not detected in frame')
        elif len(faces) > 1:
            results['alerts'].append({'type': 'MULTIPLE_FACES', 'severity': 'HIGH', 'message': f'{len(faces)} faces detected!'})
            log_cheat_event(candidate_name, 'MULTIPLE_FACES', f'{len(faces)} faces detected')
        if len(faces) == 1:
            (fx, fy, fw, fh) = faces[0]
            face_roi_gray = gray[fy:fy+fh, fx:fx+fw]
            eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
            eyes = eye_cascade.detectMultiScale(face_roi_gray, scaleFactor=1.1, minNeighbors=5, minSize=(20, 20))
            if len(eyes) < 1:
                results['looking_away'] = True
                results['alerts'].append({'type': 'LOOKING_AWAY', 'severity': 'MEDIUM', 'message': 'Looking away!'})
                log_cheat_event(candidate_name, 'LOOKING_AWAY', 'Eyes not detected')
            face_center_x = fx + fw // 2
            deviation = abs(face_center_x - frame.shape[1] // 2)
            if deviation > frame.shape[1] * 0.3:
                results['looking_away'] = True
                results['alerts'].append({'type': 'HEAD_TURNED', 'severity': 'MEDIUM', 'message': 'Head turned!'})
                log_cheat_event(candidate_name, 'HEAD_TURNED', f'Head deviation: {deviation}px')
        mean_brightness = np.mean(gray)
        if mean_brightness < 30:
            results['alerts'].append({'type': 'TOO_DARK', 'severity': 'LOW', 'message': 'Video too dark!'})
    except Exception as e:
        results['error'] = str(e)
    return results

# ===================== PAGES =====================

@candidate_bp.route('/')
def index():
    return render_template('index.html')

@candidate_bp.route('/exam')
def exam():
    candidate = request.args.get('name', 'Candidate')
    title = request.args.get('title', 'General Interview')
    return render_template('exam.html', candidate_name=candidate, exam_title=title)

@candidate_bp.route('/result')
def result():
    return render_template('result.html')

# ===================== CANDIDATE API =====================

@candidate_bp.route('/api/verify-candidate', methods=['POST'])
def verify_candidate():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'success': False, 'error': 'Please enter your name'})
    conn = get_db()
    candidate = conn.execute(
        'SELECT * FROM candidates WHERE name = ? COLLATE NOCASE', (name,)
    ).fetchone()
    conn.close()
    if not candidate:
        return jsonify({'success': False, 'error': 'You are not registered. Please contact the administrator.'})
    if candidate['status'] == 'completed':
        return jsonify({'success': False, 'error': 'You have already completed your interview. Contact administrator.'})
    return jsonify({
        'success': True,
        'candidate_name': candidate['name'],
        'interview_role': candidate['interview_role']
    })

@candidate_bp.route('/api/get-questions', methods=['POST'])
def get_questions():
    data = request.get_json()
    role = data.get('role', '').strip()
    if not role:
        return jsonify({'success': False, 'error': 'Role not provided'})

    conn = get_db()
    qs = conn.execute(
        'SELECT * FROM questions WHERE role = ? COLLATE NOCASE ORDER BY id',
        (role,)
    ).fetchall()
    conn.close()

    if qs:
        questions = [{'id': q['id'], 'question': q['question_text'],
                      'category': q['category'], 'difficulty': q['difficulty']} for q in qs]
        return jsonify({'success': True, 'questions': questions, 'source': 'admin'})

    # Fallback: AI-generated if admin hasn't set questions for this role
    system = "You are an expert technical interviewer. Generate exactly 5 interview questions as a JSON array. Return ONLY valid JSON, no markdown, no extra text."
    user_msg = f"Generate 5 interview questions for a '{role}' interview. Return JSON array like: [{{\"id\":1,\"question\":\"...\",\"category\":\"Technical\",\"difficulty\":\"Medium\"}}]"
    response = call_groq_api([{"role": "user", "content": user_msg}], system)
    if response:
        try:
            clean = response.strip().replace('```json', '').replace('```', '').strip()
            questions = json.loads(clean)
            return jsonify({'success': True, 'questions': questions, 'source': 'ai'})
        except:
            pass

    fallback = [
        {"id": 1, "question": f"Tell me about yourself and your interest in the {role} role.", "category": "General", "difficulty": "Easy"},
        {"id": 2, "question": "What are your greatest strengths relevant to this position?", "category": "General", "difficulty": "Easy"},
        {"id": 3, "question": "Describe a challenging problem you solved.", "category": "Problem Solving", "difficulty": "Medium"},
        {"id": 4, "question": "Where do you see yourself professionally in 5 years?", "category": "Career", "difficulty": "Medium"},
        {"id": 5, "question": "Do you have any questions for us?", "category": "General", "difficulty": "Easy"},
    ]
    return jsonify({'success': True, 'questions': fallback, 'source': 'fallback'})

@candidate_bp.route('/api/evaluate-answer', methods=['POST'])
def evaluate_answer():
    data = request.get_json()
    question = data.get('question', '')
    answer = data.get('answer', '')
    role = data.get('role', 'General')

    if not answer or len(answer.strip()) < 5:
        return jsonify({'success': True, 'score': 0, 'feedback': 'No answer provided.',
                        'strengths': [], 'improvements': ['Please provide an answer.'], 'verdict': 'No Answer'})

    system = "You are an expert interviewer evaluating candidate responses. Return ONLY valid JSON, no markdown, no extra text."
    user_msg = f"""Evaluate this interview answer for a {role} position:
Question: {question}
Answer: {answer}

Return JSON: {{"score": <0-10>, "feedback": "<2-3 sentence feedback>", "strengths": ["<point1>", "<point2>"], "improvements": ["<point1>"], "verdict": "<Excellent|Good|Average|Poor>"}}"""

    response = call_groq_api([{"role": "user", "content": user_msg}], system)
    if response:
        try:
            clean = response.strip().replace('```json', '').replace('```', '').strip()
            evaluation = json.loads(clean)
            evaluation['success'] = True
            return jsonify(evaluation)
        except:
            pass

    word_count = len(answer.split())
    score = min(10, max(3, word_count // 5))
    return jsonify({'success': True, 'score': score, 'feedback': 'Answer recorded.',
                    'strengths': ['Responded to the question'], 'improvements': ['Be more specific'], 'verdict': 'Average'})

@candidate_bp.route('/api/final-report', methods=['POST'])
def final_report():
    data = request.get_json()
    candidate = data.get('candidate', 'Unknown')
    exam_title = data.get('exam_title', 'Interview')
    answers = data.get('answers', [])
    cheat_count = data.get('cheat_count', 0)

    answers_text = "\n".join([f"Q{i+1}: {a['question']}\nA: {a['answer']} (Score: {a.get('score', 0)}/10)"
                               for i, a in enumerate(answers)])
    system = "You are an expert HR interviewer. Return ONLY valid JSON."
    user_msg = f"""Generate final interview report for {candidate} applying for {exam_title}.

Answers summary:
{answers_text}

Cheating incidents: {cheat_count}

Return JSON: {{"overall_score": <0-100>, "grade": "<A+|A|B+|B|C|D|F>", "summary": "<3-4 sentence overall assessment>", "hire_recommendation": "<Strong Yes|Yes|Maybe|No>", "top_strengths": ["<s1>","<s2>","<s3>"], "areas_to_improve": ["<a1>","<a2>"]}}"""

    response = call_groq_api([{"role": "user", "content": user_msg}], system)
    report = None
    if response:
        try:
            clean = response.strip().replace('```json', '').replace('```', '').strip()
            report = json.loads(clean)
        except:
            pass

    if not report:
        avg_score = sum(a.get('score', 5) for a in answers) / max(len(answers), 1)
        overall = int(avg_score * 10)
        report = {'overall_score': overall, 'grade': 'B' if overall >= 60 else 'C',
                  'summary': f'{candidate} completed the {exam_title} interview.',
                  'hire_recommendation': 'Maybe', 'top_strengths': ['Completed all questions'],
                  'areas_to_improve': ['More detailed responses needed']}

    try:
        conn = get_db()
        conn.execute(
            'INSERT INTO results (candidate_name, interview_role, overall_score, grade, hire_recommendation, summary, cheat_count, answers_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (candidate, exam_title, report.get('overall_score', 0), report.get('grade', 'N/A'),
             report.get('hire_recommendation', 'N/A'), report.get('summary', ''),
             cheat_count, json.dumps(answers))
        )
        conn.execute(
            "UPDATE candidates SET status = 'completed', completed_at = datetime('now') WHERE name = ? COLLATE NOCASE",
            (candidate,)
        )
        conn.commit()
        conn.close()
    except:
        pass

    report['success'] = True
    return jsonify(report)

@candidate_bp.route('/api/analyze', methods=['POST'])
def analyze():
    data = request.get_json()
    frame = data.get('frame', '')
    candidate = data.get('candidate', 'Unknown')
    results = analyze_frame(frame, candidate)
    return jsonify(results)

@candidate_bp.route('/api/log-voice', methods=['POST'])
def log_voice():
    data = request.get_json()
    candidate = data.get('candidate', 'Unknown')
    transcript = data.get('transcript', '')
    confidence = data.get('confidence', 0)
    event = log_cheat_event(candidate, 'VOICE_DETECTED', f'Speech: "{transcript}" (confidence: {confidence:.2f})')
    return jsonify({'status': 'logged', 'event': event})

@candidate_bp.route('/api/log-tab-switch', methods=['POST'])
def log_tab_switch():
    data = request.get_json()
    candidate = data.get('candidate', 'Unknown')
    event = log_cheat_event(candidate, 'TAB_SWITCH', 'Candidate switched browser tab')
    return jsonify({'status': 'logged', 'event': event})

@candidate_bp.route('/api/log-fullscreen-exit', methods=['POST'])
def log_fullscreen_exit():
    data = request.get_json()
    candidate = data.get('candidate', 'Unknown')
    event = log_cheat_event(candidate, 'FULLSCREEN_EXIT', 'Candidate exited fullscreen mode')
    return jsonify({'status': 'logged', 'event': event})

@candidate_bp.route('/api/logs', methods=['GET'])
def get_logs():
    with logs_lock:
        logs = list(cheat_logs)
    return jsonify(logs)

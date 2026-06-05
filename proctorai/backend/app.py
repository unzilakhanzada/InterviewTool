import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from flask import Flask, redirect, url_for
from flask_session import Session
from database import init_db
from routes.admin_routes import admin_bp
from routes.candidate_routes import candidate_bp

# Resolve frontend folder relative to this file
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, '..', 'frontend')

app = Flask(__name__,
            template_folder=os.path.join(FRONTEND_DIR, 'templates'),
            static_folder=os.path.join(FRONTEND_DIR, 'static'))

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'proctor-secret-2025-xkq7')
app.config['SESSION_TYPE'] = 'filesystem'
app.config['SESSION_FILE_DIR'] = '/tmp/flask_sessions'
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs('/tmp/flask_sessions', exist_ok=True)

Session(app)

app.register_blueprint(admin_bp, url_prefix='/admin')
app.register_blueprint(candidate_bp)

with app.app_context():
    init_db()

@app.route('/dashboard')
def old_dashboard():
    return redirect(url_for('admin.dashboard'))

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)

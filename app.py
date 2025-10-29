# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
import json
import os
from datetime import datetime
import random

# --- App and Database Configuration ---
app = Flask(__name__)
app.config['SECRET_KEY'] = 'a_very_secret_key_for_sessions_123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///leaderboard.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# --- Database Model (no changes here) ---
class Score(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total_questions = db.Column(db.Integer, nullable=False)
    week_title = db.Column(db.String(50), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    def __repr__(self):
        return f'<Score {self.username} - {self.week_title}>'

# --- ### NEW DATA LOADING AND MERGING LOGIC ### ---

def load_and_merge_data():
    """Loads quiz and explanation data from JSON files and merges them."""
    try:
        with open('quiz_data.json', 'r', encoding='utf-8') as f:
            quizzes = json.load(f)
        with open('explanations.json', 'r', encoding='utf-8') as f:
            explanations = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"FATAL ERROR: Could not load data files. Error: {e}")
        return []

    # Merge the explanations into the quiz data
    for week in quizzes:
        for question in week['questions']:
            q_id = question.get('question_id')
            if q_id:
                # Safely get the explanation, providing a default if it's missing
                question['explanation'] = explanations.get(q_id, 'No explanation available for this question.')
    
    return quizzes

# Load the merged data once when the application starts
quiz_data = load_and_merge_data()

# --- THE REST OF THE APP REMAINS LARGELY UNCHANGED ---
# It already expects the 'explanation' key to be present in the quiz data.

@app.route('/', methods=['GET', 'POST'])
def home():
    if request.method == 'POST':
        username = request.form.get('username')
        if not username or len(username.strip()) < 3:
            flash('Please enter a username with at least 3 characters.', 'danger')
            return redirect(url_for('home'))
        session['username'] = username.strip()
        flash(f'Welcome, {session["username"]}! Choose a quiz to start.', 'success')
    return render_template('home.html', weeks_data=quiz_data, title="Home")

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been successfully logged out.', 'success')
    return redirect(url_for('home'))

@app.route('/quiz/start/<int:week_index>')
def start_quiz(week_index):
    if 'username' not in session:
        flash('Please enter a username before starting a quiz.', 'warning')
        return redirect(url_for('home'))
    if not 0 <= week_index < len(quiz_data):
        return "Week not found", 404
    
    week = quiz_data[week_index]
    session['active_quiz'] = {
        'title': week['week_title'],
        'questions': week['questions'] # These questions now include the merged explanation
    }
    session['current_question'] = 0
    session['score'] = 0
    session['review_data'] = []
    
    return redirect(url_for('quiz'))

@app.route('/quiz/random')
def start_random_quiz():
    if 'username' not in session:
        flash('Please enter a username before starting a quiz.', 'warning')
        return redirect(url_for('home'))

    # All questions in quiz_data now have explanations already merged in
    all_questions = [q for week in quiz_data for q in week['questions']]
    num_questions_to_sample = min(15, len(all_questions))
    random_questions = random.sample(all_questions, num_questions_to_sample)

    session['active_quiz'] = {
        'title': 'Random Quiz',
        'questions': random_questions
    }
    session['current_question'] = 0
    session['score'] = 0
    session['review_data'] = []

    return redirect(url_for('quiz'))

@app.route('/quiz', methods=['GET', 'POST'])
def quiz():
    if 'active_quiz' not in session:
        return redirect(url_for('home'))

    active_quiz = session['active_quiz']
    questions = active_quiz['questions']
    q_index = session.get('current_question', 0)
    total_questions = len(questions)

    if request.method == 'POST':
        question_data = questions[q_index]
        correct_answer = question_data['correct_answer']
        is_multi = isinstance(correct_answer, list)
        
        user_answer = request.form.getlist('option') if is_multi else request.form.get('option')
        is_correct = sorted(user_answer) == sorted(correct_answer) if is_multi else user_answer == correct_answer
            
        if is_correct:
            session['score'] = session.get('score', 0) + 1
        
        review_item = {
            'question': question_data['question_text'],
            'options': question_data['options'],
            'user_answer': user_answer,
            'correct_answer': correct_answer,
            'is_correct': is_correct,
            # The explanation is already here thanks to our merge logic!
            'explanation': question_data.get('explanation', 'Explanation not found.')
        }
        review_list = session.get('review_data', [])
        review_list.append(review_item)
        session['review_data'] = review_list

        session['current_question'] = q_index + 1
        return redirect(url_for('quiz'))

    if q_index >= total_questions:
        return redirect(url_for('results'))

    question_data = questions[q_index]
    is_multi = isinstance(question_data['correct_answer'], list)
    
    return render_template('quiz.html',
                           quiz_title=active_quiz['title'],
                           question_text=question_data['question_text'],
                           options=question_data['options'],
                           q_number=q_index + 1,
                           total=total_questions,
                           is_multi=is_multi,
                           title=f"Quiz: {active_quiz['title']}")
@app.route('/quiz/previous')
def quiz_previous():
    """Navigates to the previous question."""
    if 'active_quiz' not in session:
        return redirect(url_for('home'))

    q_index = session.get('current_question', 0)
    
    # Can only go back if not on the first question
    if q_index > 0:
        # Decrement the question index to go back
        session['current_question'] = q_index - 1
        
        # IMPORTANT: We must also undo the last recorded answer to keep the review data and score consistent.
        review_list = session.get('review_data', [])
        if review_list:
            # Remove the last answer from the review log
            last_answer_review = review_list.pop()
            session['review_data'] = review_list
            
            # If the answer we are removing was correct, we must also decrement the score
            if last_answer_review.get('is_correct'):
                session['score'] = session.get('score', 1) - 1

    return redirect(url_for('quiz'))

@app.route('/results')
def results():
    if 'username' not in session or 'active_quiz' not in session:
        return redirect(url_for('home'))
    
    # Check if review_data exists before trying to access score
    if 'review_data' not in session:
        flash("Quiz session expired or was not completed. Please start again.", "warning")
        return redirect(url_for('home'))

    score_entry = Score(
        username=session['username'],
        score=session.get('score', 0),
        total_questions=len(session['active_quiz']['questions']),
        week_title=session['active_quiz']['title']
    )
    db.session.add(score_entry)
    db.session.commit()
    
    final_score = session.get('score', 0)
    total = len(session['active_quiz']['questions'])
    review = session.get('review_data', [])
    
    session.pop('active_quiz', None)
    session.pop('current_question', None)
    session.pop('score', None)
    session.pop('review_data', None)
    
    return render_template('results.html', 
                           title="Quiz Results",
                           final_score=final_score, 
                           total_questions=total,
                           review=review)

@app.route('/leaderboard')
def leaderboard():
    top_scores = Score.query.order_by(Score.score.desc(), Score.timestamp.asc()).limit(20).all()
    return render_template('leaderboard.html', title="Leaderboard", scores=top_scores)

@app.route('/quit')
def quit_quiz():
    session.pop('active_quiz', None)
    session.pop('current_question', None)
    session.pop('score', None)
    session.pop('review_data', None)
    flash('Quiz abandoned. You can start a new one anytime!', 'info')
    return redirect(url_for('home'))

if __name__ == '__main__':
    with app.app_context():
        if not os.path.exists('leaderboard.db'):
            db.create_all()
            print("Created leaderboard.db")
    app.run(debug=True)
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import timedelta
import random

# APP CONFIGURATION
app = Flask(__name__)
app.secret_key = 'dcba'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=180)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
# DATABASE MODELS
class User(db.Model):
    """Stores registered users (both admin and normal)."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(10), nullable=False, default='user') 
 
class Skill(db.Model):
    """Represents a skill (quiz topic)."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), nullable=False)
    level = db.Column(db.String(50), nullable=False)
    questions = db.relationship('Question', backref='skill', lazy=True, cascade="all, delete-orphan")

class Question(db.Model):
    """Stores quiz questions under a skill."""
    id = db.Column(db.Integer, primary_key=True)
    question_text = db.Column(db.String(500), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey('skill.id'), nullable=False)
    answers = db.relationship('Answer', backref='question', lazy=True, cascade="all, delete-orphan")

class Answer(db.Model):
    """Stores possible answers for each question."""
    id = db.Column(db.Integer, primary_key=True)
    answer_text = db.Column(db.String(200), nullable=False)
    is_correct = db.Column(db.Boolean, default=False, nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)

class UserAnswer(db.Model):
    """Tracks which answer a user selected for a question."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)
    answer_id = db.Column(db.Integer, db.ForeignKey('answer.id'), nullable=False)

class UserScore(db.Model):
    """Tracks the overall score a user achieved for a skill."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey('skill.id'), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    percentage = db.Column(db.Integer, nullable=False)
    
    user = db.relationship('User', backref='scores')
    skill = db.relationship('Skill', backref='scores')

# Create database tables
with app.app_context():
    db.create_all()

# AUTHENTICATION ROUTES

@app.route('/', methods=['GET', 'POST'])
def login():
    """Handles user login (admin or normal)."""
    if 'username' in session:
        return redirect(url_for('admin_dashboard' if session.get('role') == 'admin' else 'home'))

    if request.method == 'POST':
        email = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(email=email, password=password).first()

        if user:
            # Store session info
            session.update({
                'username': user.name,
                'email': user.email,
                'role': user.role,
                'user_id': user.id,
                'permanent': True
            })
            flash(f"Welcome back, {user.name}!", "success")
            return redirect(url_for('admin_dashboard' if user.role == 'admin' else 'home'))

        flash("Invalid email or password", "danger")
    return render_template("login.html")


@app.route('/registration', methods=['GET', 'POST'])
def registration():
    """Handles new user registration."""
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        role = 'admin' if email.endswith('@zeon.com') else 'user'

        if User.query.filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for('registration'))

        new_user = User(name=name, email=email, password=password, role=role)
        db.session.add(new_user)
        db.session.commit()
        flash("Successfully Registered!", "success")
        return redirect(url_for('login'))

    return render_template("registration.html")


@app.route('/logout')
def logout():
    """Logs the user out."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for('login'))



# USER ROUTES


@app.route('/home')
def home():
    """Home page for normal users."""
    if 'username' not in session or session.get('role') != 'user':
        return redirect(url_for('login'))
        
    recent_skills = Skill.query.order_by(Skill.id.desc()).limit(6).all()
    return render_template("home.html", recent_skills=recent_skills, header=True, footer=True)

@app.route('/popularquiz')
def popularquiz():
    """Displays quizzes grouped by category."""
    all_skills = Skill.query.all()
    skills_by_category = {}
    for skill in all_skills:
        skills_by_category.setdefault(skill.category, []).append(skill)

    return render_template(
        "popularquiz.html",
        skills_by_category=skills_by_category,
        categories=skills_by_category.keys(),
        header=True,
        footer=True
    )

@app.route('/testqn/<int:skill_id>')
def testqn(skill_id):
    """Show shuffled questions for a selected skill."""
    if 'username' not in session:
        flash("Please log in to start a quiz.", "warning")
        return redirect(url_for('login'))

    skill = Skill.query.get_or_404(skill_id)
    if not skill.questions:
        flash("This skill has no questions yet.", "warning")
        return redirect(url_for('popularquiz'))

    shuffled_questions = list(skill.questions)
    random.shuffle(shuffled_questions)
    skill.questions = shuffled_questions

    return render_template("testqn.html", skill=skill, footer=True)

@app.route('/test/<int:skill_id>', methods=['POST'])
def test(skill_id):
    # ensure user is logged in
    if 'username' not in session:
        flash("Please log in.", "warning")
        return redirect(url_for('login'))

    user_id = session.get('user_id')
    skill = Skill.query.get_or_404(skill_id)

    results = []       # will hold per-question info to send to template
    score = 0
    total = len(skill.questions)
    
    # Iterate through each question for the skill.
    # The form inputs must be named "question_<question.id>" and contain an answer id.
    for question in skill.questions:
        ans_id = request.form.get(f'question_{question.id}')  # e.g., 'question_5' -> '12' (answer id) or None
        selected_answer = Answer.query.get(int(ans_id)) if ans_id else None

        # Store user's answer in DB if an answer was selected
        if ans_id:
            user_answer = UserAnswer(user_id=user_id, question_id=question.id, answer_id=int(ans_id))
            db.session.add(user_answer)

        # Prepare display texts
        user_answer_text = selected_answer.answer_text if selected_answer else "Not Answered"

        # Find the correct answer text for this question
        correct_answer_text = None
        for a in question.answers:
            if a.is_correct:
                correct_answer_text = a.answer_text
                break

        # Determine correctness
        is_correct = (selected_answer.is_correct if selected_answer else False)
        if is_correct:
            score += 1
          
        
        
        # Append the structured result for the template
        results.append({
            'question_id': question.id,
            'question': question.question_text,
            'user_answer': user_answer_text,
            'correct_answer': correct_answer_text,
            'is_correct': is_correct
        })
    percentage = (score / total) * 100 if total > 0 else 0
    userscore = UserScore(user_id=user_id, skill_id=skill_id, score=score, total=total, percentage=percentage)
    db.session.add(userscore)
    # Commit the saved UserAnswer rows
    db.session.commit()

    # pass/fail threshold (adjust as you like, here 50%)
    passed = (score >= (total * 0.5)) if total > 0 else False

    # Render the results page with all data
    return render_template(
        'testresult.html',
        skill=skill,
        total=total,
        score=score,
        passed=passed,
        results=results
    )


@app.route('/quizview')
def quizview():
    return render_template("quizview.html", footer=True)


@app.route('/testresult')
def testresult():
    return render_template("testresult.html", footer=True)


@app.route('/viewresult')
def viewresult():
    if 'username' not in session:
        return redirect(url_for('login'))
        
    user_id = session.get('user_id')
    scores = UserScore.query.filter_by(user_id=user_id).order_by(UserScore.id.desc()).all()
    
    return render_template("viewresult.html", scores=scores, footer=True)


# ========================
# ADMIN ROUTES
# ========================

@app.route('/admin_dashboard')
def admin_dashboard():
    """Dashboard for admins only."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    total_users = User.query.filter_by(role='user').count()
    total_skills = Skill.query.count()
    attempted_skills = db.session.query(UserScore.skill_id).distinct().count()
    recent_skills = Skill.query.order_by(Skill.id.desc()).limit(5).all()

    return render_template("admin_dashboard.html",
                           username=session.get('username'),
                           total_users=total_users,
                           total_skills=total_skills,
                           attempted_skills=attempted_skills,
                           recent_skills=recent_skills,
                           footer=True, sidebar=True, header=True)


@app.route('/admin_createskill', methods=['GET', 'POST'])
def admin_createskill():
    """Admin: create a new skill with its questions."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        # Create skill
        new_skill = Skill(
            name=request.form.get('skill_name'),
            description=request.form.get('description'),
            category=request.form.get('category'),
            level=request.form.get('level')
        )
        db.session.add(new_skill)
        db.session.flush()

        # Add questions & answers
        q_idx = 0
        while f"questions[{q_idx}][text]" in request.form:
            q_text = request.form.get(f"questions[{q_idx}][text]")
            correct_idx = request.form.get(f"questions[{q_idx}][correct_answer]")
            if q_text:
                new_qn = Question(question_text=q_text, skill=new_skill)
                db.session.add(new_qn)
                db.session.flush()

                for i, ans_text in enumerate(request.form.getlist(f"questions[{q_idx}][answers][]")):
                    if ans_text.strip():
                        db.session.add(Answer(answer_text=ans_text.strip(),
                                              is_correct=(str(i) == correct_idx),
                                              question=new_qn))
            q_idx += 1

        db.session.commit()
        flash('New skill with questions added successfully!', 'success')
        return redirect(url_for('admin_allskill'))

    return render_template("admin_createskill.html", footer=True, sidebar=True, header=True)


@app.route('/admin_editskill/<int:skill_id>', methods=['GET', 'POST'])
def admin_editskill(skill_id):
    """Admin: edit skill details."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    skill = Skill.query.get_or_404(skill_id)

    if request.method == 'POST':
        skill.name = request.form.get('skill_name')
        skill.description = request.form.get('description')
        skill.category = request.form.get('category')
        skill.level = request.form.get('level')
        db.session.commit()
        flash('Skill details updated successfully!', 'success')
        return redirect(url_for('admin_editskill', skill_id=skill.id))

    return render_template("admin_editskill.html", skill=skill, footer=True, sidebar=True, header=True)


@app.route('/admin_add_question/<int:skill_id>', methods=['POST'])
def admin_add_question(skill_id):
    """Admin: add a new question to a skill."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    skill = Skill.query.get_or_404(skill_id)
    q_text = request.form.get('new_question_text')
    answers = request.form.getlist('new_answers[]')
    correct_index = request.form.get('new_correct_answer')

    if q_text and len(answers) == 4 and correct_index is not None:
        new_qn = Question(question_text=q_text, skill=skill)
        db.session.add(new_qn)
        db.session.flush()
        for i, ans_text in enumerate(answers):
            db.session.add(Answer(answer_text=ans_text.strip(),
                                  is_correct=(str(i) == correct_index),
                                  question=new_qn))
        db.session.commit()
        flash('New question added successfully!', 'success')
    else:
        flash('Failed to add question. Fill all fields.', 'danger')

    return redirect(url_for('admin_editskill', skill_id=skill.id))


@app.route('/admin_update_question/<int:question_id>', methods=['POST'])
def admin_update_question(question_id):
    qn = Question.query.get_or_404(question_id)

    question_text = request.form.get('question_text', '').strip()
    if not question_text:
        flash("Question text cannot be empty!", "danger")
        return redirect(url_for('admin_editskill', skill_id=qn.skill_id))

    qn.question_text = question_text

    # Update answers
    for ans in qn.answers:
        ans_text = request.form.get(f'answer_text_{ans.id}', '').strip()
        if not ans_text:
            flash("Answer text cannot be empty!", "danger")
            return redirect(url_for('admin_editskill', skill_id=qn.skill_id))
        ans.answer_text = ans_text
        ans.is_correct = (str(ans.id) == request.form.get("correct_answer"))

    db.session.commit()
    flash("Question updated successfully!", "success")
    return redirect(url_for('admin_editskill', skill_id=qn.skill_id))



@app.route('/admin_delete_question/<int:question_id>', methods=['POST'])
def admin_delete_question(question_id):
    """Admin: delete a question."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    qn = Question.query.get_or_404(question_id)
    skill_id = qn.skill_id
    db.session.delete(qn)
    db.session.commit()
    flash('Question deleted successfully!', 'success')
    return redirect(url_for('admin_editskill', skill_id=skill_id))


@app.route('/admin_deleteskill/<int:skill_id>', methods=['POST'])
def admin_deleteskill(skill_id):
    """Admin: delete a whole skill."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    skill = Skill.query.get_or_404(skill_id)
    db.session.delete(skill)
    db.session.commit()
    flash(f'Skill "{skill.name}" deleted.', 'success')
    return redirect(url_for('admin_allskill'))


@app.route('/admin_categories')
def admin_categories():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    # Get distinct categories and their skill counts
    categories_data = db.session.query(
        Skill.category, db.func.count(Skill.id)
    ).group_by(Skill.category).all()
    
    return render_template("admin_categories.html", categories_data=categories_data, footer=True, sidebar=True, header=True)


@app.route('/admin_allskill')
def admin_allskill():
    """Admin: view all skills."""
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    all_skills = Skill.query.all()
    return render_template("admin_allskill.html", skills=all_skills, footer=True, sidebar=True, header=True)


@app.route('/admin_viewresults')
def admin_viewresults():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    scores = UserScore.query.order_by(UserScore.id.desc()).all()
    return render_template("admin_viewresults.html", scores=scores, footer=True, sidebar=True, header=True)


@app.route('/admin_skillresults')
def admin_skillresults():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    scores = UserScore.query.order_by(UserScore.id.desc()).all()
    return render_template("admin_skillresults.html", scores=scores, footer=True, sidebar=True, header=True)


# ========================
# APP ENTRY POINT
# ========================

if __name__ == '__main__':
    app.run(debug=True)

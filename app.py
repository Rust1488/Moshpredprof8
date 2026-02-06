from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_secret_key'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///canteen.db'
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'


# --- МОДЕЛИ ДАННЫХ ---

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(50), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'student', 'cook', 'admin'
    balance = db.Column(db.Float, default=0.0)
    has_subscription = db.Column(db.Boolean, default=False)


class PurchaseRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_name = db.Column(db.String(100))
    quantity = db.Column(db.Integer)
    status = db.Column(db.String(20), default='pending')  # 'pending', 'approved'


class MealLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    date = db.Column(db.Date, default=datetime.utcnow().date())


class Inventory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_name = db.Column(db.String(100))
    count = db.Column(db.Integer, default=0)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# --- МАРШРУТЫ (ЛОГИКА) ---

@app.route('/')
def index():
    return "Система управления столовой запущена. Перейдите на /login"


# 1. Регистрация и Авторизация
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        user = User(username=request.form['username'],
                    password=request.form['password'],
                    role=request.form['role'])
        db.session.add(user)
        db.session.commit()
        return redirect(url_for('login'))
    return '''<form method="post">Логин: <input name="username"> Пароль: <input name="password"> 
              Роль: <select name="role"><option value="student">Ученик</option>
              <option value="cook">Повар</option><option value="admin">Админ</option></select>
              <input type="submit" value="Создать"></form>'''


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username'], password=request.form['password']).first()
        if user:
            login_user(user)
            return f"Привет, {user.username}! Ваша роль: {user.role}"
    return '<form method="post">Логин: <input name="username"> Пароль: <input name="password"> <input type="submit"></form>'


# 2. Оформление оплаты (разовый платеж и абонемент)
@app.route('/pay', methods=['POST'])
@login_required
def pay():
    pay_type = request.form.get('type')  # 'single' или 'sub'
    if pay_type == 'sub':
        current_user.has_subscription = True
        current_user.balance -= 1000  # Условно
    else:
        current_user.balance -= 100
    db.session.commit()
    return "Оплата прошла успешно"


# 3. Отметка учеником о получении питания + Исключительные ситуации
@app.route('/student/mark_meal')
@login_required
def mark_meal():
    if current_user.role != 'student': return "Доступ запрещен", 403

    today = datetime.utcnow().date()
    # Проверка на повторную отметку (Пункт 8 из задания)
    already_marked = MealLog.query.filter_by(user_id=current_user.id, date=today).first()
    if already_marked:
        return "Ошибка: Вы уже получили питание сегодня!"

    # Проверка наличия оплаты/абонемента
    if not current_user.has_subscription and current_user.balance < 100:
        return "Ошибка: Недостаточно средств"

    new_log = MealLog(user_id=current_user.id)
    db.session.add(new_log)
    db.session.commit()
    return "Питание отмечено успешно"


# 4 & 5. Работа повара (учет блюд и заявки на закупку)
@app.route('/cook/request_products', methods=['POST'])
@login_required
def request_products():
    if current_user.role != 'cook': return "Доступ запрещен", 403

    req = PurchaseRequest(item_name=request.form['item'], quantity=request.form['quantity'])
    db.session.add(req)
    db.session.commit()
    return "Заявка на закупку отправлена"


@app.route('/cook/serve_dish')
@login_required
def serve_dish():
    # Пункт 8: Проверка наличия продуктов
    product = Inventory.query.filter_by(item_name="Обед").first()
    if not product or product.count <= 0:
        return "Ошибка: Недостаточно продуктов для выдачи блюда!"

    product.count -= 1
    db.session.commit()
    return "Блюдо выдано"


# 6 & 7. Функции администратора (согласование и отчеты)
@app.route('/admin/approve/<int:req_id>')
@login_required
def approve_request(req_id):
    if current_user.role != 'admin': return "Доступ запрещен", 403

    req = PurchaseRequest.query.get(req_id)
    req.status = 'approved'
    # Добавляем продукты в инвентарь при одобрении
    item = Inventory.query.filter_by(item_name=req.item_name).first()
    if item:
        item.count += req.quantity
    else:
        db.session.add(Inventory(item_name=req.item_name, count=req.quantity))

    db.session.commit()
    return f"Заявка {req_id} одобрена"


@app.route('/admin/report')
@login_required
def report():
    if current_user.role != 'admin': return "Доступ запрещен", 403

    total_meals = MealLog.query.count()
    # Условный расчет затрат
    total_costs = db.session.query(db.func.sum(PurchaseRequest.quantity)).filter_by(status='approved').scalar() or 0
    return f"Отчет: Выдано порций - {total_meals}, Закуплено продуктов (ед) - {total_costs}"


if __name__ == 'main':
    with app.app_context():
        db.create_all()  # Создаем базу данных
    app.run(debug=True)
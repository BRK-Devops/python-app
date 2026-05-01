from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json
import os
from dotenv import load_dotenv
from sqlalchemy import and_

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'your-secret-key-change-this')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///bookzone.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    cart_items = db.relationship('CartItem', backref='user', lazy=True)
    orders = db.relationship('Order', backref='user', lazy=True)

class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(100), nullable=False)
    brand = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)
    original_price = db.Column(db.Float)
    description = db.Column(db.Text)
    genre = db.Column(db.String(50))
    cover_image = db.Column(db.String(500))
    stock = db.Column(db.Integer, default=10)
    rating = db.Column(db.Float, default=4.5)
    is_premium = db.Column(db.Boolean, default=False)
    published_year = db.Column(db.Integer)
    
class CartItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey('book.id'), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    book = db.relationship('Book')

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(50), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    shipping_address = db.Column(db.Text)
    payment_method = db.Column(db.String(50))

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Routes
@app.route('/')
def index():
    # FIXED: Changed from stock>0 to stock=1 or use filter
    featured_books = Book.query.filter(Book.is_premium == True, Book.stock > 0).limit(6).all()
    new_releases = Book.query.order_by(Book.id.desc()).limit(8).all()
    brands = db.session.query(Book.brand).distinct().limit(6).all()
    return render_template('index.html', 
                         featured_books=featured_books, 
                         new_releases=new_releases,
                         brands=brands)

@app.route('/shop')
def shop():
    genre = request.args.get('genre')
    brand = request.args.get('brand')
    search = request.args.get('search')
    
    # FIXED: Changed from stock=1 to stock > 0
    query = Book.query.filter(Book.stock > 0)
    
    if genre:
        query = query.filter_by(genre=genre)
    if brand:
        query = query.filter_by(brand=brand)
    if search:
        query = query.filter(Book.title.contains(search) | Book.author.contains(search))
    
    books = query.all()
    genres = db.session.query(Book.genre).distinct().all()
    brands = db.session.query(Book.brand).distinct().all()
    
    return render_template('shop.html', books=books, genres=genres, brands=brands)

@app.route('/book/<int:book_id>')
def book_detail(book_id):
    book = Book.query.get_or_404(book_id)
    related_books = Book.query.filter_by(genre=book.genre).filter(Book.id != book_id).limit(4).all()
    return render_template('book_detail.html', book=book, related_books=related_books)

@app.route('/add-to-cart/<int:book_id>')
@login_required
def add_to_cart(book_id):
    book = Book.query.get_or_404(book_id)
    cart_item = CartItem.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    
    if cart_item:
        if cart_item.quantity + 1 <= book.stock:
            cart_item.quantity += 1
        else:
            flash('Not enough stock!', 'danger')
            return redirect(url_for('cart'))
    else:
        if book.stock > 0:
            cart_item = CartItem(user_id=current_user.id, book_id=book_id, quantity=1)
            db.session.add(cart_item)
        else:
            flash('Book is out of stock!', 'danger')
            return redirect(url_for('shop'))
    
    db.session.commit()
    flash(f'{book.title} added to cart!', 'success')
    return redirect(url_for('cart'))

@app.route('/cart')
@login_required
def cart():
    cart_items = CartItem.query.filter_by(user_id=current_user.id).all()
    total = sum(item.book.price * item.quantity for item in cart_items)
    return render_template('cart.html', cart_items=cart_items, total=total)

@app.route('/update-cart/<int:item_id>', methods=['POST'])
@login_required
def update_cart(item_id):
    cart_item = CartItem.query.get_or_404(item_id)
    quantity = int(request.form.get('quantity', 1))
    
    if quantity > 0 and quantity <= cart_item.book.stock:
        cart_item.quantity = quantity
        db.session.commit()
    elif quantity <= 0:
        db.session.delete(cart_item)
        db.session.commit()
    
    return redirect(url_for('cart'))

@app.route('/remove-from-cart/<int:item_id>')
@login_required
def remove_from_cart(item_id):
    cart_item = CartItem.query.get_or_404(item_id)
    db.session.delete(cart_item)
    db.session.commit()
    flash('Item removed from cart', 'info')
    return redirect(url_for('cart'))

@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    cart_items = CartItem.query.filter_by(user_id=current_user.id).all()
    if not cart_items:
        flash('Your cart is empty', 'warning')
        return redirect(url_for('shop'))
    
    total = sum(item.book.price * item.quantity for item in cart_items)
    
    if request.method == 'POST':
        order = Order(
            user_id=current_user.id,
            total_amount=total,
            shipping_address=request.form.get('address'),
            payment_method=request.form.get('payment_method')
        )
        db.session.add(order)
        
        # Update stock
        for item in cart_items:
            item.book.stock -= item.quantity
            db.session.delete(item)
        
        db.session.commit()
        flash('Order placed successfully!', 'success')
        return redirect(url_for('orders'))
    
    return render_template('checkout.html', total=total)

@app.route('/orders')
@login_required
def orders():
    user_orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    return render_template('orders.html', orders=user_orders)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        
        existing_user = User.query.filter((User.username == username) | (User.email == email)).first()
        if existing_user:
            flash('Username or email already exists', 'danger')
            return redirect(url_for('register'))
        
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash('Logged in successfully!', 'success')
            return redirect(url_for('index'))
        else:
            flash('Invalid username or password', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out successfully', 'info')
    return redirect(url_for('index'))

@app.route('/api/cart-count')
@login_required
def cart_count():
    count = db.session.query(db.func.sum(CartItem.quantity)).filter_by(user_id=current_user.id).scalar() or 0
    return jsonify({'count': count})

# Initialize database and add sample data
def init_db():
    with app.app_context():
        db.create_all()
        
        # Add sample books if database is empty
        if Book.query.count() == 0:
            premium_books = [
                {
                    'title': 'The Midnight Library',
                    'author': 'Matt Haig',
                    'brand': 'Penguin Books',
                    'price': 24.99,
                    'original_price': 29.99,
                    'description': 'Between life and death there is a library...',
                    'genre': 'Fiction',
                    'cover_image': 'https://images.unsplash.com/photo-1544947950-fa07a98d237f',
                    'rating': 4.8,
                    'is_premium': True,
                    'published_year': 2020,
                    'stock': 50
                },
                {
                    'title': 'Dune',
                    'author': 'Frank Herbert',
                    'brand': 'Ace Books',
                    'price': 18.99,
                    'original_price': 22.99,
                    'description': 'Set on the desert planet Arrakis...',
                    'genre': 'Science Fiction',
                    'cover_image': 'https://images.unsplash.com/photo-1532012197267-da84d127e765',
                    'rating': 4.9,
                    'is_premium': True,
                    'published_year': 1965,
                    'stock': 35
                },
                {
                    'title': 'Project Hail Mary',
                    'author': 'Andy Weir',
                    'brand': 'Ballantine Books',
                    'price': 27.99,
                    'original_price': 32.99,
                    'description': 'A lone astronaut must save humanity...',
                    'genre': 'Science Fiction',
                    'cover_image': 'https://images.unsplash.com/photo-1614544048530-6bafb7f90aef',
                    'rating': 4.9,
                    'is_premium': True,
                    'published_year': 2021,
                    'stock': 45
                },
                {
                    'title': 'The Silent Patient',
                    'author': 'Alex Michaelides',
                    'brand': 'Celadon Books',
                    'price': 16.99,
                    'original_price': 19.99,
                    'description': 'A psychological thriller...',
                    'genre': 'Thriller',
                    'cover_image': 'https://images.unsplash.com/photo-1544716278-ca5e3f4abd8c',
                    'rating': 4.7,
                    'is_premium': True,
                    'published_year': 2019,
                    'stock': 60
                }
            ]
            
            for book_data in premium_books:
                book = Book(**book_data)
                db.session.add(book)
            
            db.session.commit()
            print("✅ Sample books added to database!")

if __name__ == '__main__':
    init_db()
    app.run(debug=False, host='0.0.0.0', port=5000)

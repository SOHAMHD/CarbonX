from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
import datetime
import json

db = SQLAlchemy()


class User(db.Model, UserMixin):
    id       = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    email    = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    avatar   = db.Column(db.String(200), default="default.png")


class Cart(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id   = db.Column(db.Integer, nullable=False)
    product_name = db.Column(db.String(200))
    price        = db.Column(db.Float)
    image        = db.Column(db.String(300))
    quantity     = db.Column(db.Integer, default=1)


class Emission(db.Model):
    """Every carbon footprint calculation. Latest row = current dashboard."""
    id             = db.Column(db.Integer, primary_key=True)
    user_id        = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    mode           = db.Column(db.String(20), nullable=False, default='personal')
    total_co2      = db.Column(db.Float, nullable=False)
    breakdown_json = db.Column(db.Text)
    result_json    = db.Column(db.Text)
    created_at     = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    def get_result(self):
        try:
            return json.loads(self.result_json) if self.result_json else {}
        except Exception:
            return {}


class Order(db.Model):
    """
    A completed, paid order.
    - razorpay_order_id   : Razorpay's order ID (prefix order_)
    - razorpay_payment_id : Razorpay's payment ID (prefix pay_) after success
    - total_usd / total_inr : stored in both currencies for records
    """
    id                  = db.Column(db.Integer, primary_key=True)
    user_id             = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    order_number        = db.Column(db.String(20), unique=True, nullable=False)
    razorpay_order_id   = db.Column(db.String(100))
    razorpay_payment_id = db.Column(db.String(100))
    total_usd           = db.Column(db.Float, default=0.0)
    total_inr           = db.Column(db.Float, default=0.0)
    total_amount        = db.Column(db.Float, default=0.0)   # alias = total_usd
    total_co2_offset    = db.Column(db.Float, default=0.0)
    status              = db.Column(db.String(30), default='paid')
    email_sent          = db.Column(db.Boolean, default=False)
    created_at          = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    items = db.relationship('OrderItem', backref='order', lazy=True,
                            cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id':               self.id,
            'order_number':     self.order_number,
            'total_usd':        self.total_usd,
            'total_inr':        self.total_inr,
            'total_co2_offset': self.total_co2_offset,
            'status':           self.status,
            'created_at':       self.created_at.strftime('%d %b %Y, %H:%M'),
            'items':            [i.to_dict() for i in self.items],
        }


class OrderItem(db.Model):
    id                  = db.Column(db.Integer, primary_key=True)
    order_id            = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    product_id          = db.Column(db.Integer, nullable=False)
    product_name        = db.Column(db.String(200))
    quantity            = db.Column(db.Integer, default=1)
    unit_price          = db.Column(db.Float, default=0.0)    # USD
    unit_price_inr      = db.Column(db.Float, default=0.0)    # INR
    co2_offset_per_unit = db.Column(db.Float, default=0.0)
    total_offset        = db.Column(db.Float, default=0.0)

    def to_dict(self):
        return {
            'product_id':   self.product_id,
            'product_name': self.product_name,
            'quantity':     self.quantity,
            'unit_price':   self.unit_price,
            'unit_price_inr': self.unit_price_inr,
            'total_offset': self.total_offset,
        }


class Purchase(db.Model):
    """Offset tracking for the carbon dashboard. Written on every Order completion."""
    id                  = db.Column(db.Integer, primary_key=True)
    user_id             = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id          = db.Column(db.Integer, nullable=False)
    product_name        = db.Column(db.String(200))
    quantity            = db.Column(db.Integer, default=1)
    co2_offset_per_unit = db.Column(db.Float, default=0.0)
    total_offset        = db.Column(db.Float, default=0.0)
    price_paid          = db.Column(db.Float, default=0.0)
    purchased_at        = db.Column(db.DateTime, default=datetime.datetime.utcnow)
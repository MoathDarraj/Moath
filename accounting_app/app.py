from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date
from decimal import Decimal
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'accounting-secret-key-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///accounting.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ==================== MODELS ====================

class Account(db.Model):
    __tablename__ = 'accounts'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    account_type = db.Column(db.String(50), nullable=False)  # asset, liability, equity, revenue, expense
    parent_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    children = db.relationship('Account', backref=db.backref('parent', remote_side=[id]))
    debit_lines = db.relationship('JournalLine', foreign_keys='JournalLine.account_id', backref='account')

    def get_balance(self):
        total_debit = sum(l.debit for l in self.debit_lines)
        total_credit = sum(l.credit for l in self.debit_lines)
        if self.account_type in ['asset', 'expense']:
            return total_debit - total_credit
        else:
            return total_credit - total_debit

    @property
    def type_label(self):
        labels = {
            'asset': 'أصول', 'liability': 'خصوم', 'equity': 'حقوق ملكية',
            'revenue': 'إيرادات', 'expense': 'مصروفات'
        }
        return labels.get(self.account_type, self.account_type)


class JournalEntry(db.Model):
    __tablename__ = 'journal_entries'
    id = db.Column(db.Integer, primary_key=True)
    entry_number = db.Column(db.String(20), unique=True, nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.String(500), nullable=False)
    reference = db.Column(db.String(100))
    is_posted = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    lines = db.relationship('JournalLine', backref='entry', cascade='all, delete-orphan')

    @property
    def total_debit(self):
        return sum(l.debit for l in self.lines)

    @property
    def total_credit(self):
        return sum(l.credit for l in self.lines)

    @property
    def is_balanced(self):
        return abs(self.total_debit - self.total_credit) < 0.001


class JournalLine(db.Model):
    __tablename__ = 'journal_lines'
    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(db.Integer, db.ForeignKey('journal_entries.id'), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=False)
    description = db.Column(db.String(300))
    debit = db.Column(db.Float, default=0.0)
    credit = db.Column(db.Float, default=0.0)


class Customer(db.Model):
    __tablename__ = 'customers'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(30))
    email = db.Column(db.String(150))
    address = db.Column(db.String(400))
    tax_number = db.Column(db.String(50))
    credit_limit = db.Column(db.Float, default=0.0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    invoices = db.relationship('Invoice', backref='customer')

    def get_balance(self):
        total = sum(inv.total_amount for inv in self.invoices if inv.status != 'cancelled')
        paid = sum(inv.paid_amount for inv in self.invoices)
        return total - paid


class Supplier(db.Model):
    __tablename__ = 'suppliers'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(30))
    email = db.Column(db.String(150))
    address = db.Column(db.String(400))
    tax_number = db.Column(db.String(50))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    purchase_invoices = db.relationship('PurchaseInvoice', backref='supplier')

    def get_balance(self):
        total = sum(inv.total_amount for inv in self.purchase_invoices if inv.status != 'cancelled')
        paid = sum(inv.paid_amount for inv in self.purchase_invoices)
        return total - paid


class Invoice(db.Model):
    __tablename__ = 'invoices'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(30), unique=True, nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    invoice_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date)
    status = db.Column(db.String(20), default='draft')  # draft, posted, paid, cancelled
    tax_rate = db.Column(db.Float, default=15.0)
    discount = db.Column(db.Float, default=0.0)
    notes = db.Column(db.String(500))
    paid_amount = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    lines = db.relationship('InvoiceLine', backref='invoice', cascade='all, delete-orphan')

    @property
    def subtotal(self):
        return sum(l.quantity * l.unit_price for l in self.lines)

    @property
    def discount_amount(self):
        return self.subtotal * (self.discount / 100)

    @property
    def taxable_amount(self):
        return self.subtotal - self.discount_amount

    @property
    def tax_amount(self):
        return self.taxable_amount * (self.tax_rate / 100)

    @property
    def total_amount(self):
        return self.taxable_amount + self.tax_amount

    @property
    def remaining_amount(self):
        return self.total_amount - self.paid_amount

    @property
    def status_label(self):
        labels = {'draft': 'مسودة', 'posted': 'مرحّلة', 'paid': 'مدفوعة', 'cancelled': 'ملغاة'}
        return labels.get(self.status, self.status)


class InvoiceLine(db.Model):
    __tablename__ = 'invoice_lines'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoices.id'), nullable=False)
    description = db.Column(db.String(300), nullable=False)
    quantity = db.Column(db.Float, default=1.0)
    unit_price = db.Column(db.Float, default=0.0)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'))


class PurchaseInvoice(db.Model):
    __tablename__ = 'purchase_invoices'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(30), unique=True, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'), nullable=False)
    invoice_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date)
    status = db.Column(db.String(20), default='draft')
    tax_rate = db.Column(db.Float, default=15.0)
    discount = db.Column(db.Float, default=0.0)
    notes = db.Column(db.String(500))
    paid_amount = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    lines = db.relationship('PurchaseInvoiceLine', backref='invoice', cascade='all, delete-orphan')

    @property
    def subtotal(self):
        return sum(l.quantity * l.unit_price for l in self.lines)

    @property
    def discount_amount(self):
        return self.subtotal * (self.discount / 100)

    @property
    def taxable_amount(self):
        return self.subtotal - self.discount_amount

    @property
    def tax_amount(self):
        return self.taxable_amount * (self.tax_rate / 100)

    @property
    def total_amount(self):
        return self.taxable_amount + self.tax_amount

    @property
    def remaining_amount(self):
        return self.total_amount - self.paid_amount

    @property
    def status_label(self):
        labels = {'draft': 'مسودة', 'posted': 'مرحّلة', 'paid': 'مدفوعة', 'cancelled': 'ملغاة'}
        return labels.get(self.status, self.status)


class PurchaseInvoiceLine(db.Model):
    __tablename__ = 'purchase_invoice_lines'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('purchase_invoices.id'), nullable=False)
    description = db.Column(db.String(300), nullable=False)
    quantity = db.Column(db.Float, default=1.0)
    unit_price = db.Column(db.Float, default=0.0)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'))


# ==================== HELPERS ====================

def get_next_entry_number():
    last = JournalEntry.query.order_by(JournalEntry.id.desc()).first()
    if last:
        num = int(last.entry_number.replace('JE', '')) + 1
    else:
        num = 1
    return f'JE{num:05d}'

def get_next_invoice_number():
    last = Invoice.query.order_by(Invoice.id.desc()).first()
    num = (int(last.invoice_number.replace('INV', '')) + 1) if last else 1
    return f'INV{num:05d}'

def get_next_purchase_number():
    last = PurchaseInvoice.query.order_by(PurchaseInvoice.id.desc()).first()
    num = (int(last.invoice_number.replace('PUR', '')) + 1) if last else 1
    return f'PUR{num:05d}'

def get_next_customer_code():
    last = Customer.query.order_by(Customer.id.desc()).first()
    num = (int(last.code.replace('CUS', '')) + 1) if last else 1
    return f'CUS{num:04d}'

def get_next_supplier_code():
    last = Supplier.query.order_by(Supplier.id.desc()).first()
    num = (int(last.code.replace('SUP', '')) + 1) if last else 1
    return f'SUP{num:04d}'

def format_number(value):
    if value is None:
        return '0.00'
    return f'{float(value):,.2f}'

app.jinja_env.filters['number'] = format_number
app.jinja_env.globals['today'] = date.today

# ==================== ROUTES ====================

@app.route('/')
def dashboard():
    total_assets = sum(
        a.get_balance() for a in Account.query.filter_by(account_type='asset').all()
    )
    total_liabilities = sum(
        a.get_balance() for a in Account.query.filter_by(account_type='liability').all()
    )
    total_revenue = sum(
        a.get_balance() for a in Account.query.filter_by(account_type='revenue').all()
    )
    total_expenses = sum(
        a.get_balance() for a in Account.query.filter_by(account_type='expense').all()
    )
    net_profit = total_revenue - total_expenses

    recent_entries = JournalEntry.query.order_by(JournalEntry.created_at.desc()).limit(5).all()
    recent_invoices = Invoice.query.order_by(Invoice.created_at.desc()).limit(5).all()

    customers_count = Customer.query.filter_by(is_active=True).count()
    suppliers_count = Supplier.query.filter_by(is_active=True).count()

    unpaid_invoices = Invoice.query.filter(Invoice.status.in_(['posted'])).all()
    total_receivable = sum(inv.remaining_amount for inv in unpaid_invoices)

    unpaid_purchases = PurchaseInvoice.query.filter(PurchaseInvoice.status.in_(['posted'])).all()
    total_payable = sum(inv.remaining_amount for inv in unpaid_purchases)

    return render_template('dashboard.html',
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_profit=net_profit,
        recent_entries=recent_entries,
        recent_invoices=recent_invoices,
        customers_count=customers_count,
        suppliers_count=suppliers_count,
        total_receivable=total_receivable,
        total_payable=total_payable
    )


# --- Accounts ---
@app.route('/accounts')
def accounts_list():
    accounts = Account.query.order_by(Account.code).all()
    return render_template('accounts/list.html', accounts=accounts)

@app.route('/accounts/new', methods=['GET', 'POST'])
def account_new():
    if request.method == 'POST':
        account = Account(
            code=request.form['code'],
            name=request.form['name'],
            account_type=request.form['account_type'],
            parent_id=request.form.get('parent_id') or None
        )
        db.session.add(account)
        db.session.commit()
        flash('تم إضافة الحساب بنجاح', 'success')
        return redirect(url_for('accounts_list'))
    parent_accounts = Account.query.order_by(Account.code).all()
    return render_template('accounts/form.html', account=None, parent_accounts=parent_accounts)

@app.route('/accounts/<int:id>/edit', methods=['GET', 'POST'])
def account_edit(id):
    account = Account.query.get_or_404(id)
    if request.method == 'POST':
        account.code = request.form['code']
        account.name = request.form['name']
        account.account_type = request.form['account_type']
        account.parent_id = request.form.get('parent_id') or None
        db.session.commit()
        flash('تم تحديث الحساب بنجاح', 'success')
        return redirect(url_for('accounts_list'))
    parent_accounts = Account.query.filter(Account.id != id).order_by(Account.code).all()
    return render_template('accounts/form.html', account=account, parent_accounts=parent_accounts)

@app.route('/accounts/<int:id>/ledger')
def account_ledger(id):
    account = Account.query.get_or_404(id)
    lines = JournalLine.query.filter_by(account_id=id).join(JournalEntry).order_by(JournalEntry.entry_date).all()
    running_balance = 0
    ledger_rows = []
    for line in lines:
        if account.account_type in ['asset', 'expense']:
            running_balance += line.debit - line.credit
        else:
            running_balance += line.credit - line.debit
        ledger_rows.append({'line': line, 'balance': running_balance})
    return render_template('accounts/ledger.html', account=account, ledger_rows=ledger_rows)


# --- Journal Entries ---
@app.route('/journal')
def journal_list():
    entries = JournalEntry.query.order_by(JournalEntry.entry_date.desc()).all()
    return render_template('journal/list.html', entries=entries)

@app.route('/journal/new', methods=['GET', 'POST'])
def journal_new():
    if request.method == 'POST':
        entry = JournalEntry(
            entry_number=get_next_entry_number(),
            entry_date=datetime.strptime(request.form['entry_date'], '%Y-%m-%d').date(),
            description=request.form['description'],
            reference=request.form.get('reference', '')
        )
        db.session.add(entry)
        db.session.flush()

        account_ids = request.form.getlist('account_id[]')
        descriptions = request.form.getlist('line_description[]')
        debits = request.form.getlist('debit[]')
        credits = request.form.getlist('credit[]')

        for i in range(len(account_ids)):
            if account_ids[i]:
                line = JournalLine(
                    entry_id=entry.id,
                    account_id=int(account_ids[i]),
                    description=descriptions[i] if i < len(descriptions) else '',
                    debit=float(debits[i] or 0),
                    credit=float(credits[i] or 0)
                )
                db.session.add(line)

        db.session.commit()
        flash('تم حفظ قيد اليومية بنجاح', 'success')
        return redirect(url_for('journal_list'))

    accounts = Account.query.filter_by(is_active=True).order_by(Account.code).all()
    return render_template('journal/form.html', entry=None, accounts=accounts, today=date.today())

@app.route('/journal/<int:id>')
def journal_view(id):
    entry = JournalEntry.query.get_or_404(id)
    return render_template('journal/view.html', entry=entry)

@app.route('/journal/<int:id>/post', methods=['POST'])
def journal_post(id):
    entry = JournalEntry.query.get_or_404(id)
    if not entry.is_balanced:
        flash('لا يمكن ترحيل القيد - الأطراف غير متساوية', 'danger')
    else:
        entry.is_posted = True
        db.session.commit()
        flash('تم ترحيل القيد بنجاح', 'success')
    return redirect(url_for('journal_view', id=id))

@app.route('/journal/<int:id>/delete', methods=['POST'])
def journal_delete(id):
    entry = JournalEntry.query.get_or_404(id)
    if entry.is_posted:
        flash('لا يمكن حذف قيد مرحّل', 'danger')
    else:
        db.session.delete(entry)
        db.session.commit()
        flash('تم حذف القيد بنجاح', 'success')
    return redirect(url_for('journal_list'))


# --- Customers ---
@app.route('/customers')
def customers_list():
    customers = Customer.query.order_by(Customer.code).all()
    return render_template('customers/list.html', customers=customers)

@app.route('/customers/new', methods=['GET', 'POST'])
def customer_new():
    if request.method == 'POST':
        customer = Customer(
            code=get_next_customer_code(),
            name=request.form['name'],
            phone=request.form.get('phone', ''),
            email=request.form.get('email', ''),
            address=request.form.get('address', ''),
            tax_number=request.form.get('tax_number', ''),
            credit_limit=float(request.form.get('credit_limit', 0))
        )
        db.session.add(customer)
        db.session.commit()
        flash('تم إضافة العميل بنجاح', 'success')
        return redirect(url_for('customers_list'))
    return render_template('customers/form.html', customer=None)

@app.route('/customers/<int:id>/edit', methods=['GET', 'POST'])
def customer_edit(id):
    customer = Customer.query.get_or_404(id)
    if request.method == 'POST':
        customer.name = request.form['name']
        customer.phone = request.form.get('phone', '')
        customer.email = request.form.get('email', '')
        customer.address = request.form.get('address', '')
        customer.tax_number = request.form.get('tax_number', '')
        customer.credit_limit = float(request.form.get('credit_limit', 0))
        db.session.commit()
        flash('تم تحديث العميل بنجاح', 'success')
        return redirect(url_for('customers_list'))
    return render_template('customers/form.html', customer=customer)

@app.route('/customers/<int:id>')
def customer_view(id):
    customer = Customer.query.get_or_404(id)
    return render_template('customers/view.html', customer=customer)


# --- Suppliers ---
@app.route('/suppliers')
def suppliers_list():
    suppliers = Supplier.query.order_by(Supplier.code).all()
    return render_template('suppliers/list.html', suppliers=suppliers)

@app.route('/suppliers/new', methods=['GET', 'POST'])
def supplier_new():
    if request.method == 'POST':
        supplier = Supplier(
            code=get_next_supplier_code(),
            name=request.form['name'],
            phone=request.form.get('phone', ''),
            email=request.form.get('email', ''),
            address=request.form.get('address', ''),
            tax_number=request.form.get('tax_number', '')
        )
        db.session.add(supplier)
        db.session.commit()
        flash('تم إضافة المورد بنجاح', 'success')
        return redirect(url_for('suppliers_list'))
    return render_template('suppliers/form.html', supplier=None)

@app.route('/suppliers/<int:id>/edit', methods=['GET', 'POST'])
def supplier_edit(id):
    supplier = Supplier.query.get_or_404(id)
    if request.method == 'POST':
        supplier.name = request.form['name']
        supplier.phone = request.form.get('phone', '')
        supplier.email = request.form.get('email', '')
        supplier.address = request.form.get('address', '')
        supplier.tax_number = request.form.get('tax_number', '')
        db.session.commit()
        flash('تم تحديث المورد بنجاح', 'success')
        return redirect(url_for('suppliers_list'))
    return render_template('suppliers/form.html', supplier=supplier)

@app.route('/suppliers/<int:id>')
def supplier_view(id):
    supplier = Supplier.query.get_or_404(id)
    return render_template('suppliers/view.html', supplier=supplier)


# --- Sales Invoices ---
@app.route('/invoices')
def invoices_list():
    invoices = Invoice.query.order_by(Invoice.invoice_date.desc()).all()
    return render_template('invoices/list.html', invoices=invoices)

@app.route('/invoices/new', methods=['GET', 'POST'])
def invoice_new():
    if request.method == 'POST':
        invoice = Invoice(
            invoice_number=get_next_invoice_number(),
            customer_id=int(request.form['customer_id']),
            invoice_date=datetime.strptime(request.form['invoice_date'], '%Y-%m-%d').date(),
            due_date=datetime.strptime(request.form['due_date'], '%Y-%m-%d').date() if request.form.get('due_date') else None,
            tax_rate=float(request.form.get('tax_rate', 15)),
            discount=float(request.form.get('discount', 0)),
            notes=request.form.get('notes', '')
        )
        db.session.add(invoice)
        db.session.flush()

        descriptions = request.form.getlist('item_description[]')
        quantities = request.form.getlist('item_quantity[]')
        prices = request.form.getlist('item_price[]')
        account_ids = request.form.getlist('item_account[]')

        for i in range(len(descriptions)):
            if descriptions[i]:
                line = InvoiceLine(
                    invoice_id=invoice.id,
                    description=descriptions[i],
                    quantity=float(quantities[i] or 1),
                    unit_price=float(prices[i] or 0),
                    account_id=int(account_ids[i]) if account_ids[i] else None
                )
                db.session.add(line)

        db.session.commit()
        flash('تم حفظ الفاتورة بنجاح', 'success')
        return redirect(url_for('invoices_list'))

    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name).all()
    accounts = Account.query.filter_by(is_active=True, account_type='revenue').order_by(Account.code).all()
    return render_template('invoices/form.html', invoice=None, customers=customers, accounts=accounts, today=date.today())

@app.route('/invoices/<int:id>')
def invoice_view(id):
    invoice = Invoice.query.get_or_404(id)
    return render_template('invoices/view.html', invoice=invoice)

@app.route('/invoices/<int:id>/post', methods=['POST'])
def invoice_post(id):
    invoice = Invoice.query.get_or_404(id)
    invoice.status = 'posted'
    db.session.commit()
    flash('تم ترحيل الفاتورة بنجاح', 'success')
    return redirect(url_for('invoice_view', id=id))

@app.route('/invoices/<int:id>/pay', methods=['POST'])
def invoice_pay(id):
    invoice = Invoice.query.get_or_404(id)
    amount = float(request.form.get('amount', 0))
    invoice.paid_amount += amount
    if invoice.paid_amount >= invoice.total_amount:
        invoice.paid_amount = invoice.total_amount
        invoice.status = 'paid'
    db.session.commit()
    flash(f'تم تسجيل الدفعة بمبلغ {amount:,.2f}', 'success')
    return redirect(url_for('invoice_view', id=id))

@app.route('/invoices/<int:id>/cancel', methods=['POST'])
def invoice_cancel(id):
    invoice = Invoice.query.get_or_404(id)
    invoice.status = 'cancelled'
    db.session.commit()
    flash('تم إلغاء الفاتورة', 'warning')
    return redirect(url_for('invoice_view', id=id))


# --- Purchase Invoices ---
@app.route('/purchases')
def purchases_list():
    invoices = PurchaseInvoice.query.order_by(PurchaseInvoice.invoice_date.desc()).all()
    return render_template('purchases/list.html', invoices=invoices)

@app.route('/purchases/new', methods=['GET', 'POST'])
def purchase_new():
    if request.method == 'POST':
        invoice = PurchaseInvoice(
            invoice_number=get_next_purchase_number(),
            supplier_id=int(request.form['supplier_id']),
            invoice_date=datetime.strptime(request.form['invoice_date'], '%Y-%m-%d').date(),
            due_date=datetime.strptime(request.form['due_date'], '%Y-%m-%d').date() if request.form.get('due_date') else None,
            tax_rate=float(request.form.get('tax_rate', 15)),
            discount=float(request.form.get('discount', 0)),
            notes=request.form.get('notes', '')
        )
        db.session.add(invoice)
        db.session.flush()

        descriptions = request.form.getlist('item_description[]')
        quantities = request.form.getlist('item_quantity[]')
        prices = request.form.getlist('item_price[]')
        account_ids = request.form.getlist('item_account[]')

        for i in range(len(descriptions)):
            if descriptions[i]:
                line = PurchaseInvoiceLine(
                    invoice_id=invoice.id,
                    description=descriptions[i],
                    quantity=float(quantities[i] or 1),
                    unit_price=float(prices[i] or 0),
                    account_id=int(account_ids[i]) if account_ids[i] else None
                )
                db.session.add(line)

        db.session.commit()
        flash('تم حفظ فاتورة الشراء بنجاح', 'success')
        return redirect(url_for('purchases_list'))

    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all()
    accounts = Account.query.filter_by(is_active=True, account_type='expense').order_by(Account.code).all()
    return render_template('purchases/form.html', invoice=None, suppliers=suppliers, accounts=accounts, today=date.today())

@app.route('/purchases/<int:id>')
def purchase_view(id):
    invoice = PurchaseInvoice.query.get_or_404(id)
    return render_template('purchases/view.html', invoice=invoice)

@app.route('/purchases/<int:id>/post', methods=['POST'])
def purchase_post(id):
    invoice = PurchaseInvoice.query.get_or_404(id)
    invoice.status = 'posted'
    db.session.commit()
    flash('تم ترحيل فاتورة الشراء بنجاح', 'success')
    return redirect(url_for('purchase_view', id=id))

@app.route('/purchases/<int:id>/pay', methods=['POST'])
def purchase_pay(id):
    invoice = PurchaseInvoice.query.get_or_404(id)
    amount = float(request.form.get('amount', 0))
    invoice.paid_amount += amount
    if invoice.paid_amount >= invoice.total_amount:
        invoice.paid_amount = invoice.total_amount
        invoice.status = 'paid'
    db.session.commit()
    flash(f'تم تسجيل الدفعة بمبلغ {amount:,.2f}', 'success')
    return redirect(url_for('purchase_view', id=id))


# --- Reports ---
@app.route('/reports/trial-balance')
def trial_balance():
    accounts = Account.query.order_by(Account.code).all()
    data = []
    total_debit = 0
    total_credit = 0
    for acc in accounts:
        balance = acc.get_balance()
        total_d = sum(l.debit for l in acc.debit_lines)
        total_c = sum(l.credit for l in acc.debit_lines)
        if total_d > 0 or total_c > 0:
            data.append({
                'account': acc,
                'total_debit': total_d,
                'total_credit': total_c,
                'balance': balance
            })
            total_debit += total_d
            total_credit += total_c
    return render_template('reports/trial_balance.html', data=data, total_debit=total_debit, total_credit=total_credit)

@app.route('/reports/income-statement')
def income_statement():
    revenues = Account.query.filter_by(account_type='revenue').all()
    expenses = Account.query.filter_by(account_type='expense').all()

    revenue_data = [(a, a.get_balance()) for a in revenues]
    expense_data = [(a, a.get_balance()) for a in expenses]

    total_revenue = sum(b for _, b in revenue_data)
    total_expenses = sum(b for _, b in expense_data)
    net_profit = total_revenue - total_expenses

    return render_template('reports/income_statement.html',
        revenue_data=revenue_data,
        expense_data=expense_data,
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_profit=net_profit
    )

@app.route('/reports/balance-sheet')
def balance_sheet():
    assets = Account.query.filter_by(account_type='asset').all()
    liabilities = Account.query.filter_by(account_type='liability').all()
    equities = Account.query.filter_by(account_type='equity').all()

    asset_data = [(a, a.get_balance()) for a in assets]
    liability_data = [(a, a.get_balance()) for a in liabilities]
    equity_data = [(a, a.get_balance()) for a in equities]

    revenues = Account.query.filter_by(account_type='revenue').all()
    expenses = Account.query.filter_by(account_type='expense').all()
    net_profit = sum(a.get_balance() for a in revenues) - sum(a.get_balance() for a in expenses)

    total_assets = sum(b for _, b in asset_data)
    total_liabilities = sum(b for _, b in liability_data)
    total_equity = sum(b for _, b in equity_data) + net_profit

    return render_template('reports/balance_sheet.html',
        asset_data=asset_data,
        liability_data=liability_data,
        equity_data=equity_data,
        net_profit=net_profit,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity
    )

@app.route('/reports/customers-aging')
def customers_aging():
    customers = Customer.query.filter_by(is_active=True).all()
    aging_data = []
    for c in customers:
        unpaid = [inv for inv in c.invoices if inv.status in ['posted'] and inv.remaining_amount > 0]
        if unpaid:
            aging_data.append({'customer': c, 'invoices': unpaid, 'total': sum(i.remaining_amount for i in unpaid)})
    return render_template('reports/customers_aging.html', aging_data=aging_data)

@app.route('/reports/suppliers-aging')
def suppliers_aging():
    suppliers = Supplier.query.filter_by(is_active=True).all()
    aging_data = []
    for s in suppliers:
        unpaid = [inv for inv in s.purchase_invoices if inv.status in ['posted'] and inv.remaining_amount > 0]
        if unpaid:
            aging_data.append({'supplier': s, 'invoices': unpaid, 'total': sum(i.remaining_amount for i in unpaid)})
    return render_template('reports/suppliers_aging.html', aging_data=aging_data)


# ==================== INIT DB ====================

def init_default_accounts():
    defaults = [
        ('1000', 'الأصول', 'asset', None),
        ('1100', 'الصندوق', 'asset', None),
        ('1200', 'البنك', 'asset', None),
        ('1300', 'ذمم مدينة', 'asset', None),
        ('1400', 'مخزون', 'asset', None),
        ('1500', 'أصول ثابتة', 'asset', None),
        ('2000', 'الخصوم', 'liability', None),
        ('2100', 'ذمم دائنة', 'liability', None),
        ('2200', 'قروض', 'liability', None),
        ('2300', 'ضريبة القيمة المضافة', 'liability', None),
        ('3000', 'حقوق الملكية', 'equity', None),
        ('3100', 'رأس المال', 'equity', None),
        ('3200', 'الأرباح المحتجزة', 'equity', None),
        ('4000', 'الإيرادات', 'revenue', None),
        ('4100', 'إيرادات المبيعات', 'revenue', None),
        ('4200', 'إيرادات أخرى', 'revenue', None),
        ('5000', 'المصروفات', 'expense', None),
        ('5100', 'تكلفة المبيعات', 'expense', None),
        ('5200', 'مصروفات إدارية', 'expense', None),
        ('5300', 'مصروفات تسويقية', 'expense', None),
        ('5400', 'مصروفات مالية', 'expense', None),
    ]
    for code, name, atype, parent in defaults:
        if not Account.query.filter_by(code=code).first():
            db.session.add(Account(code=code, name=name, account_type=atype))
    db.session.commit()


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        init_default_accounts()
    app.run(debug=True, host='0.0.0.0', port=5000)

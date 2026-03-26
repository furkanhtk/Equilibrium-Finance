from flask import Flask, render_template, request, redirect, url_for, session, Response
from datetime import datetime, timedelta
import sqlite3
import math
import os
import uuid
import json
import csv
import io

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'equilibrium-dev-key-change-in-prod')

# Use the Render disk path in production, or a local file 'finance.db' on your computer
DB_PATH = os.environ.get('DATABASE_PATH', 'finance.db')

def init_db():
    """Create the database tables if they don't exist yet."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY)''')
        conn.execute('''CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY, title TEXT, amount REAL, category TEXT, 
            date TEXT, tx_type TEXT, ref_id TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS groups (
            id TEXT PRIMARY KEY, category TEXT, limit_amount REAL
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS planner (
            id TEXT PRIMARY KEY, title TEXT, price REAL, priority TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS recurring (
            id TEXT PRIMARY KEY, title TEXT, amount REAL, category TEXT, 
            frequency TEXT, total_debt REAL, duration INTEGER
        )''')
        
        # Seed default categories if the table is completely empty
        if conn.execute('SELECT COUNT(*) FROM categories').fetchone()[0] == 0:
            defaults = ['Food', 'Transport', 'Utilities', 'Shopping', 'Other', 'Loans', 'Savings']
            conn.executemany('INSERT INTO categories (name) VALUES (?)', [(c,) for c in defaults])

# Run initialization exactly once when the server starts
init_db()

def get_all_data():
    """Reads everything from SQLite into the exact dictionary structure the templates expect."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    store = {
        'transactions': [dict(r) for r in conn.execute('SELECT * FROM transactions ORDER BY date DESC').fetchall()],
        'groups': [dict(r) for r in conn.execute('SELECT * FROM groups').fetchall()],
        'planner': [dict(r) for r in conn.execute('SELECT * FROM planner').fetchall()],
        'categories': [r['name'] for r in conn.execute('SELECT name FROM categories').fetchall()],
        'recurring': [dict(r) for r in conn.execute('SELECT * FROM recurring').fetchall()]
    }
    conn.close()
    
    # Format the group limit key for backward compatibility in the HTML
    for g in store['groups']: g['limit'] = g['limit_amount']
    return store

def safe_parse_date(date_str):
    try: return datetime.strptime(date_str, '%Y-%m-%d')
    except ValueError: return datetime.now()

# ── Pages (Read Operations) ──────────────────────────────────────────────────

@app.route('/')
def dashboard():
    store = get_all_data()
    all_txs = store['transactions']
    
    timeframe = request.args.get('timeframe', 'all')
    category_filter = request.args.get('category', 'all')
    tx_type_filter = request.args.get('tx_type', 'default') 
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    
    today = datetime.now()
    filtered_txs = []
    
    for tx in all_txs:
        tx_date = safe_parse_date(tx['date'])
        t_type = tx.get('tx_type', 'expense')
        
        if tx_type_filter == 'default' and t_type == 'saving': continue
        elif tx_type_filter == 'expense' and t_type != 'expense': continue
        elif tx_type_filter == 'loan' and t_type != 'loan': continue
        elif tx_type_filter == 'saving' and t_type != 'saving': continue
        
        if category_filter != 'all' and tx['category'] != category_filter: continue
        if timeframe == 'week' and tx_date < (today - timedelta(days=7)): continue
        elif timeframe == 'month' and (tx_date.month != today.month or tx_date.year != today.year): continue
        elif timeframe == 'custom' and start_date and end_date:
            s_date = safe_parse_date(start_date)
            e_date = safe_parse_date(end_date)
            if not (s_date <= tx_date <= e_date): continue
            
        filtered_txs.append(tx)

    total_spent = sum(float(tx['amount']) for tx in filtered_txs)
    cat_totals = {}
    for tx in filtered_txs:
        cat = tx['category']
        cat_totals[cat] = cat_totals.get(cat, 0) + float(tx['amount'])
        
    return render_template('dashboard.html', transactions=filtered_txs, total=total_spent, categories=store['categories'], 
                           chart_labels=json.dumps(list(cat_totals.keys())), chart_data=json.dumps(list(cat_totals.values())), 
                           current_timeframe=timeframe, current_category=category_filter, current_tx_type=tx_type_filter)

@app.route('/export_csv')
def export_csv():
    store = get_all_data()
    all_txs = store['transactions']
    
    timeframe = request.args.get('timeframe', 'all')
    category_filter = request.args.get('category', 'all')
    tx_type_filter = request.args.get('tx_type', 'default')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    
    today = datetime.now()
    filtered_txs = []
    
    for tx in all_txs:
        tx_date = safe_parse_date(tx['date'])
        t_type = tx.get('tx_type', 'expense')
        
        if tx_type_filter == 'default' and t_type == 'saving': continue
        elif tx_type_filter == 'expense' and t_type != 'expense': continue
        elif tx_type_filter == 'loan' and t_type != 'loan': continue
        elif tx_type_filter == 'saving' and t_type != 'saving': continue
        if category_filter != 'all' and tx['category'] != category_filter: continue
        if timeframe == 'week' and tx_date < (today - timedelta(days=7)): continue
        elif timeframe == 'month' and (tx_date.month != today.month or tx_date.year != today.year): continue
        elif timeframe == 'custom' and start_date and end_date:
            s_date = safe_parse_date(start_date)
            e_date = safe_parse_date(end_date)
            if not (s_date <= tx_date <= e_date): continue
            
        filtered_txs.append(tx)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date', 'Title', 'Category', 'Transaction Type', 'Amount (EUR)'])
    for tx in filtered_txs:
        writer.writerow([tx['date'], tx['title'], tx['category'], tx.get('tx_type', 'expense').capitalize(), tx['amount']])
    
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-disposition": "attachment; filename=equilibrium_transactions.csv"})

@app.route('/groups')
def groups():
    store = get_all_data()
    txs = store['transactions']
    today = datetime.now()
    groups_data = []
    for g in store['groups']:
        spent = sum(float(t['amount']) for t in txs if t['category'] == g['category'] and safe_parse_date(t['date']).month == today.month and safe_parse_date(t['date']).year == today.year)
        limit = float(g['limit'])
        groups_data.append({"id": g['id'], "category": g['category'], "limit": limit, "spent": spent, "remaining": limit - spent, "pct": min(int((spent / limit) * 100), 100) if limit > 0 else 0})
    return render_template('groups.html', groups=groups_data, categories=store['categories'])

@app.route('/group/<g_id>')
def group_detail(g_id):
    store = get_all_data()
    group = next((g for g in store['groups'] if g['id'] == g_id), None)
    if not group: return redirect(url_for('groups'))
    today = datetime.now()
    month_txs = [t for t in store['transactions'] if t['category'] == group['category'] and safe_parse_date(t['date']).month == today.month and safe_parse_date(t['date']).year == today.year]
    spent = sum(float(t['amount']) for t in month_txs)
    limit = float(group['limit'])
    return render_template('group_detail.html', group={"category": group['category'], "limit": limit, "spent": spent, "remaining": limit - spent, "pct": min(int((spent / limit) * 100), 100) if limit > 0 else 0}, transactions=month_txs)

@app.route('/planner')
def planner():
    store = get_all_data()
    enriched_planner = []
    for p in store['planner']:
        p_data = dict(p)
        price = float(p.get('price', 0))
        saved = sum(float(tx['amount']) for tx in store['transactions'] if tx.get('ref_id') == p['id'] and tx.get('tx_type') == 'saving')
        p_data['saved_amount'] = saved
        p_data['remaining'] = max(0, price - saved)
        p_data['pct'] = min(100, int((saved / price) * 100)) if price > 0 else 0
        enriched_planner.append(p_data)
    return render_template('planner.html', planner=enriched_planner)

@app.route('/categories')
def categories(): return render_template('categories.html', categories=get_all_data()['categories'])

@app.route('/recurring')
def recurring():
    store = get_all_data()
    active_loans = []
    finished_loans = []
    for r in store['recurring']:
        r_data = dict(r)
        total_debt = float(r.get('total_debt', 0))
        amt = float(r.get('amount', 0))
        paid = sum(float(tx['amount']) for tx in store['transactions'] if tx.get('ref_id') == r['id'] and tx.get('tx_type') == 'loan')
        remaining = max(0, total_debt - paid)
        r_data['remaining'] = remaining
        r_data['paid_amount'] = paid
        if total_debt > 0 and amt > 0:
            r_data['payments_left'] = math.ceil(remaining / amt)
            r_data['pct'] = min(100, int((paid / total_debt) * 100))
        else:
            r_data['payments_left'] = 0
            r_data['pct'] = 0
        if remaining > 0: active_loans.append(r_data)
        else: finished_loans.append(r_data)
    return render_template('recurring.html', active_loans=active_loans, finished_loans=finished_loans)

# ── Actions (Write Operations) ───────────────────────────────────────────────

@app.route('/add_transaction', methods=['POST'])
def add_transaction():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('INSERT INTO transactions (id, title, amount, category, date, tx_type, ref_id) VALUES (?,?,?,?,?,?,?)',
            (str(uuid.uuid4()), request.form.get('title'), request.form.get('amount'), 
             request.form.get('category'), request.form.get('date'), "expense", None))
    return redirect(url_for('dashboard'))

@app.route('/delete_transaction/<tx_id>', methods=['POST'])
def delete_transaction(tx_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('DELETE FROM transactions WHERE id=?', (tx_id,))
    return redirect(request.referrer or url_for('dashboard'))

@app.route('/edit_transaction/<tx_id>', methods=['GET', 'POST'])
def edit_transaction(tx_id):
    if request.method == 'POST':
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('UPDATE transactions SET title=?, amount=?, category=?, date=? WHERE id=?',
                (request.form.get('title'), request.form.get('amount'), request.form.get('category'), request.form.get('date'), tx_id))
        return redirect(url_for('dashboard'))
    
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        tx = conn.execute('SELECT * FROM transactions WHERE id=?', (tx_id,)).fetchone()
        categories = [r['name'] for r in conn.execute('SELECT name FROM categories').fetchall()]
    if not tx: return redirect(url_for('dashboard'))
    return render_template('edit_transaction.html', tx=dict(tx), categories=categories)

@app.route('/add_group', methods=['POST'])
def add_group():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('INSERT INTO groups (id, category, limit_amount) VALUES (?,?,?)',
            (str(uuid.uuid4()), request.form.get('category'), request.form.get('limit')))
    return redirect(url_for('groups'))

@app.route('/delete_group/<g_id>', methods=['POST'])
def delete_group(g_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('DELETE FROM groups WHERE id=?', (g_id,))
    return redirect(url_for('groups'))

@app.route('/add_planner', methods=['POST'])
def add_planner():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('INSERT INTO planner (id, title, price, priority) VALUES (?,?,?,?)',
            (str(uuid.uuid4()), request.form.get('title'), request.form.get('price'), request.form.get('priority')))
    return redirect(url_for('planner'))

@app.route('/delete_planner/<p_id>', methods=['POST'])
def delete_planner(p_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('DELETE FROM planner WHERE id=?', (p_id,))
    return redirect(url_for('planner'))

@app.route('/add_planner_saving/<p_id>', methods=['POST'])
def add_planner_saving(p_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        item = conn.execute('SELECT * FROM planner WHERE id=?', (p_id,)).fetchone()
        if item:
            amount = float(request.form.get('amount', 0))
            if amount > 0:
                conn.execute('INSERT INTO transactions (id, title, amount, category, date, tx_type, ref_id) VALUES (?,?,?,?,?,?,?)',
                    (str(uuid.uuid4()), f"Saved for: {item['title']}", amount, "Savings", datetime.now().strftime('%Y-%m-%d'), "saving", item['id']))
    return redirect(url_for('planner'))

@app.route('/add_category', methods=['POST'])
def add_category():
    new_cat = request.form.get('name')
    if new_cat:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('INSERT OR IGNORE INTO categories (name) VALUES (?)', (new_cat,))
    return redirect(url_for('categories'))

@app.route('/delete_category/<name>', methods=['POST'])
def delete_category(name):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('DELETE FROM categories WHERE name=?', (name,))
    return redirect(url_for('categories'))

@app.route('/add_recurring', methods=['POST'])
def add_recurring():
    try: total_debt = float(request.form.get('total_debt') or 0)
    except ValueError: total_debt = 0.0
    try: duration = int(request.form.get('duration') or 0)
    except ValueError: duration = 0
    amount = total_debt / duration if duration > 0 else 0.0
    
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('INSERT INTO recurring (id, title, amount, category, frequency, total_debt, duration) VALUES (?,?,?,?,?,?,?)',
            (str(uuid.uuid4()), request.form.get('title'), amount, "Loans", request.form.get('frequency'), total_debt, duration))
    return redirect(url_for('recurring'))

@app.route('/delete_recurring/<r_id>', methods=['POST'])
def delete_recurring(r_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('DELETE FROM recurring WHERE id=?', (r_id,))
    return redirect(url_for('recurring'))

@app.route('/pay_recurring/<r_id>', methods=['POST'])
def pay_recurring(r_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        item = conn.execute('SELECT * FROM recurring WHERE id=?', (r_id,)).fetchone()
        if item:
            paid_row = conn.execute('SELECT SUM(amount) FROM transactions WHERE ref_id=? AND tx_type="loan"', (r_id,)).fetchone()
            paid = paid_row[0] if paid_row[0] else 0.0
            remaining = float(item['total_debt']) - paid
            
            if remaining > 0:
                amount_to_pay = min(float(item['amount']), remaining)
                conn.execute('INSERT INTO transactions (id, title, amount, category, date, tx_type, ref_id) VALUES (?,?,?,?,?,?,?)',
                    (str(uuid.uuid4()), item['title'], amount_to_pay, "Loans", datetime.now().strftime('%Y-%m-%d'), "loan", item['id']))
    return redirect(url_for('recurring'))

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0')
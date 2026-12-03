import os, json, secrets, hmac, sqlite3
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote
import pandas as pd
import streamlit as st

st.set_page_config(page_title='Aahar Restaurant', page_icon='🍴', layout='wide')
def config(key, default=''):
    if os.environ.get(key): return os.environ[key]
    try: return st.secrets.get(key, default)
    except Exception: return default

URL = config('DATABASE_URL')
PHONE = ''.join(c for c in config('AAHAR_WHATSAPP') if c.isdigit())
ADDRESS = config('AAHAR_ADDRESS', 'Kolkata')
PASSWORD = config('AAHAR_ADMIN_PASSWORD')
FEE = 30
@contextmanager
def db():
    if URL:
        import psycopg2
        conn = psycopg2.connect(URL, connect_timeout=10)
    else:
        conn = sqlite3.connect('aahar_v4.db', timeout=15)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback(); raise
    finally: conn.close()

def query(sql, args=(), read=False):
    with db() as conn:
        cur = conn.cursor()
        cur.execute(sql.replace('?', '%s') if URL else sql, args)
        if read:
            return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        return cur.rowcount

pk = 'BIGSERIAL PRIMARY KEY' if URL else 'INTEGER PRIMARY KEY AUTOINCREMENT'
try:
    query(f'''CREATE TABLE IF NOT EXISTS aahar_orders_v4 (
    order_id {pk}, order_date TEXT NOT NULL, customer_name TEXT NOT NULL,
    phone TEXT NOT NULL, address TEXT, items TEXT NOT NULL, food_total INTEGER NOT NULL,
    delivery_charge INTEGER NOT NULL, total_amount INTEGER NOT NULL,
    delivery_method TEXT NOT NULL, payment_method TEXT NOT NULL, status TEXT NOT NULL,
    cancellation_reason TEXT, access_code TEXT UNIQUE NOT NULL)''')
except Exception:
    st.error('Database connection failed. Check your database settings.'); st.stop()

MENU = {
 'Chicken Biryani': (149,'Biryani','🍗','Non-Veg'), 'Mutton Biryani': (220,'Biryani','🍛','Non-Veg'),
 'Egg Biryani': (100,'Biryani','🥚','Non-Veg'), 'Chicken Roll': (80,'Rolls','🌯','Non-Veg'),
 'Egg Roll': (50,'Rolls','🌯','Non-Veg'), 'Double Egg Roll': (70,'Rolls','🌯','Non-Veg'),
 'Veg Roll': (45,'Rolls','🌯','Veg'), 'Chicken Chowmein': (110,'Chinese','🍜','Non-Veg'),
 'Veg Chowmein': (80,'Chinese','🍜','Veg'), 'Chicken Fried Rice': (120,'Chinese','🍚','Non-Veg'),
 'Chilli Chicken': (160,'Chinese','🍗','Non-Veg'), 'Fish Thali': (130,'Thali','🐟','Non-Veg'),
 'Chicken Thali': (150,'Thali','🍱','Non-Veg'), 'Veg Thali': (90,'Thali','🥗','Veg'),
 'Egg Curry Rice': (100,'Thali','🍛','Non-Veg'), 'Chicken Pakora': (100,'Snacks','🍗','Non-Veg'),
 'French Fries': (70,'Snacks','🍟','Veg'), 'Cold Drink': (40,'Beverages','🥤','Veg'), 'Lassi': (60,'Beverages','🥛','Veg')}
for k,v in {'cart':{},'codes':[],'admin':False,'receipt':None}.items():
    if k not in st.session_state: st.session_state[k]=v
S=st.session_state

def whatsapp(label, message):
    if 10 <= len(PHONE) <= 15: st.link_button(label, f'https://wa.me/{PHONE}?text={quote(message)}')
    else: st.caption('Business WhatsApp number not configured.')

def status(s):
    if s=='Cancelled': st.error('🔴 Cancelled')
    elif s=='Completed': st.success('✅ Order completed — delivered or collected successfully.')
    elif s in ('Pending','Preparing'): st.warning('🟠 '+s)
    else: st.info('🔵 '+s)

def items(order):
    for item in json.loads(order['items']): st.write(f"{item['name']} × {item['quantity']}")

def go(page): S.nav=page

st.title(':red[🍴 AAHAR]')
st.subheader(':orange[Fresh Food • Homely Taste]')
st.caption('Delicious meals | '+ADDRESS)
page=st.sidebar.radio('Explore Aahar',['Home','Food Menu','Cart','My Orders','Contact Us','Owner Dashboard'],key='nav')
st.sidebar.metric('Cart items',sum(S.cart.values()))
if not URL: st.sidebar.caption('Demo storage: orders may be lost on hosted restarts.')

if page=='Home':
    st.success('Welcome to Aahar! Explore freshly prepared meals.')
    for col,(cat,emoji) in zip(st.columns(3), [('Biryani','🍛'),('Rolls','🌯'),('Thali','🍱')]):
        with col, st.container(border=True):
            st.header(emoji); st.subheader(cat)
            st.write(f"From ₹{min(v[0] for v in MENU.values() if v[1]==cat)}")
    st.button('Explore food menu',type='primary',on_click=go,args=('Food Menu',))
    whatsapp('Chat with Aahar','Hello Aahar, I would like to enquire about your menu.')

elif page=='Food Menu':
    st.header('🍽️ Explore our menu')
    search=st.text_input('Search food')
    a,b=st.columns(2)
    cat=a.selectbox('Category',['All']+sorted({v[1] for v in MENU.values()}))
    kind=b.selectbox('Preference',['All','Veg','Non-Veg'])
    filtered=[(n,v) for n,v in MENU.items() if search.lower() in n.lower() and cat in ('All',v[1]) and kind in ('All',v[3])]
    if not filtered: st.info('No matching dishes.')
    cols=st.columns(2)
    for i,(n,(p,c,e,t)) in enumerate(filtered):
        with cols[i%2], st.container(border=True):
            st.header(e); st.subheader(n); st.caption(('🟢 ' if t=='Veg' else '🔴 ')+t)
            st.markdown(f'**:red[₹{p}]**')
            qty=st.number_input('Quantity',1,20,1,key='qty'+n)
            if st.button('Add to cart',key='add'+n,type='primary'):
                S.cart[n]=min(50,S.cart.get(n,0)+qty); st.rerun()
    st.button('View cart',on_click=go,args=('Cart',))

elif page=='Cart':
    st.header('🛒 Shopping cart')
    if S.receipt:
        r=S.receipt
        st.success(f"Order #{r['id']} submitted. Awaiting confirmation.")
        st.write(f"Total ₹{r['total']}")
        st.info('Save your private tracking code. Do not share it.')
        st.text(r['code'])
        whatsapp('Notify restaurant',f"Hello Aahar, please confirm order #{r['id']}.")
        if st.button('Dismiss receipt'): S.receipt=None; st.rerun()
    if not S.cart: st.info('Your cart is empty.')
    else:
        for n,q in list(S.cart.items()):
            a,b,c,d=st.columns([3,1,1,1])
            a.write(f'{n} × {q} — ₹{MENU[n][0]*q}')
            if b.button('−',key='minus'+n):
                if q==1: del S.cart[n]
                else: S.cart[n]-=1
                st.rerun()
            if c.button('+',key='plus'+n): S.cart[n]=min(50,q+1); st.rerun()
            if d.button('Remove',key='remove'+n): del S.cart[n]; st.rerun()
        if st.button('Clear cart'): S.cart={}; st.rerun()
        method=st.radio('Delivery method',['Home Delivery','Restaurant Pickup'])
        subtotal=sum(MENU[n][0]*q for n,q in S.cart.items()); fee=FEE if method=='Home Delivery' else 0
        st.metric('Total payable',f'₹{subtotal+fee}'); st.caption(f'Food ₹{subtotal} + delivery ₹{fee}')
        with st.form('checkout'):
            name=st.text_input('Full name',max_chars=100); phone=st.text_input('Mobile number',max_chars=10)
            address=st.text_area('Delivery address',max_chars=500) if method=='Home Delivery' else ''
            st.write('Payment: Cash on delivery / pickup')
            consent=st.checkbox('I agree to share these details with Aahar to fulfil my order.')
            st.caption('Cancellation allowed before preparation begins.')
            submit=st.form_submit_button('Place order',type='primary')
        if submit:
            if not name.strip() or not (phone.isascii() and phone.isdigit() and len(phone)==10) or (method=='Home Delivery' and not address.strip()) or not consent:
                st.error('Complete all required details and consent.')
            else:
                code=secrets.token_urlsafe(24)
                data=json.dumps([{'name':n,'quantity':q,'price':MENU[n][0]} for n,q in S.cart.items()])
                query('''INSERT INTO aahar_orders_v4 (order_date,customer_name,phone,address,items,food_total,delivery_charge,total_amount,delivery_method,payment_method,status,cancellation_reason,access_code) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',(datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%Y-%m-%d %H:%M:%S'),name.strip(),phone,address.strip(),data,subtotal,fee,subtotal+fee,method,'Cash on Delivery / Pickup','Pending','',code))
                oid=query('SELECT order_id FROM aahar_orders_v4 WHERE access_code=?',(code,),True)[0]['order_id']
                S.codes.append(code); S.receipt={'id':oid,'total':subtotal+fee,'code':code}; S.cart={}; st.rerun()

elif page=='My Orders':
    st.header('📦 Track or cancel your order')
    code=st.text_input('Private tracking code',type='password')
    if st.button('Find order'):
        if query('SELECT order_id FROM aahar_orders_v4 WHERE access_code=?',(code.strip(),),True):
            if code.strip() not in S.codes: S.codes.append(code.strip())
        else: st.error('Order not found.')
    if not S.codes: st.info('Enter your private tracking code or place an order.')
    else:
        orders=query('SELECT * FROM aahar_orders_v4 WHERE access_code IN ('+','.join('?' for _ in S.codes)+') ORDER BY order_id DESC',tuple(S.codes),True)
        for o in orders:
            oid=o['order_id']
            with st.container(border=True):
                st.subheader(f'Order #{oid}'); status(o['status']); items(o); st.write(f"Total ₹{o['total_amount']}")
                if o['status'] in ('Pending','Confirmed'):
                    reason=st.selectbox('Cancellation reason',['Ordered by mistake','Changed my mind','Wrong address','Other'],key=f'reason{oid}')
                    confirm=st.checkbox('Confirm cancellation',key=f'confirm{oid}')
                    if st.button('Cancel order',key=f'cancel{oid}',disabled=not confirm):
                        changed=query("UPDATE aahar_orders_v4 SET status='Cancelled', cancellation_reason=? WHERE order_id=? AND access_code=? AND status IN ('Pending','Confirmed')",(reason,oid,o['access_code']))
                        if changed: st.rerun()
                        else: st.warning('Order status changed. Refresh.')
                elif o['status']=='Cancelled':
                    st.write('Reason: '+(o['cancellation_reason'] or 'Not specified'))
                    whatsapp('Notify restaurant of cancellation',f'Order #{oid} has been cancelled.')
                elif o['status']!='Completed': st.info('Contact the restaurant for cancellation assistance.')
                if o['status'] in ('Completed','Cancelled') and st.button('Order again',key=f'again{oid}'):
                    for item in json.loads(o['items']):
                        n=item['name']
                        if n in MENU: S.cart[n]=min(50,S.cart.get(n,0)+item['quantity'])
                    st.rerun()
        if st.button('Refresh orders'): st.rerun()

elif page=='Contact Us':
    st.header('📞 Contact Aahar'); st.write(ADDRESS)
    if PHONE: st.write('Phone: +'+PHONE)
    topic=st.selectbox('Enquiry',['Order enquiry','Delivery delay','Cancellation','Food quality','Corporate lunch','Monthly meals','Bulk orders'])
    msg=st.text_area('Your message')
    whatsapp('Send WhatsApp message',f'Hello Aahar, {topic}: {msg}')
    st.caption('WhatsApp opens separately. Press Send to deliver your message.')

elif page=='Owner Dashboard':
    st.header('📊 Restaurant management')
    if not PASSWORD: st.error('Configure AAHAR_ADMIN_PASSWORD first.'); st.stop()
    if not S.admin:
        pwd=st.text_input('Owner password',type='password')
        if st.button('Login'):
            if hmac.compare_digest(pwd.encode(),PASSWORD.encode()): S.admin=True; st.rerun()
            else: st.error('Incorrect password.')
    else:
        if st.button('Logout'): S.admin=False; st.rerun()
        if 'completed_notice' in S:
            st.success(f"Order #{S.pop('completed_notice')} marked as completed.")
        orders=query('SELECT * FROM aahar_orders_v4 ORDER BY order_id DESC',read=True)
        if not orders: st.info('No orders yet.')
        else:
            df=pd.DataFrame(orders); completed=df[df.status=='Completed']; cancelled=df[df.status=='Cancelled']
            a,b,c,d,e=st.columns(5)
            a.metric('Completed sales',f'₹{completed.total_amount.sum():,.0f}'); b.metric('Orders',len(df)); c.metric('Pending',int((df.status=='Pending').sum())); d.metric('Cancelled',len(cancelled)); e.metric('Completed orders',len(completed))
            st.metric('Cancellation rate',f'{len(cancelled)/len(df):.1%}')
            if not completed.empty:
                st.subheader('Daily sales'); st.bar_chart(completed.groupby(completed.order_date.str[:10]).total_amount.sum(),color='#E65100')
                products={}
                for o in completed.to_dict('records'):
                    for item in json.loads(o['items']): products[item['name']]=products.get(item['name'],0)+item['quantity']
                st.subheader('Bestselling items'); st.bar_chart(pd.Series(products),color='#C62828')
            st.subheader('Manage orders'); filt=st.selectbox('Status',['All']+sorted(df.status.unique().tolist()))
            for o in orders:
                oid=o['order_id']; current=o['status']
                if filt not in ('All',current): continue
                with st.expander(f"#{oid} | {current} | ₹{o['total_amount']}"):
                    status(current); st.write(o['customer_name'],o['phone'],o['address']); items(o)
                    next_delivery='Ready for Pickup' if o['delivery_method']=='Restaurant Pickup' else 'Out for Delivery'
                    transitions={'Pending':['Confirmed','Cancelled'],'Confirmed':['Preparing','Cancelled'],'Preparing':[next_delivery,'Cancelled'],'Ready for Pickup':['Completed','Cancelled'],'Out for Delivery':['Completed','Cancelled']}
                    if current in ('Ready for Pickup','Out for Delivery'):
                        if st.button('✅ Mark order as completed',key=f'complete{oid}',type='primary'):
                            if query("UPDATE aahar_orders_v4 SET status='Completed' WHERE order_id=? AND status=?",(oid,current)):
                                S.completed_notice=oid; st.rerun()
                            else: st.warning('Order changed. Refresh.')
                    if current in transitions:
                        new=st.selectbox('New status',[current]+transitions[current],key=f'status{oid}')
                        reason=st.text_input('Reason',key=f'ownerreason{oid}') if new=='Cancelled' else ''
                        if st.button('Save status',key=f'save{oid}'):
                            if new==current: st.info('No change.')
                            elif new=='Cancelled' and not reason.strip(): st.error('Enter a reason.')
                            elif query('UPDATE aahar_orders_v4 SET status=?, cancellation_reason=? WHERE order_id=? AND status=?',(new,reason,oid,current)): st.rerun()
                            else: st.warning('Order changed. Refresh.')
                    elif current=='Cancelled': st.write(o['cancellation_reason'])
            export=df.drop(columns=['access_code','customer_name','phone','address','cancellation_reason'])
            st.download_button('Download sales CSV for Power BI',export.to_csv(index=False),'aahar_sales.csv','text/csv')
        if st.button('Refresh dashboard'): st.rerun()

st.divider(); st.caption('AAHAR • Fresh Food | Homely Taste • Developed by Rias Data Analytics and Data Science')

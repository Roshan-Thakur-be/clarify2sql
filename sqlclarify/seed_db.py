"""Creates a demo SQLite database that is deliberately a bit ambiguous."""
import sqlite3, random, datetime as dt

def create_demo_db(path="demo.db"):
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.executescript("""
    DROP TABLE IF EXISTS employees; DROP TABLE IF EXISTS departments;
    DROP TABLE IF EXISTS customers; DROP TABLE IF EXISTS orders;
    DROP TABLE IF EXISTS order_items; DROP TABLE IF EXISTS products;
    CREATE TABLE departments(id INTEGER PRIMARY KEY, name TEXT, city TEXT);
    CREATE TABLE employees(id INTEGER PRIMARY KEY, name TEXT, department_id INTEGER,
        salary REAL, hire_date TEXT, created_at TEXT);
    CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT, city TEXT, signup_date TEXT);
    CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT);
    CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER, order_date TEXT,
        shipped_date TEXT, total REAL, status TEXT);
    CREATE TABLE order_items(id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER,
        quantity INTEGER, unit_price REAL);
    """)
    random.seed(7)
    depts = [("Engineering","Pune"),("Sales","Mumbai"),("HR","Vadodara"),("Finance","Pune")]
    cur.executemany("INSERT INTO departments(name,city) VALUES(?,?)", depts)
    base = dt.date(2022,1,1)
    for i in range(1,41):
        d = base + dt.timedelta(days=random.randint(0,1000))
        cur.execute("INSERT INTO employees(name,department_id,salary,hire_date,created_at) VALUES(?,?,?,?,?)",
                    (f"Employee {i}", random.randint(1,4), random.randint(30,150)*1000, d.isoformat(),
                     (d+dt.timedelta(days=random.randint(0,5))).isoformat()))
    cities = ["Pune","Mumbai","Vadodara","Delhi"]
    for i in range(1,31):
        cur.execute("INSERT INTO customers(name,city,signup_date) VALUES(?,?,?)",
                    (f"Customer {i}", random.choice(cities),
                     (base+dt.timedelta(days=random.randint(0,900))).isoformat()))
    for n,p,c in [("Laptop",60000,"Electronics"),("Phone",30000,"Electronics"),
                  ("Desk",8000,"Furniture"),("Chair",5000,"Furniture"),("Notebook",100,"Stationery")]:
        cur.execute("INSERT INTO products(name,price,category) VALUES(?,?,?)",(n,p,c))
    for i in range(1,101):
        od = base + dt.timedelta(days=random.randint(500,1100))
        oid = i
        items = random.randint(1,3); total = 0
        for _ in range(items):
            pid = random.randint(1,5); q = random.randint(1,4)
            price = cur.execute("SELECT price FROM products WHERE id=?",(pid,)).fetchone()[0]
            cur.execute("INSERT INTO order_items(order_id,product_id,quantity,unit_price) VALUES(?,?,?,?)",
                        (oid,pid,q,price)); total += q*price
        cur.execute("INSERT INTO orders(id,customer_id,order_date,shipped_date,total,status) VALUES(?,?,?,?,?,?)",
                    (oid, random.randint(1,30), od.isoformat(),
                     (od+dt.timedelta(days=random.randint(1,7))).isoformat(), total,
                     random.choice(["delivered","pending","cancelled"])))
    con.commit(); con.close()
    return path

if __name__ == "__main__":
    print("Created", create_demo_db())

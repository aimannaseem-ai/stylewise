import sqlite3

def get_db_connection():
    return sqlite3.connect("wardrobe.db")

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS clothes 
                      (id INTEGER PRIMARY KEY, filename TEXT, category TEXT, event TEXT, user_id INTEGER, wear_count INTEGER DEFAULT 0)''')
    conn.commit()
    conn.close()
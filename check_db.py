import mysql.connector
from config import DB_CONFIG

def check_data():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        
        print("--- Attendance Sample ---")
        cursor.execute("SELECT * FROM attendance LIMIT 5")
        for row in cursor.fetchall():
            print(row)
            
        print("\n--- ODTE Sample ---")
        cursor.execute("SELECT * FROM odte LIMIT 5")
        for row in cursor.fetchall():
            print(row)
            
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_data()

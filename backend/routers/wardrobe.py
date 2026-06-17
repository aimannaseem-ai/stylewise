# routers/wardrobe.py
from fastapi import APIRouter, HTTPException
import sqlite3
from database import get_db_connection

router = APIRouter()

@router.get("/wardrobe/{user_id}")
def get_user_wardrobe(user_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # 🌟 CRITICAL: Filter by user_id so users only see their own clothes
        cursor.execute("""
            SELECT id, filename, category, event, wear_count 
            FROM clothes 
            WHERE user_id = ?
        """, (user_id,))
        
        rows = cursor.fetchall()
        
        # Format the data for the frontend
        items = [
            {"id": row[0], "path": row[1], "category": row[2], "event": row[3], "wear_count": row[4] or 0} 
            for row in rows
        ]
        return items
    except Exception as e:
        print(f"Error: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()
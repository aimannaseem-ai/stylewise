from fastapi import APIRouter, Query
from utils import get_current_temp, CITY
from database import get_db_connection

router = APIRouter()

@router.get("/recommend-outfit/")
def recommend_outfit(event: str, user_id: int = Query(...)):
    # 1. Get current weather
    temp = get_current_temp()
    
    # Simple logic: If cold, look for Jacket, otherwise look for Shirt
    target_top = "Jacket" if temp < 20 else "Shirt"
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 🌟 UPDATED: Filter by user_id AND category AND event
    # We use ORDER BY RANDOM() to give a different suggestion each time
    cursor.execute("""
        SELECT id, filename, category, event 
        FROM clothes 
        WHERE user_id = ? AND category = ? AND event = ? 
        ORDER BY RANDOM() LIMIT 1
    """, (user_id, target_top, event))
    top = cursor.fetchone()
    
    # 🌟 UPDATED: Filter by user_id for the bottom as well
    cursor.execute("""
        SELECT id, filename, category, event 
        FROM clothes 
        WHERE user_id = ? AND category = 'Pants' AND event = ? 
        ORDER BY RANDOM() LIMIT 1
    """, (user_id, event))
    bottom = cursor.fetchone()
    
    conn.close()
    
    # Error handling if the specific user doesn't have enough clothes
    if not top or not bottom:
        return {
            "error": f"You don't have enough {event} clothes for {temp}°C weather.", 
            "temp": temp,
            "city": CITY
        }
        
    return {
        "temp": f"{temp}°C",
        "city": CITY,
        "event": event,
        "recommendation": {
            # Note: Indexing depends on your SELECT statement (0:id, 1:filename, 2:category)
            "top": {"id": top[0], "path": top[1], "category": top[2]},
            "bottom": {"id": bottom[0], "path": bottom[1], "category": bottom[2]}
        }
    }
import requests
from fastapi import APIRouter, HTTPException
from database import get_db_connection
from utils import get_normalized_path, to_base64_uri

router = APIRouter()

API_KEY = "fa-aOE6TnIaEeUM-VrgT3OM7y3Dg9v5O2hJkITm5"
RUN_URL = "https://api.fashn.ai/v1/run"
STATUS_URL = "https://api.fashn.ai/v1/status/{}"

@router.post("/run-tryon/{user_id}/{clothing_id}")
async def run_tryon(user_id: int, clothing_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Fetch paths from DB
    cursor.execute("SELECT filename FROM clothes WHERE id = ?", (clothing_id,))
    garment_row = cursor.fetchone()
    
    cursor.execute("SELECT profile_pic FROM user_profile WHERE user_id = ?", (user_id,))
    profile_row = cursor.fetchone()
    
    if not garment_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Garment not found")

    # Update wear count for styling logic
    cursor.execute("UPDATE clothes SET wear_count = COALESCE(wear_count, 0) + 1 WHERE id = ?", (clothing_id,))
    conn.commit()
    conn.close()

    # 2. Normalize paths (Crucial for Windows)
    garment_path = get_normalized_path(garment_row[0])
    person_path = get_normalized_path(profile_row[0] if profile_row and profile_row[0] else "person.jpg")

    # 3. Convert to Base64
    model_b64 = to_base64_uri(person_path)
    garment_b64 = to_base64_uri(garment_path)

    if not model_b64 or not garment_b64:
        raise HTTPException(status_code=400, detail="Image files missing on server.")

    # 4. Fashn.ai Request
    payload = {
        "model_name": "tryon-v1.6",
        "inputs": {
            "model_image": model_b64,
            "garment_image": garment_b64,
            "mode": "balanced"
        }
    }
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    
    response = requests.post(RUN_URL, headers=headers, json=payload)
    return response.json()

@router.get("/check-tryon-status/{prediction_id}")
async def check_status(prediction_id: str):
    headers = {"Authorization": f"Bearer {API_KEY}"}
    response = requests.get(STATUS_URL.format(prediction_id), headers=headers)
    return response.json()
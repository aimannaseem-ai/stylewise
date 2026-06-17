#original
import os
import uvicorn
import sqlite3
import hashlib
import requests
import time
import io
import base64
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from database import init_db
from utils import UPLOAD_DIR
from routers.upload import router as upload_router
from routers.recommend import router as recommend_router
from routers.wardrobe import router as wardrobe_router
from routers.rag import router as rag_router
from PIL import Image
from rembg import remove
import google.generativeai as genai
import asyncio
app = FastAPI()
chat_memory = {}  # store conversation per user
from groq import Groq
from gtts import gTTS
import os
import uuid
from pathlib import Path
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from routers.rag import get_rag_context
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# Load environment variables from backend/.env if present
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists() and load_dotenv is not None:
    load_dotenv(env_path)



# Configuration
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "494608128772-k2kiukn1gjrl8g03pb85785ta2pl3fqo.apps.googleusercontent.com")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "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")
GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "AIzaSyCuJVkLnqJqXFYAfj1DluLshx8u5OQZl9s")

client = Groq(api_key=GROQ_API_KEY)

genai.configure(api_key=GEMINI_API_KEY)
# Create a small model for the request
from pydantic import BaseModel
from fastapi import FastAPI, Body

#UPLOAD_DIR = "uploads" # Or your specific path new import
# Define the structure clearly
class GoogleAuthRequest(BaseModel):
    token: str

@app.post("/debug-upload")
async def debug_upload(audio: UploadFile = File(...)):
    return {"filename": audio.filename}



@app.post("/google-login")
async def google_login(data: GoogleAuthRequest):
    try:
        # data.token comes from the GoogleAuthRequest model above
        idinfo = id_token.verify_oauth2_token(
            data.token, 
            google_requests.Request(), 
            GOOGLE_CLIENT_ID
        )
        
        email = idinfo['email']
        
        conn = sqlite3.connect("wardrobe.db")
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
        user = cursor.fetchone()
        
        if not user:
            cursor.execute("INSERT INTO users (email, password) VALUES (?, ?)", 
                           (email, "GOOGLE_AUTH_USER"))
            conn.commit()
            user_id = cursor.lastrowid
        else:
            user_id = user[0]
            
        conn.close()
        return {"message": "Login successful", "user_id": user_id}

    except Exception as e:
        error_msg = str(e)
        print(f"Auth Error: {error_msg}")
        return JSONResponse(status_code=400, content={"error": "Invalid Google Token", "details": error_msg})


# ========== CONFIGURATION ==========

# Mount folders and CORS
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/images", StaticFiles(directory=UPLOAD_DIR), name="images")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Database
init_db()

# Register the routers
app.include_router(upload_router, tags=["Upload"])
app.include_router(recommend_router, tags=["Recommendations"])
app.include_router(wardrobe_router, tags=["Wardrobe View"])
app.include_router(rag_router, tags=["RAG"])

# --- MODELS ---
class AuthRequest(BaseModel):
    email: str
    password: str
    name: str = None
    gender: str = None

class OutfitRequest(BaseModel):
    user_id: int
    top_id: int
    bottom_id: int
    event: str

class ProfileRequest(BaseModel):
    name: str
    nickname: str
    dob: str
    body_type: str
    weight: str
    weight_unit: str
    height: str
    height_unit: str
    hair_length: str
    hair_style: str
    fav_colors: str

class TryOnRequest(BaseModel):
    user_id: int
    clothing_id: int

# --- DATABASE STARTUP SETUP ---
@app.on_event("startup")
def startup_db_setup():
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE, password TEXT, name TEXT, gender TEXT)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS saved_outfits (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, top_id INTEGER, bottom_id INTEGER, event TEXT)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS user_profile (user_id INTEGER PRIMARY KEY, name TEXT, nickname TEXT, dob TEXT, body_type TEXT, weight TEXT, weight_unit TEXT, height TEXT, height_unit TEXT, hair_length TEXT, hair_style TEXT, fav_colors TEXT)''')
    cursor.execute("PRAGMA table_info(clothes)")
    columns = [column[1] for column in cursor.fetchall()]
    if "user_id" not in columns:
        try:
            cursor.execute("ALTER TABLE clothes ADD COLUMN user_id INTEGER")
        except:
            pass
    if "wear_count" not in columns:
        try:
            cursor.execute("ALTER TABLE clothes ADD COLUMN wear_count INTEGER DEFAULT 0")
        except:
            pass
    # Add name and gender columns if they don't exist
    cursor.execute("PRAGMA table_info(users)")
    user_columns = [column[1] for column in cursor.fetchall()]
    if "name" not in user_columns:
        try:
            cursor.execute("ALTER TABLE users ADD COLUMN name TEXT")
        except:
            pass
    if "gender" not in user_columns:
        try:
            cursor.execute("ALTER TABLE users ADD COLUMN gender TEXT")
        except:
            pass
    conn.commit()
    conn.close()

# --- AUTHENTICATION ---
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

@app.post("/signup")
def signup(req: AuthRequest):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO users (email, password, name, gender) VALUES (?, ?, ?, ?)", 
                       (req.email, hash_password(req.password), req.name, req.gender))
        conn.commit()
        user_id = cursor.lastrowid
        return {"message": "User created successfully", "user_id": user_id}
    except sqlite3.IntegrityError:
        return JSONResponse(status_code=400, content={"error": "This email is already registered."})
    finally:
        conn.close()

@app.post("/login")
def login(req: AuthRequest):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email = ? AND password = ?", (req.email, hash_password(req.password)))
    user = cursor.fetchone()
    conn.close()
    if user:
        return {"message": "Login successful", "user_id": user[0]}
    return JSONResponse(status_code=401, content={"error": "Incorrect email or password."})

# --- PROFILE / LOOKBOOK / CLOTHES (Omitting redundant CRUD for brevity, keeping Try-On) ---
@app.post("/save-profile/{user_id}")
def save_user_profile(user_id: int, req: ProfileRequest):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("""REPLACE INTO user_profile (user_id, name, nickname, dob, body_type, weight, weight_unit, height, height_unit, hair_length, hair_style, fav_colors) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (user_id, req.name, req.nickname, req.dob, req.body_type, req.weight, req.weight_unit, req.height, req.height_unit, req.hair_length, req.hair_style, req.fav_colors))
    conn.commit()
    conn.close()
    return {"message": "Profile updated successfully"}

@app.get("/get-profile/{user_id}")
def get_user_profile(user_id: int):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM user_profile WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {"name": row[1], "nickname": row[2], "dob": row[3], "body_type": row[4], "weight": row[5], "weight_unit": row[6], "height": row[7], "height_unit": row[8], "hair_length": row[9], "hair_style": row[10], "fav_colors": row[11]}
    return {}

@app.post("/save-outfit/")
def save_outfit(req: OutfitRequest):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO saved_outfits (user_id, top_id, bottom_id, event) VALUES (?, ?, ?, ?)", (req.user_id, req.top_id, req.bottom_id, req.event))
    conn.commit()
    conn.close()
    return {"message": "Outfit saved successfully!"}

@app.get("/saved-outfits/{user_id}")
def get_saved_outfits(user_id: int):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    try:
        cursor.execute("""SELECT s.id, s.event, t.filename, b.filename FROM saved_outfits s JOIN clothes t ON s.top_id = t.id JOIN clothes b ON s.bottom_id = b.id WHERE s.user_id = ?""", (user_id,))
        outfits = cursor.fetchall()
        result = [{"id": o[0], "event": o[1], "top_path": o[2], "bottom_path": o[3]} for o in outfits]
        return {"saved_outfits": result}
    except Exception as e:
        return {"error": str(e)}
    finally:
        conn.close()

@app.delete("/delete-saved-outfit/{outfit_id}")
def delete_saved_outfit(outfit_id: int):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM saved_outfits WHERE id = ?", (outfit_id,))
        conn.commit()
        return {"message": "Saved outfit deleted"}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        conn.close()

@app.delete("/delete-item/{item_id}")
def delete_item(item_id: int):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM clothes WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    return {"message": "Deleted"}

# 🌟 VIRTUAL TRY-ON ENDPOINTS (UPDATED WITH PADDING LOGIC) 🌟

# 🔑 FASHN.AI CONFIG
FASHN_API_KEY = "fa-aOE6TnIaEeUM-VrgT3OM7y3Dg9v5O2hJkITm5"
RUN_URL = "https://api.fashn.ai/v1/run"
STATUS_URL = "https://api.fashn.ai/v1/status/{}"

# Helper to convert image bytes to Base64 (Same as your to_base64 in Colab)
def image_to_base64(image_bytes: bytes) -> str:
    encoded = base64.b64encode(image_bytes).decode()
    return f"data:image/jpeg;base64,{encoded}"

@app.post("/initiate-tryon")
async def initiate_tryon(
    person_file: UploadFile = File(None), # Optional if using person_url
    clothing_id: str = Form(...),
    user_id: str = Form(...),
    person_url: str = Form(None) # New field to hold the previous try-on result
):
    # 1. Get Garment as usual
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("SELECT filename FROM clothes WHERE id = ?", (clothing_id,))
    clothing = cursor.fetchone()
    if not clothing:
        conn.close()
        raise HTTPException(status_code=404, detail="Garment not found")

    cursor.execute("UPDATE clothes SET wear_count = COALESCE(wear_count, 0) + 1 WHERE id = ?", (clothing_id,))
    conn.commit()
    conn.close()

    garment_path = os.path.join(UPLOAD_DIR, clothing[0])

    #garment_path = os.path.normpath(os.path.join("wardrobe_images", clothing[0]))

    try:
        # 2. Get Model Image Data
        if person_url:
            # If a person_url exists, download that image to use as the model
            print(f"DEBUG: Layering mode - downloading previous result: {person_url}")
            response = requests.get(person_url)
            p_data = response.content
        else:
            # Otherwise use the fresh upload from the camera/gallery
            p_data = await person_file.read()

        # 3. Process Images
        p_img = Image.open(io.BytesIO(p_data)).convert("RGB")
        p_img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        
        # Convert to Base64
        buffer_p = io.BytesIO()
        p_img.save(buffer_p, format="JPEG")
        model_base64 = "data:image/jpeg;base64," + base64.b64encode(buffer_p.getvalue()).decode()

        with open(garment_path, "rb") as f:
            g_data = f.read()
        g_img = Image.open(io.BytesIO(g_data)).convert("RGB")
        g_img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        
        buffer_g = io.BytesIO()
        g_img.save(buffer_g, format="JPEG")
        garment_base64 = "data:image/jpeg;base64," + base64.b64encode(buffer_g.getvalue()).decode()

        # 4. Fashn.ai Request
        payload = {
            "model_name": "tryon-v1.6",
            "inputs": {
                "model_image": model_base64,
                "garment_image": garment_base64,
                "mode": "balanced"
            }
        }
        headers = {"Authorization": f"Bearer {FASHN_API_KEY}", "Content-Type": "application/json"}
        res = requests.post("https://api.fashn.ai/v1/run", headers=headers, json=payload)
        
        return res.json()

    except Exception as e:
        print(f"Layering Error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/poll-tryon")
def poll_tryon(prediction_id: str):
    headers = {"Authorization": f"Bearer {FASHN_API_KEY}"}
    # Matches your Colab STEP 6 logic
    response = requests.get(STATUS_URL.format(prediction_id), headers=headers)
    return response.json()

##----------chatbot---------------

@app.get("/tts")
async def text_to_speech(text: str):
    try:
        session_id = str(uuid.uuid4())[:8]
        filename = f"tts_{session_id}.mp3"
        filepath = os.path.join(UPLOAD_DIR, filename)
        
        tts = gTTS(text=text, lang="en")
        tts.save(filepath)
        
        return {"audio_url": f"/images/{filename}"}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
VOICE_DIR = "voice_records"
os.makedirs(VOICE_DIR, exist_ok=True)
app.mount("/voice", StaticFiles(directory=VOICE_DIR), name="voice")

genai.configure(api_key="AIzaSyCuJVkLnqJqXFYAfj1DluLshx8u5OQZl9s")
model = genai.GenerativeModel('gemini-2.5-flash')
# Updated Helper
def parse_transcription_result(transcription_result):
    if not transcription_result:
        return ""
    # If response_format="text", it's already a string
    if isinstance(transcription_result, str):
        return transcription_result
    # If it's an object (default JSON)
    if hasattr(transcription_result, "text"):
        return transcription_result.text
    return str(transcription_result)



@app.post("/voice-chat/{user_id}")
async def voice_chat(user_id: int, request: Request):
    session_id = str(uuid.uuid4())[:8]
    temp_input = os.path.join(VOICE_DIR, f"in_{session_id}.m4a")
    audio_filename = f"out_{session_id}.mp3"
    audio_out_path = os.path.join(VOICE_DIR, audio_filename)

    try:
        form = await request.form()
        # Ensure we look for the field name 'audio' specifically as sent by the frontend
        audio = form.get("audio") 
        
        if audio is None:
            # Check for common alternative names if 'audio' fails
            audio = form.get("file") or form.get("voice")
            
        if audio is None:
            raise HTTPException(status_code=400, detail="Missing audio upload. Field 'audio' is empty.")

        # --- REFINED FILE SAVING ---
        if hasattr(audio, "read"):
            # This is a standard UploadFile object
            content = await audio.read()
            original_name = getattr(audio, "filename", f"{session_id}.m4a")
        else:
            # Fallback if it arrives as raw bytes/string (often happens in some RN versions)
            content = audio if isinstance(audio, (bytes, bytearray)) else str(audio).encode()
            original_name = f"{session_id}.m4a"

        # Write to temp file
        with open(temp_input, "wb") as f:
            f.write(content)

        # --- STT with Groq Whisper ---
        # Note: Groq's API expects the file pointer or a tuple
        with open(temp_input, "rb") as file:
            transcription = client.audio.transcriptions.create(
                file=(original_name, file.read()), # Send filename + binary data
                model=GROQ_STT_MODEL,
                response_format="text",
            )

        # Use your existing helper to clean the Groq response
        user_text = parse_transcription_result(transcription)
        
        if not user_text or len(user_text.strip()) == 0:
            raise HTTPException(status_code=400, detail="No speech detected in audio.")

        # Get AI response
        ai_text = await generate_stylist_response(user_id, user_text)

        # --- TTS with gTTS ---
        tts = gTTS(text=ai_text, lang="en")
        tts.save(audio_out_path)

        return {
            "user_text": user_text,
            "ai_text": ai_text,
            "audio_url": f"/voice/{audio_filename}"
        }

    except Exception as e:
        print(f"VOICE CHAT ERROR: {str(e)}")
        # If it's already an HTTPException, re-raise it
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=f"Internal Server Error: {str(e)}")
    finally:
        # Cleanup temp file
        if os.path.exists(temp_input):
            try:
                os.remove(temp_input)
            except:
                pass

@app.get("/stylist-welcome/{user_id}")
async def stylist_welcome(user_id: int):
    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()
    cursor.execute("SELECT nickname, fav_colors, body_type FROM user_profile WHERE user_id = ?", (user_id,))
    p = cursor.fetchone()
    conn.close()

    name = p[0] if p and p[0] else "Stylist"
    colors = p[1] if p and p[1] else "vibrant tones"
    body = p[2] if p and p[2] else "your unique build"

    welcome_text = f"Welcome back, {name}! ✨ I've been looking at your profile—ready to find some looks that highlight your {body}? Maybe we should start with something in {colors}?"
    return {"welcome": welcome_text}

async def generate_stylist_response(user_id: int, message: str) -> str:
    import random

    conn = sqlite3.connect("wardrobe.db")
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM user_profile WHERE user_id = ?", (user_id,))
    p = cursor.fetchone()
    cursor.execute("SELECT category, event FROM clothes WHERE user_id = ?", (user_id,))
    clothes = cursor.fetchall()
    conn.close()

    wardrobe_summary = ", ".join([f"{c[0]} ({c[1]})" for c in clothes]) if clothes else "No clothes uploaded."
    nickname = p[2] if p else "Stylist"
    body = p[4] if p else "balanced build"
    height = f"{p[7]}{p[8]}" if p else "average height"
    colors = p[11] if p else "neutral tones"
    style_context = f"User: {nickname}, Body: {body}, Height: {height}, Colors: {colors}"

    styles = ["minimalist", "streetwear", "bold", "formal", "smart casual"]
    random_style = random.choice(styles)

    history = chat_memory.get(user_id, [])
    history.append(f"User: {message}")
    history = history[-6:]
    chat_memory[user_id] = history

    conversation = "\n".join(history)
    try:
        rag_context = get_rag_context(user_id, message, top_k=4)
    except Exception as e:
        print(f"RAG ERROR: {e}")
        rag_context = ""

    system_instructions = f"""
You are StyleWise AI, a personal fashion stylist.

USER PROFILE: {style_context}
WARDROBE: {wardrobe_summary}
STYLE MODE: {random_style}

RAG CONTEXT:
{rag_context}

RULES:
- Always give NEW outfit ideas (no repetition).
- If user asks same thing → answer differently.
- Be short, trendy, and natural.
- Use specific clothing suggestions (colors, fits, combinations).
- Avoid generic boring answers.
- If user said based on profile then include all profile details in the answer.
- If user said based on wardrobe then include all wardrobe details in the answer.
- If user said based on profile and wardrobe then include all profile and wardrobe details in the answer.
- Since you are speaking to the user, keep responses under 3 sentences.
- Use natural spoken language (e.g., "That'll look great!" instead of "The outfit is aesthetically pleasing").
"""

    try:
        response = model.generate_content(
            f"{system_instructions}\n\nConversation:\n{conversation}\n\nStylist:",
            generation_config={
                "temperature": 1.1,
                "top_p": 0.9,
                "top_k": 40,
            }
        )

        text = response.text if response.text else "Hmm, try asking me in a different way 👗"
        chat_memory[user_id].append(f"AI: {text}")
        return text
    except Exception as e:
        print(f"GEMINI ERROR: {str(e)}")
        return "Something went wrong. Try again!"

@app.get("/stream-chat/{user_id}")
async def stream_chat(user_id: int, message: str):
    text_out = await generate_stylist_response(user_id, message)

    async def event_stream():
        chunk_size = 60
        for start in range(0, len(text_out), chunk_size):
            chunk = text_out[start:start + chunk_size]
            yield f"data: {chunk}\n\n"
            await asyncio.sleep(0.03)
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")

@app.get("/chat-with-stylist/{user_id}")
async def chat_stylist(user_id: int, message: str):
    response_text = await generate_stylist_response(user_id, message)
    return {"response": response_text}
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
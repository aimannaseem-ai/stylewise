import os
import io
import torch
from fastapi import APIRouter, UploadFile, File, Form
from PIL import Image
from rembg import remove # 🌟 NEW: Background removal library
from utils import processor, model, device, CLASSES, UPLOAD_DIR
from database import get_db_connection

router = APIRouter()

@router.post("/upload-clothing/")
async def upload_clothing(
    file: UploadFile = File(...), 
    event: str = Form("Casual"),
    user_id: int = Form(...)
):
    # 1. Read the uploaded file
    image_data = await file.read()
    raw_image = Image.open(io.BytesIO(image_data)).convert('RGBA') # 🌟 Need RGBA for transparency
    
    # 2. 🌟 REMOVE BACKGROUND
    # This might take a second the first time as it downloads the model
    no_bg_image = remove(raw_image)

    # 3. 🌟 PASTE ON WHITE BACKGROUND
    # Create a white canvas the same size as the garment
    cleaned_image = Image.new("RGB", no_bg_image.size, (255, 255, 255))
    cleaned_image.paste(no_bg_image, (0, 0), no_bg_image)

    # 4. CLIP AI Classification (Using the cleaned image is more accurate!)
    inputs = processor(text=CLASSES, images=cleaned_image, return_tensors="pt", padding=True).to(device)
    with torch.no_grad():
        outputs = model(**inputs)
        idx = outputs.logits_per_image.argmax().item()
        category = CLASSES[idx].replace("a photo of a ", "").replace("a photo of ", "").capitalize()
    
    # 5. Save physically
    category_folder = os.path.join(UPLOAD_DIR, category)
    os.makedirs(category_folder, exist_ok=True)
    
    unique_filename = f"{user_id}_{file.filename.split('.')[0]}.jpg" # Force .jpg extension
    file_path = os.path.join(category_folder, unique_filename)

    # Save the cleaned image to disk
    cleaned_image.save(file_path, "JPEG", quality=95)
    
    # 6. Save to DB
    db_path = f"{category}/{unique_filename}"
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute(
        "INSERT INTO clothes (user_id, filename, category, event) VALUES (?, ?, ?, ?)", 
        (user_id, db_path, category, event)
    )
    conn.commit()
    conn.close()
    
    return {
        "user_id": user_id,
        "category": category, 
        "event": event, 
        "path": db_path
    }
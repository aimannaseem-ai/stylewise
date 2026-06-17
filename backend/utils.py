import torch
import requests
from transformers import CLIPProcessor, CLIPModel
import os
import base64
from pathlib import Path
# Config
WEATHER_API_KEY = "5b3e672f5296df5bb6be8b744bf3807e" 
CITY = "Lahore"
UPLOAD_DIR = "wardrobe_images"

# AI Setup
device = "cuda" if torch.cuda.is_available() else "cpu"
model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(device)
processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
CLASSES = ["a photo of a shirt", "a photo of pants", "a photo of a jacket"]

# Weather Helper
def get_current_temp():
    try:
        url = f"http://api.openweathermap.org/data/2.5/weather?q={CITY}&appid={WEATHER_API_KEY}&units=metric"
        response = requests.get(url).json()
        if response.get("cod") == 200:
            return response["main"]["temp"]
        return 22.0
    except:
        return 22.0

def get_normalized_path(filename: str) -> str:
    """Combines UPLOAD_DIR with filename and fixes slashes for Windows."""
    if not filename:
        return ""
    # Joins 'wardrobe_images' with 'shirt/img.jpg' and returns 'wardrobe_images\shirt\img.jpg'
    return os.path.normpath(os.path.join(UPLOAD_DIR, filename))

def to_base64_uri(file_path: str) -> str:
    """Converts local files to Base64 Data URIs for Fashn.ai."""
    if not os.path.exists(file_path):
        print(f"File not found: {file_path}")
        return None
    with open(file_path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode()
        return f"data:image/jpeg;base64,{encoded}"        
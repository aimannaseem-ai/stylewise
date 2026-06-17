import io
import os
import sqlite3
from typing import List

import numpy as np
import torch
from fastapi import APIRouter, HTTPException, Query
from PIL import Image

from database import get_db_connection
from utils import UPLOAD_DIR, device, model, processor

router = APIRouter()

RULES_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fashion_rules.md"))


def normalize_embedding(tensor: torch.Tensor) -> torch.Tensor:
    return tensor / tensor.norm(p=2, dim=-1, keepdim=True)


def get_text_embedding(text: str) -> np.ndarray:
    inputs = processor(text=[text], padding=True, return_tensors="pt").to(device)
    with torch.no_grad():
        output = model.get_text_features(**inputs)
        # Extract tensor from output object if needed
        emb = output if isinstance(output, torch.Tensor) else output.last_hidden_state
    return normalize_embedding(emb)[0].cpu().numpy()


def load_fashion_rules_sections() -> List[dict]:
    if not os.path.exists(RULES_PATH):
        return [{"id": "fashion_rules", "title": "Fashion Rules", "text": "No style guide available."}]

    with open(RULES_PATH, encoding="utf-8") as f:
        content = f.read().strip()

    sections = []
    current_title = "Fashion Rules"
    current_lines: List[str] = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if current_lines:
                sections.append({
                    "id": current_title.lower().replace(" ", "_"),
                    "title": current_title,
                    "text": " ".join(current_lines).strip(),
                })
            current_title = stripped.lstrip("#").strip()
            current_lines = []
        elif stripped:
            current_lines.append(stripped)
    if current_lines:
        sections.append({
            "id": current_title.lower().replace(" ", "_"),
            "title": current_title,
            "text": " ".join(current_lines).strip(),
        })
    return sections


def build_profile_docs(user_id: int) -> List[dict]:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT name, nickname, body_type, weight, weight_unit, height, height_unit, hair_length, hair_style, fav_colors FROM user_profile WHERE user_id = ?",
        (user_id,)
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        return [{"id": "user_profile", "title": "User Profile", "text": "No profile information found for this user."}]

    name, nickname, body_type, weight, weight_unit, height, height_unit, hair_length, hair_style, fav_colors = row
    profile_text = (
        f"Name: {name or nickname or 'Unknown'}, "
        f"Nickname: {nickname or 'None'}, "
        f"Body type: {body_type or 'unspecified'}, "
        f"Weight: {weight or 'unknown'} {weight_unit or ''}, "
        f"Height: {height or 'average'} {height_unit or ''}, "
        f"Hair: {hair_length or 'unknown'} length, {hair_style or 'unknown'} style, "
        f"Favorite colors: {fav_colors or 'none specified'}."
    )
    return [{"id": "user_profile", "title": "User Profile", "text": profile_text}]


def build_wardrobe_docs(user_id: int) -> List[dict]:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT category, event, filename FROM clothes WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return [{"id": "wardrobe_empty", "title": "Wardrobe", "text": "No wardrobe items are available for this user."}]

    docs = []
    for idx, row in enumerate(rows, start=1):
        category, event, filename = row
        docs.append({
            "id": f"wardrobe_item_{idx}",
            "title": f"Wardrobe Item {idx}",
            "text": f"Category: {category}, Event: {event}, Filename: {os.path.basename(filename)}.",
        })
    return docs


def get_rag_documents(user_id: int) -> List[dict]:
    documents = []
    documents.extend(load_fashion_rules_sections())
    documents.extend(build_profile_docs(user_id))
    documents.extend(build_wardrobe_docs(user_id))
    return documents


def get_rag_context(user_id: int, query: str, top_k: int = 4) -> str:
    documents = get_rag_documents(user_id)
    query_embedding = get_text_embedding(query)
    scored = []
    for doc in documents:
        doc_embedding = get_text_embedding(doc["text"])
        score = float(np.dot(query_embedding, doc_embedding))
        scored.append({**doc, "score": score})

    top_docs = sorted(scored, key=lambda item: item["score"], reverse=True)[:top_k]
    return "\n\n".join([f"{item['title']}: {item['text']}" for item in top_docs])


def get_image_embedding(image_path: str) -> np.ndarray:
    image = Image.open(image_path).convert("RGB")
    inputs = processor(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        output = model.get_image_features(**inputs)
        # Extract tensor from output object if needed
        emb = output if isinstance(output, torch.Tensor) else output.last_hidden_state
    return normalize_embedding(emb)[0].cpu().numpy()


def score_text_match(query_embedding: np.ndarray, item_text: str) -> float:
    item_embedding = get_text_embedding(item_text)
    return float(np.dot(query_embedding, item_embedding))


@router.get("/rag/query/")
async def rag_query(q: str = Query(...), user_id: int = Query(...), top_k: int = Query(4)):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, filename, category, event FROM clothes WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        raise HTTPException(status_code=404, detail="No wardrobe items found for this user.")

    query_embedding = get_text_embedding(q)
    results = []

    for row in rows:
        item_id, filename, category, event = row
        file_path = os.path.join(UPLOAD_DIR, filename)
        score = 0.0

        if os.path.exists(file_path):
            try:
                image_embedding = get_image_embedding(file_path)
                score = float(np.dot(query_embedding, image_embedding))
            except Exception:
                score = score_text_match(query_embedding, f"{category} {event}")
        else:
            score = score_text_match(query_embedding, f"{category} {event}")

        results.append({
            "id": item_id,
            "path": filename,
            "category": category,
            "event": event,
            "score": score,
        })

    results.sort(key=lambda item: item["score"], reverse=True)
    return {"query": q, "results": results[:top_k]}


@router.get("/rag/context/{user_id}")
async def rag_context(user_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT name, nickname, body_type, fav_colors FROM user_profile WHERE user_id = ?", (user_id,))
    profile = cursor.fetchone()
    cursor.execute("SELECT category, event, filename FROM clothes WHERE user_id = ?", (user_id,))
    wardrobe_rows = cursor.fetchall()
    conn.close()

    if not profile and not wardrobe_rows:
        raise HTTPException(status_code=404, detail="No profile or wardrobe data available.")

    profile_data = {
        "name": profile[0] if profile else None,
        "nickname": profile[1] if profile else None,
        "body_type": profile[2] if profile else None,
        "fav_colors": profile[3] if profile else None,
    }

    wardrobe = [
        {"category": row[0], "event": row[1], "path": row[2]} for row in wardrobe_rows
    ]
    return {"profile": profile_data, "wardrobe": wardrobe}

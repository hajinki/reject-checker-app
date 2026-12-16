import re, time, numpy as np
from google import genai
from google.genai import types
from dotenv import load_dotenv
load_dotenv()

import os
try:
    import streamlit as st
    if "GEMINI_API_KEY" in st.secrets:
        os.environ.setdefault("GEMINI_API_KEY", st.secrets["GEMINI_API_KEY"])
except Exception:
    pass

client = genai.Client()

MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite-preview",
] # 앞 모델이 막히면 뒤 모델로 전환
EMB_MODEL = "gemini-embedding-001"  # 3번에서 확인 후 필요하면 교체

def generate(contents, json_mode=True, tries=5):
    config = types.GenerateContentConfig(
        response_mime_type="application/json" if json_mode else None
    )
    last = None
    for attempt in range(tries):
        for m in MODELS:
            try:
                return client.models.generate_content(
                    model=m, contents=contents, config=config
                ).text
            except Exception as e:
                last = e
                print(f"[{m}] 실패: {str(e)[:100]}", flush=True)
        time.sleep(10 * (attempt + 1))  # 10, 20, 30, 40초
    raise last

def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) > 5]

def embed(texts, task):
    vecs = []
    for i in range(0, len(texts), 50):
        res = client.models.embed_content(
            model=EMB_MODEL, contents=texts[i:i + 50],
            config=types.EmbedContentConfig(task_type=task),
        )
        vecs += [e.values for e in res.embeddings]
        time.sleep(1)
    v = np.array(vecs, dtype="float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)
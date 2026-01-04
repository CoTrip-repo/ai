"""
기존 Vector DB 데이터 재임베딩 스크립트
LLM 태그 추출 후 재임베딩하여 검색 품질 향상
🆕 Gemini 2.5 Flash Lite 사용 (저비용 대량 배치)
"""

import asyncio
from typing import List
from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import Chroma
from app.config import settings
from app.services.db_service import engine, get_category_name
from sqlalchemy import text
import logging
import time
import requests
import json

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Gemini API 설정
GEMINI_API_URL = "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent"


def extract_tags_batch_with_gemini(places: list, api_key: str) -> dict:
    """
    Gemini 2.5 Flash Lite를 사용해 여러 장소의 의미 태그를 한 번에 추출
    (저비용, 1M 토큰 컨텍스트)
    """
    if not places:
        return {}
    
    try:
        # 장소 목록 텍스트 생성
        places_text = ""
        for p in places:
            places_text += f"ID {p['id']}: {p['name']} | {p['address']} | {p['category']}\n"
        
        prompt = f"""다음 장소들에 대해 검색에 도움이 될 의미 태그를 추출해주세요.

{places_text}

규칙:
1. 각 장소당 5-10개 키워드
2. 동의어, 유사어 포함 (예: 카페 → 커피숍, 카페, 디저트)
3. 형식: "ID 번호: 태그1 태그2 태그3 ..." (한 줄에 하나씩)
4. 태그만 출력

예시 출력:
ID 1: 카페 커피숍 커피 아메리카노 브런치 스터디
ID 2: 해수욕장 바다 해변 오션뷰 여름 물놀이

태그:"""
        
        # Gemini API 호출
        response = requests.post(
            f"{GEMINI_API_URL}?key={api_key}",
            headers={"Content-Type": "application/json"},
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": prompt}
                        ]
                    }
                ]
            },
            timeout=120  # 2분 타임아웃
        )
        
        if response.status_code != 200:
            logger.warning(f"⚠️ Gemini API 오류: {response.status_code} - {response.text[:200]}")
            return {}
        
        data = response.json()
        content = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        
        # 파싱
        result = {}
        for line in content.split("\n"):
            line = line.strip()
            if line.startswith("ID "):
                try:
                    parts = line.split(":", 1)
                    id_part = parts[0].replace("ID ", "").strip()
                    tags = parts[1].strip() if len(parts) > 1 else ""
                    tags = tags.replace(",", " ").replace('"', "").replace("'", "")
                    result[int(id_part)] = tags
                except:
                    continue
        
        logger.info(f"🏷️ Gemini 배치 태그 추출: {len(places)}개 → {len(result)}개 성공")
        return result
        
    except Exception as e:
        logger.warning(f"⚠️ Gemini 태그 추출 실패: {e}")
        return {}


def reinit_vector_db_with_tags():
    """Gemini 2.5 Flash Lite로 태그 추출 후 Vector DB 재초기화"""
    
    logger.info("🚀 Vector DB 재임베딩 시작 (Gemini 2.5 Flash Lite 사용)...")
    
    # Gemini API 키 (GMS_API_KEY 사용)
    gemini_api_key = settings.GMS_API_KEY
    
    # 임베딩 모델 초기화 (OpenAI 임베딩은 그대로)
    embeddings = OpenAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        openai_api_key=settings.GMS_API_KEY,
        openai_api_base=settings.GMS_BASE_URL
    )

    # 1. MySQL에서 모든 attraction 조회
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT 
                    a.id as attraction_id,
                    a.title as name,
                    a.addr1 as address,
                    a.content_type_id,
                    a.latitude,
                    a.longitude,
                    a.image1 as image_url,
                    s.sido_name,
                    g.gugun_name
                FROM attractions a
                LEFT JOIN sidos s ON a.sido_id = s.id
                LEFT JOIN guguns g ON a.gugun_id = g.id
                WHERE a.deleted_at IS NULL
                  AND a.latitude IS NOT NULL
                  AND a.longitude IS NOT NULL
                ORDER BY a.id
            """)
            
            result = conn.execute(query)
            attractions = [dict(zip(result.keys(), row)) for row in result.fetchall()]
            
        logger.info(f"📊 총 {len(attractions)}개 attraction 조회 완료")
        
    except Exception as e:
        logger.error(f"❌ MySQL 조회 실패: {e}")
        return
    
    # 2. 새 Vector Store 생성 (기존 것 삭제)
    import shutil
    import os
    
    persist_dir = settings.CHROMA_PERSIST_DIR
    if os.path.exists(persist_dir):
        shutil.rmtree(persist_dir)
        logger.info(f"🗑️ 기존 Vector DB 삭제: {persist_dir}")
    
    vector_store = Chroma(
        collection_name=settings.COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=persist_dir
    )
    
    # 3. 배치 처리 (Gemini 배치 호출)
    embedding_batch_size = 100  # 임베딩 배치
    gemini_batch_size = 100  # Gemini 한 번에 100개씩 (1M 토큰 지원)
    total_batches = (len(attractions) + embedding_batch_size - 1) // embedding_batch_size
    
    for batch_num in range(total_batches):
        start_idx = batch_num * embedding_batch_size
        end_idx = min(start_idx + embedding_batch_size, len(attractions))
        batch = attractions[start_idx:end_idx]
        
        # Gemini 배치 태그 추출
        all_tags = {}
        for i in range(0, len(batch), gemini_batch_size):
            gemini_batch = batch[i:i+gemini_batch_size]
            places = [
                {
                    "id": attr['attraction_id'],
                    "name": attr['name'] or "",
                    "address": attr['address'] or "",
                    "category": get_category_name(attr['content_type_id'])
                }
                for attr in gemini_batch
            ]
            tags_result = extract_tags_batch_with_gemini(places, gemini_api_key)
            all_tags.update(tags_result)
        
        documents = []
        metadatas = []
        
        for attr in batch:
            name = attr['name'] or ""
            address = attr['address'] or ""
            category = get_category_name(attr['content_type_id'])
            sido = attr['sido_name'] or "기타"
            gugun = attr['gugun_name'] or ""
            
            # 태그 가져오기
            tags = all_tags.get(attr['attraction_id'], "")
            
            # 임베딩 텍스트 생성
            location_info = sido
            if gugun:
                location_info += f" {gugun}"
            
            doc_text = f"{name} {address} {location_info} {category}"
            if tags:
                doc_text += f" | {tags}"
            
            documents.append(doc_text)
            metadatas.append({
                "attraction_id": attr['attraction_id'],
                "name": name,
                "category": category,
                "sido": sido,
                "gugun": gugun,
                "latitude": float(attr['latitude']) if attr['latitude'] else 0.0,
                "longitude": float(attr['longitude']) if attr['longitude'] else 0.0
            })
        
        # 배치 추가
        logger.info(f"⏳ 배치 {batch_num + 1}/{total_batches} 처리 중... ({len(batch)}개)")
        
        try:
            vector_store.add_texts(
                texts=documents,
                metadatas=metadatas
            )
            logger.info(f"✅ 배치 {batch_num + 1}/{total_batches} 완료")
            
            # Rate limiting
            time.sleep(0.5)
            
        except Exception as e:
            logger.error(f"❌ 배치 {batch_num + 1} 실패: {e}")
            continue
    
    logger.info(f"🎉 Vector DB 재임베딩 완료! 총 {len(attractions)}개")


if __name__ == "__main__":
    reinit_vector_db_with_tags()

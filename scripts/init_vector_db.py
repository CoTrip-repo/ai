"""
Vector DB 초기화 스크립트 (sido_name 사용)
MySQL에서 attraction 데이터를 가져와서 ChromaDB에 임베딩
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.db_service import engine, get_category_name
from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import Chroma
from app.config import settings
from sqlalchemy import text as sql_text
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def init_vector_db():
    """MySQL에서 데이터를 가져와 Vector DB 초기화 (sido_name 포함)"""
    
    logger.info("🚀 Vector DB 초기화 시작...")
    
    # 1. MySQL에서 모든 attraction 조회 (sido 정보 포함)
    try:
        with engine.connect() as conn:
            query = sql_text("""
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
            """)
            
            result = conn.execute(query)
            attractions = []
            
            for row in result:
                attractions.append({
                    "attraction_id": row[0],
                    "name": row[1],
                    "address": row[2] or "",
                    "category": get_category_name(row[3]),
                    "latitude": float(row[4]) if row[4] else 0.0,
                    "longitude": float(row[5]) if row[5] else 0.0,
                    "image_url": row[6],
                    "sido": row[7] or "기타",  # sido_name
                    "gugun": row[8] or ""  # gugun_name
                })
        
        logger.info(f"📊 MySQL에서 {len(attractions)}개의 attraction 조회")
        
        # 시도별 통계
        sido_stats = {}
        for attr in attractions:
            sido = attr["sido"]
            sido_stats[sido] = sido_stats.get(sido, 0) + 1
        logger.info(f"📍 시도별 분포: {sido_stats}")
        
        if not attractions:
            logger.error("❌ MySQL에 데이터가 없습니다!")
            return
        
        # 2. 임베딩 모델 초기화
        logger.info("🤖 OpenAI 임베딩 모델 초기화 중...")
        embeddings = OpenAIEmbeddings(
            model=settings.EMBEDDING_MODEL,
            openai_api_key=settings.GMS_API_KEY,
            openai_api_base=settings.GMS_BASE_URL
        )
        
        # 3. 기존 Vector Store 삭제 (재구축)
        logger.info("🗑️ 기존 ChromaDB 컬렉션 삭제 중...")
        try:
            import shutil
            import os
            if os.path.exists(settings.CHROMA_PERSIST_DIR):
                shutil.rmtree(settings.CHROMA_PERSIST_DIR)
                logger.info("✅ 기존 데이터 삭제 완료")
        except Exception as e:
            logger.warning(f"⚠️ 기존 데이터 삭제 실패 (무시): {e}")
        
        # 4. Vector Store 초기화 (빈 컬렉션)
        logger.info("📦 ChromaDB 컬렉션 생성 중...")
        vector_store = Chroma(
            collection_name=settings.COLLECTION_NAME,
            embedding_function=embeddings,
            persist_directory=settings.CHROMA_PERSIST_DIR
        )
        
        # 4. 배치 처리 (100개씩)
        BATCH_SIZE = 100
        total_batches = (len(attractions) + BATCH_SIZE - 1) // BATCH_SIZE
        
        logger.info(f"💾 {total_batches}개 배치로 나눠서 처리 중...")
        
        for i in range(0, len(attractions), BATCH_SIZE):
            batch = attractions[i:i + BATCH_SIZE]
            batch_num = (i // BATCH_SIZE) + 1
            
            # 문서 생성 (지역 정보 포함)
            documents = []
            metadatas = []
            
            for attr in batch:
                # 지역 정보를 텍스트에 포함 (sido + gugun)
                location_info = f"{attr['sido']}"
                if attr['gugun']:
                    location_info += f" {attr['gugun']}"
                
                doc_text = f"{attr['name']} {attr['address']} {location_info} {attr['category']}"
                documents.append(doc_text)
                
                metadatas.append({
                    "attraction_id": attr["attraction_id"],
                    "name": attr["name"],
                    "category": attr["category"],
                    "sido": attr["sido"],  # 시도 정보
                    "gugun": attr["gugun"],  # 구/군 정보 추가
                    "latitude": attr["latitude"],
                    "longitude": attr["longitude"]
                })
            
            # 배치 추가
            logger.info(f"⏳ 배치 {batch_num}/{total_batches} 처리 중... ({len(batch)}개)")
            
            try:
                vector_store.add_texts(
                    texts=documents,
                    metadatas=metadatas
                )
                logger.info(f"✅ 배치 {batch_num}/{total_batches} 완료")
                
                # API 제한 방지를 위한 대기
                if batch_num < total_batches:
                    time.sleep(1)
                    
            except Exception as e:
                logger.error(f"❌ 배치 {batch_num} 실패: {e}")
                # 계속 진행
        
        # 5. 확인
        count = vector_store._collection.count()
        logger.info(f"✅ Vector DB 초기화 완료! 총 {count}개 문서 저장")
        
        # 6. 테스트 검색
        logger.info("🔍 테스트 검색 중...")
        test_results = vector_store.similarity_search("제주도 바다", k=5)
        logger.info(f"테스트 검색 결과: {len(test_results)}개")
        for idx, doc in enumerate(test_results, 1):
            logger.info(f"  {idx}. {doc.metadata.get('name')} - {doc.metadata.get('sido')} ({doc.metadata.get('category')})")
        
        logger.info("🎉 초기화 완료! 이제 AI 추천을 사용할 수 있습니다!")
        
    except Exception as e:
        logger.error(f"❌ 오류 발생: {e}", exc_info=True)

if __name__ == "__main__":
    init_vector_db()

"""
Vector DB 관리 서비스
실시간으로 attraction을 Vector DB에 추가
Gemini 2.5 Flash Lite 태그 추출 후 임베딩 (저비용)
"""

from typing import List
from app.services.rag_service import rag_service
from app.services.db_service import engine, get_category_name
from app.services.spring_boot_client import spring_boot_client
from app.config import settings
from sqlalchemy import text
import requests
import logging

logger = logging.getLogger(__name__)


def predict_category(title: str, address: str) -> int:
    """
    키워드 기반 카테고리 예측
    """
    text_lower = f"{title} {address}".lower()
    
    if any(kw in text_lower for kw in ["박물관", "미술관", "전시관", "문화원", "갤러리"]):
        return 2  # 문화시설
    elif any(kw in text_lower for kw in ["축제", "공연", "행사", "페스티벌", "콘서트"]):
        return 3  # 축제공연행사
    elif any(kw in text_lower for kw in ["호텔", "모텔", "펜션", "숙박", "리조트", "게스트하우스"]):
        return 6  # 숙박
    elif any(kw in text_lower for kw in ["마트", "시장", "쇼핑", "백화점", "아울렛", "몰"]):
        return 7  # 쇼핑
    elif any(kw in text_lower for kw in ["수영", "스키", "골프", "레포츠", "체육", "스포츠", "클라이밍", "서핑"]):
        return 5  # 레포츠
    elif any(kw in text_lower for kw in ["코스", "투어", "여행"]):
        return 4  # 여행코스
    else:
        return 1  # 기본: 관광지

# Gemini API 설정
GEMINI_API_URL = "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent"


class VectorService:
    """Vector DB 업데이트 서비스"""
    
    def __init__(self):
        self.rag_service = rag_service
        self.gemini_api_key = settings.GMS_API_KEY
    
    def _extract_tags_and_category_with_gemini(self, name: str, address: str, current_category: str) -> tuple:
        """
        Gemini 2.5 Flash Lite를 사용해 장소의 의미 태그 + 카테고리 분류
        
        Args:
            name: 장소명
            address: 주소
            current_category: 현재 카테고리
            
        Returns:
            (tags: str, category_id: int) 튜플
        """
        try:
            prompt = f"""다음 장소에 대해 두 가지를 분석해주세요.

장소명: {name}
주소: {address}

=== 작업 1: 카테고리 분류 ===
다음 중 하나를 선택하세요:
1=관광지 (ex: 국립공원, 유적지, 전망대)
2=문화시설 (ex: 박물관, 미술관, 공연장)
3=축제공연행사 (ex: 지역축제, 콘서트, 행사)
4=여행코스 (ex: 둘레길, 투어코스)
5=레포츠 (ex: 스키장, 서핑, 클라이밍)
6=숙박 (ex: 호텔, 펜션, 스테이, 민박, 리조트, 게스트하우스, 한옥, 에어비앤비)
7=쇼핑 (ex: 백화점, 시장, 아울렛)
8=음식점 (ex: 레스토랑, 카페, 식당, 맛집)

=== 작업 2: 태그 추출 ===
검색에 도움이 될 키워드 5-10개를 추출하세요.

=== 출력 형식 (반드시 이 형식으로) ===
CATEGORY:숫자
TAGS:태그들 공백구분

예시:
CATEGORY:6
TAGS:펜션 숙소 휴양 바다전망 오션뷰 커플여행"""
            
            response = requests.post(
                f"{GEMINI_API_URL}?key={self.gemini_api_key}",
                headers={"Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": prompt}]}]
                },
                timeout=30
            )
            
            if response.status_code != 200:
                logger.warning(f"Gemini API error: {response.status_code}")
                return "", predict_category(name, address)
            
            data = response.json()
            result_text = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            
            # 파싱
            category_id = 1  # 기본값
            tags = ""
            
            for line in result_text.strip().split("\n"):
                if line.startswith("CATEGORY:"):
                    try:
                        cat_num = int(line.replace("CATEGORY:", "").strip())
                        if 1 <= cat_num <= 8:
                            category_id = cat_num
                    except:
                        pass
                elif line.startswith("TAGS:"):
                    tags = line.replace("TAGS:", "").strip()
            
            # 8=음식점은 DB에 없으므로 1(관광지)로 매핑
            if category_id == 8:
                category_id = 1
            
            logger.info(f"Gemini analysis: {name} → category={category_id}, tags={tags[:30]}...")
            return tags, category_id
            
        except Exception as e:
            logger.warning(f"Gemini analysis failed ({name}): {e}")
            return "", predict_category(name, address)
    
    async def add_attraction(self, attraction_id: int, extract_tags: bool = True) -> bool:
        """
        단일 attraction을 Vector DB에 추가
        
        Args:
            attraction_id: Attraction ID
            extract_tags: LLM으로 태그 추출 여부 (기본 True)
            
        Returns:
            성공 여부
        """
        try:
            # 1. MySQL에서 attraction 조회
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
                    WHERE a.id = :attraction_id
                      AND a.deleted_at IS NULL
                """)
                
                result = conn.execute(query, {"attraction_id": attraction_id})
                row = result.fetchone()
                
                if not row:
                    logger.warning(f"Attraction {attraction_id} not found in DB")
                    return False
                
                # 좌표 체크
                if not row[4] or not row[5]:
                    logger.warning(f"Attraction {attraction_id} has no coordinates (lat: {row[4]}, lon: {row[5]})")
                    return False
                
                # 2. 문서 생성
                attraction = {
                    "attraction_id": row[0],
                    "name": row[1],
                    "address": row[2] or "",
                    "category": get_category_name(row[3]),
                    "latitude": float(row[4]),
                    "longitude": float(row[5]),
                    "image_url": row[6],
                    "sido": row[7] or "기타",
                    "gugun": row[8] or ""  # gugun_name 추가
                }
                
                # 3. Gemini로 태그 + 카테고리 분류 (통합)
                tags = ""
                gemini_category_id = 1  # 기본값
                if extract_tags:
                    tags, gemini_category_id = self._extract_tags_and_category_with_gemini(
                        attraction['name'],
                        attraction['address'],
                        attraction['category']
                    )
                
                # 4. 임베딩할 텍스트 생성 (sido + gugun + 태그 포함)
                location_info = f"{attraction['sido']}"
                if attraction['gugun']:
                    location_info += f" {attraction['gugun']}"
                
                doc_text = f"{attraction['name']} {attraction['address']} {location_info} {attraction['category']}"
                if tags:
                    doc_text += f" | {tags}"  # 태그 추가
                
                metadata = {
                    "attraction_id": attraction["attraction_id"],
                    "name": attraction["name"],
                    "category": attraction["category"],
                    "sido": attraction["sido"],
                    "gugun": attraction["gugun"]
                }
                
                # 5. Vector DB에 추가
                self.rag_service.add_documents([doc_text], [metadata])
                
                logger.info(f"Added attraction {attraction_id} to Vector DB: {attraction['name']}")
                
                # 6. Spring 콜백 (Gemini가 분류한 카테고리 사용)
                try:
                    callback_data = {
                        "contentTypeId": gemini_category_id
                    }
                    
                    await spring_boot_client.put(
                        f"/api/v1/attractions/{attraction_id}/ai-classification",
                        json=callback_data
                    )
                    
                    logger.info(f"Category classified: {attraction_id} -> {gemini_category_id}")
                except Exception as e:
                    # 카테고리 분류 실패해도 임베딩은 성공 처리
                    logger.warning(f"Category callback failed for {attraction_id}: {e}")
                
                return True
                
        except Exception as e:
            logger.error(f"Failed to add attraction {attraction_id}: {e}", exc_info=True)
            return False




# 싱글톤 인스턴스
vector_service = VectorService()

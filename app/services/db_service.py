from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
from app.config import settings
from typing import List, Optional, Tuple
import logging
import math

logger = logging.getLogger(__name__)

# MySQL 연결 
DATABASE_URL = f"mysql+pymysql://{settings.MYSQL_USER}:{settings.MYSQL_PASSWORD}@{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/{settings.MYSQL_DATABASE}?charset=utf8mb4"

engine = create_engine(
    DATABASE_URL,
    poolclass=QueuePool,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True
)

def get_attractions_by_ids(attraction_ids: List[int]) -> List[dict]:
    """
    MySQL에서 attraction 정보 조회
    
    Args:
        attraction_ids: attraction ID 리스트
        
    Returns:
        attraction 정보 딕셔너리 리스트
    """
    if not attraction_ids:
        return []
    
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT 
                    id as attraction_id,
                    title as name,
                    addr1 as address,
                    content_type_id,
                    latitude,
                    longitude,
                    image1 as image_url
                FROM attractions
                WHERE id IN :ids
                  AND deleted_at IS NULL
            """)
            
            result = conn.execute(query, {"ids": tuple(attraction_ids)})
            
            attractions = []
            for row in result:
                attractions.append({
                    "attraction_id": row[0],
                    "name": row[1],
                    "address": row[2] or "",
                    "category": get_category_name(row[3]),
                    "latitude": float(row[4]) if row[4] else 0.0,
                    "longitude": float(row[5]) if row[5] else 0.0,
                    "image_url": row[6]
                })
            
            logger.info(f"Fetched {len(attractions)} attractions from DB")
            return attractions
            
    except Exception as e:
        logger.error(f"Failed to fetch attractions: {e}")
        return []


def get_nearby_attractions(
    latitude: float, 
    longitude: float, 
    radius_km: float = 2.0,
    limit: int = 20
) -> List[dict]:
    """
    특정 위치 주변의 attraction 조회 (거리 기반)
    
    Args:
        latitude: 중심 위도
        longitude: 중심 경도
        radius_km: 반경 (km)
        limit: 최대 개수
        
    Returns:
        주변 attraction 리스트 (거리순 정렬)
    """
    try:
        with engine.connect() as conn:
            # Haversine 공식으로 거리 계산
            query = text("""
                SELECT 
                    id as attraction_id,
                    title as name,
                    addr1 as address,
                    content_type_id,
                    latitude,
                    longitude,
                    image1 as image_url,
                    (
                        6371 * acos(
                            cos(radians(:lat)) * 
                            cos(radians(latitude)) * 
                            cos(radians(longitude) - radians(:lon)) + 
                            sin(radians(:lat)) * 
                            sin(radians(latitude))
                        )
                    ) AS distance_km
                FROM attractions
                WHERE latitude IS NOT NULL 
                  AND longitude IS NOT NULL
                  AND deleted_at IS NULL
                HAVING distance_km <= :radius
                ORDER BY distance_km
                LIMIT :limit
            """)
            
            result = conn.execute(query, {
                "lat": latitude,
                "lon": longitude,
                "radius": radius_km,
                "limit": limit
            })
            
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
                    "distance_km": round(float(row[7]), 2)
                })
            
            logger.info(f"Found {len(attractions)} attractions within {radius_km}km")
            return attractions
            
    except Exception as e:
        logger.error(f"Failed to fetch nearby attractions: {e}")
        return []


def search_nearby_with_spatial_index(
    latitude: float,
    longitude: float,
    radius_km: float = 5.0,
    keyword: str = None,
    limit: int = 100
) -> List[dict]:
    """
    🆕 공간 인덱스(SPATIAL INDEX)를 사용한 반경 검색
    ST_Distance_Sphere() + SPATIAL INDEX로 풀스캔 없이 빠른 검색
    
    Args:
        latitude: 중심 위도
        longitude: 중심 경도
        radius_km: 반경 (km)
        keyword: 검색 키워드 (name, address에서 LIKE 검색)
        limit: 최대 개수
        
    Returns:
        주변 attraction 리스트 (거리순 정렬) + attraction_id 리스트
    """
    try:
        with engine.connect() as conn:
            # 공간 인덱스 + ST_Distance_Sphere 사용
            # radius_km * 1000 = 미터 단위
            radius_m = radius_km * 1000
            
            # 키워드 있으면 LIKE 조건 추가
            keyword_condition = ""
            params = {
                "lon": longitude,
                "lat": latitude,
                "radius_m": radius_m,
                "limit": limit
            }
            
            if keyword:
                keyword_condition = "AND (title LIKE :keyword OR addr1 LIKE :keyword)"
                params["keyword"] = f"%{keyword}%"
            
            query = text(f"""
                SELECT 
                    id as attraction_id,
                    title as name,
                    addr1 as address,
                    content_type_id,
                    latitude,
                    longitude,
                    image1 as image_url,
                    ST_Distance_Sphere(
                        location,
                        ST_GeomFromText(CONCAT('POINT(', :lat, ' ', :lon, ')'), 4326)
                    ) AS distance_m
                FROM attractions
                WHERE location IS NOT NULL
                  AND deleted_at IS NULL
                  AND ST_Distance_Sphere(
                      location,
                      ST_GeomFromText(CONCAT('POINT(', :lat, ' ', :lon, ')'), 4326)
                  ) <= :radius_m
                  {keyword_condition}
                ORDER BY distance_m
                LIMIT :limit
            """)
            
            result = conn.execute(query, params)
            
            attractions = []
            attraction_ids = []
            for row in result:
                attraction_id = row[0]
                attraction_ids.append(attraction_id)
                attractions.append({
                    "attraction_id": attraction_id,
                    "name": row[1],
                    "address": row[2] or "",
                    "category": get_category_name(row[3]),
                    "latitude": float(row[4]) if row[4] else 0.0,
                    "longitude": float(row[5]) if row[5] else 0.0,
                    "image_url": row[6],
                    "distance_km": round(float(row[7]) / 1000, 2) if row[7] else 0.0
                })
            
            logger.info(f"Spatial index search: {len(attractions)} items (radius {radius_km}km, keyword={keyword})")
            return attractions, attraction_ids
            
    except Exception as e:
        logger.error(f"공간 인덱스 검색 실패 (location 컬럼 없을 수 있음): {e}")
        # Fallback: 기존 Haversine 방식 사용
        logger.info("Fallback: Haversine 방식으로 검색")
        attractions = get_nearby_attractions(latitude, longitude, radius_km, limit)
        attraction_ids = [a["attraction_id"] for a in attractions]
        return attractions, attraction_ids


def get_category_name(content_type_id: Optional[int]) -> str:
    """
    content_type_id를 카테고리명으로 변환
    DB의 content_type 테이블 기준 (7개 카테고리)
    """
    category_map = {
        1: "관광지",
        2: "문화시설",
        3: "축제공연행사",
        4: "여행코스",
        5: "레포츠",
        6: "숙박",
        7: "쇼핑"
    }
    return category_map.get(content_type_id, "관광지")  # 기본값: 관광지


def get_all_gugun_names() -> List[str]:
    """
    DB에서 모든 구/군 이름 조회
    
    Returns:
        구/군 이름 리스트
    """
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT DISTINCT gugun_name 
                FROM guguns 
                WHERE gugun_name IS NOT NULL
                ORDER BY gugun_name
            """)
            result = conn.execute(query)
            gugun_names = [row[0] for row in result]
            logger.info(f"Loaded {len(gugun_names)} gugun names from DB")
            return gugun_names
    except Exception as e:
        logger.error(f"Failed to load gugun names: {e}")
        return []


def test_connection() -> bool:
    """DB 연결 테스트"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("MySQL connection successful")
        return True
    except Exception as e:
        logger.error(f"MySQL connection failed: {e}")
        return False

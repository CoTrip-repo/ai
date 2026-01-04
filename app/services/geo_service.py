"""
공간 검색 서비스
위경도 기반 거리 계산 및 근처 필터링
(GeoUtil.java 참고하여 Python으로 구현)
"""

import math
import logging
from typing import List, Tuple, Dict, Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# 지구 반경 (km) - WGS84
EARTH_RADIUS_KM = 6371.0


@dataclass
class GeoPoint:
    """위경도 좌표"""
    latitude: float
    longitude: float


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    두 지점 간 거리 계산 (Haversine 공식)
    
    Args:
        lat1, lon1: 첫 번째 지점 위경도
        lat2, lon2: 두 번째 지점 위경도
    
    Returns:
        거리 (km)
    """
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    
    a = (math.sin(delta_lat / 2) ** 2 + 
         math.cos(lat1_rad) * math.cos(lat2_rad) * 
         math.sin(delta_lon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    
    return EARTH_RADIUS_KM * c


def filter_by_distance(
    results: List[Tuple[Any, float]], 
    center_lat: float, 
    center_lon: float,
    max_distance_km: float = 3.0
) -> List[Tuple[Any, float, float]]:
    """
    검색 결과를 거리로 필터링
    
    Args:
        results: [(Document, score), ...] 리스트
        center_lat, center_lon: 기준점 위경도
        max_distance_km: 최대 거리 (km)
    
    Returns:
        [(Document, score, distance_km), ...] 거리순 정렬된 리스트
    """
    filtered = []
    
    for doc, score in results:
        doc_lat = doc.metadata.get("latitude")
        doc_lon = doc.metadata.get("longitude")
        
        if doc_lat is None or doc_lon is None:
            continue
        
        distance = haversine_distance(center_lat, center_lon, doc_lat, doc_lon)
        
        if distance <= max_distance_km:
            filtered.append((doc, score, distance))
    
    # 거리순 정렬
    filtered.sort(key=lambda x: x[2])
    
    logger.info(f"📏 거리 필터링: {len(results)} → {len(filtered)} (반경 {max_distance_km}km)")
    return filtered


def boost_score_by_distance(
    results: List[Tuple[Any, float]], 
    center_lat: float, 
    center_lon: float,
    max_distance_km: float = 5.0,
    distance_weight: float = 0.3
) -> List[Tuple[Any, float]]:
    """
    거리 기반 점수 부스팅 (가까울수록 높은 점수)
    
    Args:
        results: [(Document, score), ...] 리스트
        center_lat, center_lon: 기준점 위경도
        max_distance_km: 최대 거리 (km)
        distance_weight: 거리 가중치 (0~1)
    
    Returns:
        [(Document, boosted_score), ...] 점수순 정렬된 리스트
    """
    boosted = []
    
    for doc, original_score in results:
        doc_lat = doc.metadata.get("latitude")
        doc_lon = doc.metadata.get("longitude")
        
        if doc_lat is None or doc_lon is None:
            boosted.append((doc, original_score))
            continue
        
        distance = haversine_distance(center_lat, center_lon, doc_lat, doc_lon)
        
        # 거리 점수: 가까울수록 1에 가까움, 멀수록 0에 가까움
        # distance_score = max(0, 1 - (distance / max_distance_km))
        if distance <= max_distance_km:
            distance_score = 1 - (distance / max_distance_km)
        else:
            distance_score = 0
        
        # 최종 점수: 원본 점수(낮을수록 좋음)에 거리 보정
        # 원본 score는 ChromaDB 거리(낮을수록 유사), 우리는 가까운 것도 보상해야 함
        # boosted_score = original_score * (1 - distance_weight * distance_score)
        boosted_score = original_score * (1 - distance_weight * distance_score)
        
        boosted.append((doc, boosted_score))
    
    # 점수순 정렬 (낮을수록 좋음)
    boosted.sort(key=lambda x: x[1])
    
    return boosted


def get_bounding_box(lat: float, lon: float, radius_km: float) -> Dict[str, float]:
    """
    특정 지점을 중심으로 한 바운딩 박스 계산
    
    Args:
        lat, lon: 중심점 위경도
        radius_km: 반경 (km)
    
    Returns:
        {
            "min_lat": ...,
            "max_lat": ...,
            "min_lon": ...,
            "max_lon": ...
        }
    """
    # 위도 1도 ≈ 111km
    lat_delta = radius_km / 111.0
    
    # 경도 1도는 위도에 따라 다름 (적도에서 111km, 극지방에서 0km)
    lon_delta = radius_km / (111.0 * math.cos(math.radians(lat)))
    
    return {
        "min_lat": lat - lat_delta,
        "max_lat": lat + lat_delta,
        "min_lon": lon - lon_delta,
        "max_lon": lon + lon_delta
    }


# 근처 검색 키워드
NEARBY_KEYWORDS = ["근처", "주변", "가까운", "인근", "도보", "근방", "주위", "앞", "뒤", "옆"]


def is_nearby_search(text: str) -> bool:
    """근처/주변 검색인지 판단"""
    return any(keyword in text for keyword in NEARBY_KEYWORDS)


def extract_place_from_text(text: str) -> Tuple[str, str]:
    """
    텍스트에서 장소명과 목적 추출
    
    예: "김포공항 근처 카페" → ("김포공항", "카페")
    예: "경복궁 주변 맛집" → ("경복궁", "맛집")
    예: "판교역(성남시) 근처 카페" → ("판교역", "카페")
    """
    for keyword in NEARBY_KEYWORDS:
        if keyword in text:
            parts = text.split(keyword, 1)  # 첫 번째만 split
            if len(parts) >= 2:
                place = parts[0].strip()
                purpose = parts[1].strip()
                
                # 괄호 안 내용 제거: "판교역(성남시)" → "판교역"
                import re
                place = re.sub(r'\([^)]*\)', '', place).strip()
                
                return (place, purpose)
    
    return ("", text)


def get_known_place_location(place_name: str) -> Dict:
    """
    알려진 장소의 위치 정보 반환
    
    카카오 API를 사용하므로 내장 매핑 제거
    항상 None을 반환하여 카카오 API로 Fallback
    
    Args:
        place_name: 장소명
    
    Returns:
        None (카카오 API 사용)
    """
    return None


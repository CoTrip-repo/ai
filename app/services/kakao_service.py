"""
카카오 Local API 서비스
장소명 → 위경도 변환 및 주변 장소 검색
"""

import httpx
import logging
from typing import Optional, Dict, List, Tuple
from app.config import settings

logger = logging.getLogger(__name__)

KAKAO_LOCAL_API_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


class KakaoLocalService:
    """카카오 Local API를 사용한 장소 검색 서비스"""
    
    def __init__(self):
        self.api_key = settings.KAKAO_REST_API_KEY
        self.headers = {
            "Authorization": f"KakaoAK {self.api_key}",
            # KA 헤더: 서버 사이드 호출 시 필요
            "KA": "sdk/1.0 os/python lang/ko-KR origin/localhost"
        }
    
    async def search_place(self, query: str, size: int = 1) -> Optional[Dict]:
        """
        장소명으로 검색하여 위경도 및 상세 정보 반환
        
        Args:
            query: 검색할 장소명 (예: "김포공항", "경복궁")
            size: 반환할 결과 수 (기본 1)
        
        Returns:
            {
                "name": "김포공항",
                "address": "서울 강서구 하늘길 112",
                "latitude": 37.5583889,
                "longitude": 126.7911389,
                "region": "서울",  # 시/도
                "district": "강서구"  # 구/군
            }
        """
        if not self.api_key:
            logger.warning("KAKAO_REST_API_KEY not configured, skipping place search")
            return None
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    KAKAO_LOCAL_API_URL,
                    headers=self.headers,
                    params={
                        "query": query,
                        "size": size
                    },
                    timeout=5.0
                )
                response.raise_for_status()
                data = response.json()
                
                if not data.get("documents"):
                    logger.info(f"카카오 API: '{query}' 검색 결과 없음")
                    return None
                
                place = data["documents"][0]
                
                # 주소에서 시/도, 구/군 추출
                address = place.get("address_name", "")
                road_address = place.get("road_address_name", "")
                
                region, district = self._extract_region_district(address or road_address)
                
                result = {
                    "name": place.get("place_name", query),
                    "address": road_address or address,
                    "latitude": float(place.get("y", 0)),
                    "longitude": float(place.get("x", 0)),
                    "region": region,
                    "district": district,
                    "category": place.get("category_group_name", "")
                }
                
                logger.info(f"Kakao API: '{query}' → {result['region']} {result['district']} ({result['latitude']}, {result['longitude']})")
                return result
                
        except httpx.TimeoutException:
            logger.error(f"Kakao API timeout: {query}")
            return None
        except Exception as e:
            logger.error(f"Kakao API error: {e}")
            return None
    
    def _extract_region_district(self, address: str) -> Tuple[str, str]:
        """
        주소에서 시/도와 구/군 추출
        
        예: "서울 강서구 하늘길 112" → ("서울", "강서구")
        예: "인천광역시 중구 공항로" → ("인천", "중구")
        """
        if not address:
            return ("", "")
        
        parts = address.split()
        if len(parts) < 2:
            return (parts[0] if parts else "", "")
        
        # 첫 번째 부분: 시/도 (광역시/특별시 접미사 제거)
        region = parts[0]
        for suffix in ["특별시", "광역시", "특별자치시", "특별자치도"]:
            region = region.replace(suffix, "")
        
        # 두 번째 부분: 구/군/시
        district = parts[1]
        
        return (region, district)
    
    async def search_nearby_places(
        self, 
        query: str, 
        latitude: float, 
        longitude: float, 
        radius: int = 2000,
        size: int = 15
    ) -> List[Dict]:
        """
        특정 좌표 주변 장소 검색
        
        Args:
            query: 검색 키워드 (예: "카페", "맛집")
            latitude: 기준 위도
            longitude: 기준 경도
            radius: 검색 반경 (미터, 기본 2km)
            size: 반환할 결과 수
        
        Returns:
            장소 리스트
        """
        if not self.api_key:
            logger.warning("KAKAO_REST_API_KEY not configured")
            return []
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    KAKAO_LOCAL_API_URL,
                    headers=self.headers,
                    params={
                        "query": query,
                        "x": longitude,
                        "y": latitude,
                        "radius": radius,
                        "size": size,
                        "sort": "distance"  # 거리순 정렬
                    },
                    timeout=5.0
                )
                response.raise_for_status()
                data = response.json()
                
                results = []
                for place in data.get("documents", []):
                    results.append({
                        "name": place.get("place_name"),
                        "address": place.get("road_address_name") or place.get("address_name"),
                        "latitude": float(place.get("y", 0)),
                        "longitude": float(place.get("x", 0)),
                        "distance": int(place.get("distance", 0)),
                        "category": place.get("category_group_name", "")
                    })
                
                logger.info(f"Kakao nearby search: '{query}' at ({latitude}, {longitude}) → {len(results)} results")
                return results
                
        except Exception as e:
            logger.error(f"Kakao nearby search error: {e}")
            return []


# 싱글톤 인스턴스
kakao_service = KakaoLocalService()

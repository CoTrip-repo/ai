from typing import List
import logging

logger = logging.getLogger(__name__)


def _filter_by_intent_category(results: List, intent: dict, regions_data: List[dict]) -> List:
    """
    사용자 의도와 맞지 않는 카테고리 필터링
    
    예: "카페" 검색 시 쇼핑/숙박 제외
    예: "맛집" 검색 시 쇼핑/숙박 제외
    
    Args:
        results: 검색 결과 리스트
        intent: LLM 분석 결과
        regions_data: 지역별 키워드 정보
        
    Returns:
        필터링된 결과 (빈 리스트면 필터링 안함)
    """
    # 모든 키워드 수집
    all_keywords = []
    for region in regions_data:
        keywords = region.get("keywords", [])
        for kw in keywords:
            if isinstance(kw, str):
                all_keywords.append(kw.lower())
    
    # intent_summary에서도 키워드 추출
    intent_summary = intent.get("intent_summary", "").lower()
    all_keywords.append(intent_summary)
    
    keywords_text = " ".join(all_keywords)
    
    # 카테고리 의도 감지
    cafe_keywords = ["카페", "cafe", "커피", "coffee", "디저트", "브런치"]
    restaurant_keywords = ["맛집", "음식점", "식당", "레스토랑", "restaurant"]
    
    wants_cafe = any(kw in keywords_text for kw in cafe_keywords)
    wants_restaurant = any(kw in keywords_text for kw in restaurant_keywords)
    
    # 특정 카테고리를 원하는 경우에만 필터링
    if wants_cafe or wants_restaurant:
        # 쇼핑, 숙박, 레포츠, 문화시설만 제외 (나머지는 모두 허용)
        # 관광지, 축제공연행사, 여행코스 등은 모두 포함 가능
        exclude_categories = {"쇼핑", "숙박", "레포츠", "문화시설"}
        
        filtered = [
            r for r in results 
            if r.category not in exclude_categories
        ]
        
        if filtered:
            logger.info(f"Category filtering: {len(results)} → {len(filtered)} (cafe/restaurant only)")
            return filtered
        else:
            logger.warning(f"No cafe/restaurant results (0 out of {len(results)} total)")
            return []  # 빈 결과 반환
    
    # 특정 카테고리 의도가 없으면 필터링 안함
    return results



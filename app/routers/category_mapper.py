def _map_category_intents(intent: dict, categories: list) -> dict:
    """
    카테고리별 의도 매핑
    
    Args:
        intent: 분석된 의도
        categories: 카테고리 리스트
        
    Returns:
        {category: intent_description}
    """
    mapping = {}
    
    primary = intent.get("primary_intent", "")
    secondary = intent.get("secondary_intents", [])
    time_based = intent.get("time_based_intents", {})
    
    for category in categories:
        # 카테고리별 의도 추론
        if category == "관광지":
            mapping[category] = primary or "관광지 탐방"
        
        elif category == "문화시설":
            mapping[category] = "문화시설 방문"
            for sec in secondary:
                if "박물관" in sec or "미술관" in sec or "문화" in sec:
                    mapping[category] = sec
                    break
        
        elif category == "축제공연행사":
            mapping[category] = "축제/공연 관람"
        
        elif category == "여행코스":
            mapping[category] = "추천 코스"
        
        elif category == "레포츠":
            mapping[category] = "레포츠 활동"
        
        elif category == "숙박":
            mapping[category] = "숙박 시설"
        
        elif category == "쇼핑":
            mapping[category] = "쇼핑"
            for sec in secondary:
                if "쇼핑" in sec or "시장" in sec:
                    mapping[category] = sec
                    break
        
        else:
            mapping[category] = f"{category} 추천"
    
    return mapping

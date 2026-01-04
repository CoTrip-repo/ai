"""
도보 시간 계산 유틸리티
"""

def calculate_walking_time(distance_km: float) -> str:
    """
    거리를 도보 시간으로 변환
    
    Args:
        distance_km: 거리 (km)
        
    Returns:
        도보 시간 문자열 (예: "도보 15분")
        
    기준:
        - 평균 도보 속도: 4km/h
        - 5분 미만: "도보 5분 이내"
        - 1시간 이상: "도보 X시간 Y분"
    """
    WALKING_SPEED_KMH = 4.0
    
    time_hours = distance_km / WALKING_SPEED_KMH
    time_minutes = int(time_hours * 60)
    
    if time_minutes < 5:
        return "도보 5분 이내"
    elif time_minutes < 60:
        return f"도보 {time_minutes}분"
    else:
        hours = time_minutes // 60
        minutes = time_minutes % 60
        if minutes == 0:
            return f"도보 {hours}시간"
        else:
            return f"도보 {hours}시간 {minutes}분"


def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    두 지점 간 거리 계산 (Haversine 공식)
    
    Args:
        lat1, lon1: 첫 번째 지점의 위도, 경도
        lat2, lon2: 두 번째 지점의 위도, 경도
        
    Returns:
        거리 (km)
    """
    import math
    
    # 지구 반지름 (km)
    R = 6371
    
    # 라디안 변환
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    
    # Haversine 공식
    a = (math.sin(delta_lat / 2) ** 2 +
         math.cos(lat1_rad) * math.cos(lat2_rad) *
         math.sin(delta_lon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    
    distance = R * c
    return round(distance, 2)


# 사용 예시
if __name__ == "__main__":
    # 경복궁 → 북촌 한옥마을
    gyeongbokgung = (37.579617, 126.977041)
    bukchon = (37.582264, 126.985561)
    
    distance = calculate_distance(*gyeongbokgung, *bukchon)
    walking_time = calculate_walking_time(distance)
    
    print(f"거리: {distance}km")
    print(f"시간: {walking_time}")
    # 출력: 거리: 0.79km
    #      시간: 도보 12분

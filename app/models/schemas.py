from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Union
from datetime import datetime

# ============================================
# Spring Boot ChatController 응답 모델
# ============================================

class ChatHistoryItem(BaseModel):
    """Spring Boot ChatHistoryDto와 정확히 일치"""
    id: str
    userId: int
    sender: str
    type: Union[str, dict]  # enum 객체 {'name': 'TALK'} 또는 문자열 'TALK' 모두 허용
    content: Optional[str] = None
    timestamp: datetime
    
    @field_validator('type', mode='before')
    @classmethod
    def parse_type(cls, v):
        """
        Spring Boot enum 객체를 문자열로 변환
        입력: {'name': 'TALK'} 또는 'TALK'
        출력: 'TALK'
        """
        if isinstance(v, dict) and 'name' in v:
            return v['name']
        return v
    
    @field_validator('timestamp', mode='before')
    @classmethod
    def parse_timestamp(cls, v):
        """
        Spring Boot LocalDateTime 배열을 datetime으로 변환
        입력: [2025, 12, 20, 17, 34, 50, 405000000] (7개) 또는 [2025, 12, 20, 17, 34, 50] (6개)
        출력: datetime(2025, 12, 20, 17, 34, 50, 405000)
        """
        if isinstance(v, list):
            if len(v) == 7:
                # [year, month, day, hour, minute, second, nanosecond]
                year, month, day, hour, minute, second, nano = v
                # 나노초를 마이크로초로 변환
                microsecond = nano // 1000
                return datetime(year, month, day, hour, minute, second, microsecond)
            elif len(v) == 6:
                # [year, month, day, hour, minute, second] - 나노초 없음
                year, month, day, hour, minute, second = v
                return datetime(year, month, day, hour, minute, second, 0)
            else:
                raise ValueError(f"Invalid timestamp array length: {len(v)}, expected 6 or 7")
        elif isinstance(v, str):
            # ISO 문자열인 경우
            return datetime.fromisoformat(v.replace('Z', '+00:00'))
        elif isinstance(v, datetime):
            # 이미 datetime인 경우
            return v
        else:
            raise ValueError(f"Invalid timestamp format: {v}")


class ChatCursor(BaseModel):
    """Spring Boot 페이징 커서"""
    cursorId: Optional[str] = None
    cursorTimestamp: Optional[datetime] = None


class SpringBootChatResponse(BaseModel):
    """Spring Boot /api/v1/plans/{planId}/chat 응답"""
    content: List[ChatHistoryItem]
    cursor: Optional[ChatCursor] = None
    hasNext: bool
    size: int


# AI 서버 요청/응답 모델

class AnalyzeChatRequest(BaseModel):
    """AI 분석 요청 (Spring Boot에서 채팅 데이터 포함)"""
    plan_id: int = Field(..., description="Plan ID")
    chat_history: List[ChatHistoryItem] = Field(..., description="Spring Boot에서 전달받은 채팅 데이터")
    max_results: int = Field(default=15, ge=1, le=50, description="최대 추천 개수")
    
    class Config:
        json_schema_extra = {
            "example": {
                "plan_id": 1,
                "chat_history": [],
                "max_results": 15
            }
        }


class AttractionResult(BaseModel):
    """추천 결과 (개별 attraction)"""
    attraction_id: int
    name: str
    address: str
    category: str
    latitude: float
    longitude: float
    image_url: Optional[str] = None
    relevance_score: float = Field(..., ge=0.0, le=1.0, description="관련도 점수")
    match_reason: str = Field(..., description="추천 이유")
    
    # 거리 정보 (하이브리드 검색)
    distance_km: Optional[float] = Field(None, description="거리 (km)")
    walking_time: Optional[str] = Field(None, description="도보 시간")


class CategoryGroup(BaseModel):
    """카테고리별 그룹"""
    category: str = Field(..., description="카테고리명 (관광지, 맛집, 카페 등)")
    intent: str = Field(..., description="이 카테고리의 의도 (예: 경복궁 관광, 근처 맛집)")
    attractions: List[AttractionResult] = Field(..., description="해당 카테고리의 추천 리스트")
    count: int = Field(..., description="추천 개수")


class AnalyzeChatResponse(BaseModel):
    """AI 분석 응답 (카테고리별 그룹핑)"""
    plan_id: int
    chat_message_count: int = Field(..., description="분석한 채팅 메시지 수")
    intent_summary: str = Field(..., description="전체 의도 요약")
    search_keywords: List[str] = Field(..., description="추출된 검색 키워드")
    regions: List[str] = Field(default=[], description="추출된 지역 목록")
    
    # 카테고리별 그룹 (새로 추가)
    category_groups: List[CategoryGroup] = Field(..., description="카테고리별 추천 그룹")
    
    # 전체 리스트 (하위 호환성)
    suggested_attractions: List[AttractionResult] = Field(..., description="전체 추천 리스트")
    total_count: int


class HealthResponse(BaseModel):
    """헬스 체크 응답"""
    status: str
    service: str
    vector_db_loaded: bool

from langchain_openai import ChatOpenAI
from app.config import settings
from app.models.schemas import ChatHistoryItem
from typing import List
import json
import logging

logger = logging.getLogger(__name__)

class ChatAnalyzer:
    """채팅 내용 분석 서비스"""
    
    def __init__(self):
        self.llm = ChatOpenAI(
            model=settings.LLM_MODEL,
            temperature=settings.LLM_TEMPERATURE,
            openai_api_key=settings.GMS_API_KEY,
            openai_api_base=settings.GMS_BASE_URL
        )
    
    def analyze_chat_messages(self, messages: List[ChatHistoryItem]) -> dict:
        """채팅 메시지에서 여행 의도 추출 (역순 정렬로 최신 우선)"""
        
        # 채팅 메시지를 역순으로 변환 (최신 메시지가 먼저)
        chat_text = self._format_chat_messages_reversed(messages)
        
        if not chat_text.strip():
            logger.warning("No chat messages to analyze")
            return {
                "intent_summary": "채팅 내용 없음",
                "regions": []
            }
        
        prompt = f"""당신은 **여행 의도 분석기**입니다. 추천은 하지 마세요.
채팅에서 확정된 여행 계획만 추출하여 JSON으로 출력하세요.

## 채팅 (최신→과거)
{chat_text}

## 출력 형식
{{
  "intent_summary": "확정된 계획 1~2문장 요약",
  "landmark": "근처 검색 기준점 (없으면 null)",
  "regions": [
    {{
      "name": "시/도명",
      "keywords": ["검색어1", "검색어2"]
    }}
  ]
}}

────────────────
중요 규칙
────────────────
1. **맨 위(최신) 메시지가 가장 중요**
   - 최신 메시지에서 바뀐 계획이 있다면 과거 내용은 무시

2. **취소·부정 표현은 제외 (매우 중요)**
   - "아니다", "아니 XX가지말고", "취소", "다음에", "ㄴㄴ" 등은 취소 표현
   - 취소된 지역/계획은 regions에서 **완전히 제외**
   - 예시:
     * "제주도 가자" → "아니다 제주도가지말고 울산 가자" = **제주도 제외, 울산만 포함**
     * "포항 가자" → "아니다 포항 가지말고 부산 해운대" = **포항 제외, 부산만 포함**

3. **intent_summary 작성 규칙**
   - 이미 확정된 일정만 요약
   - 추측, 가능성, 가정 표현 금지
   - 장소 + 목적 중심으로 간결하게 작성

4. **regions 규칙**
   - 실제 방문이 확정된 지역만 포함
   - **지역명은 반드시 시/도 단위로 추출** (예: 서울, 부산, 제주도)
   - 특정 장소명(경복궁, 해운대 등)이 나와도 해당 장소가 속한 시/도를 지역명으로 사용
     예: "경복궁" → regions에 "서울" 추가
     예: "해운대" → regions에 "부산" 추가
   - 여러 지역이면 모두 배열에 포함
   - 불확실한 지역은 제외
   
   4-1. **지역 전환 규칙**
   - 채팅 중 새로운 지역명이 명시적으로 등장하면,
     이전 지역과 다른 여행 구간으로 판단한다.
   - 이후 등장하는 지시어(거기, 그쪽, 근처 등)는
     가장 최근에 언급된 지역을 기준으로 해석한다.
    - 이전 지역이 취소되지 않았더라도,
    새 지역은 regions에 함께 포함한다.

5. **keywords 규칙 (매우 중요)**
   - 검색 가능한 구체적인 키워드만 포함
   - 사용자가 찾고자 하는 것을 키워드로 생성
     예: 관광지, 맛집, 카페, 숙소, 쇼핑, 체험 등

    예시:
   - "울산 간절곶 카페 가고 부산은 해운대 맛집"
     → regions: [
         {{
           "name": "울산",
           "keywords": ["울산 카페", "간절곶 카페"]
         }},
         {{
           "name": "부산",
           "keywords": ["부산 맛집", "해운대 맛집"]
         }}
       ]

6. **landmark 규칙 (공간 검색용)**
   - 사용자가 특정 장소 "근처/주변"을 원할 때 해당 장소를 추출
   - 역, 공항, 관광지, 랜드마크 등 좌표를 찾을 수 있는 장소명
   - 없으면 null
   
   예시:
   - "강남역 근처 맛집" → landmark: "강남역"
   - "김포공항 주변 카페" → landmark: "김포공항"
   - "해운대 가까운 숙소" → landmark: "해운대"
   - "서울 여행" → landmark: null (특정 장소 없음)

────────────────
출력 예시
────────────────
{{
  "intent_summary": "서울 경복궁 근처 카페를 찾는 여행",
  "landmark": "경복궁",
  "regions": [
    {{
      "name": "서울",
      "keywords": ["종로구 카페", "서울 카페"]
    }}
  ]
}}

JSON만 출력하세요."""
        
        try:
            response = self.llm.invoke(prompt)
            result = json.loads(response.content)
            logger.info(f"Intent analyzed: {result['intent_summary']}")
            logger.info(f"Keywords: {result.get('keywords', [])[:5]}...")  # 처음 5개만 로그
            return result
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response: {e}")
            return {
                "intent_summary": "여행 계획",
                "regions": []
            }
    
    def _format_chat_messages_reversed(self, messages: List[ChatHistoryItem]) -> str:
        """채팅 메시지를 역순으로 변환 (최신 메시지 먼저)"""
        formatted = []
        
        # SYSTEM 메시지 제외하고 역순으로
        chat_messages = [msg for msg in messages if msg.type != "SYSTEM"]
        
        for msg in reversed(chat_messages):
            formatted.append(f"{msg.sender}: {msg.content}")
        
        return "\n".join(formatted)
    
    def _extract_simple_keywords(self, text: str) -> List[str]:
        """간단한 키워드 추출 (Fallback)"""
        words = text.split()
        return words[:10]

# 싱글톤 인스턴스
chat_analyzer = ChatAnalyzer()

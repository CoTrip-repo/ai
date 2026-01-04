import httpx
from app.config import settings
from app.models.schemas import SpringBootChatResponse
from typing import Optional
import logging

logger = logging.getLogger(__name__)

class SpringBootClient:
    """Spring Boot API 클라이언트"""
    
    def __init__(self):
        self.base_url = settings.SPRING_BOOT_URL
        self.timeout = 30.0
    
    async def get_chat_history(
        self, 
        plan_id: int, 
        size: int = 500
    ) -> SpringBootChatResponse:
        """
        Spring Boot에서 채팅 기록 가져오기
        
        Args:
            plan_id: Plan ID
            size: 가져올 메시지 개수 (기본 500)
            
        Returns:
            SpringBootChatResponse
        """
        url = f"{self.base_url}/api/v1/plans/{plan_id}/chat"
        params = {"size": size}
        
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                
                data = response.json()
                logger.info(f"Fetched {len(data.get('content', []))} chat messages from plan {plan_id}")
                
                return SpringBootChatResponse(**data)
                
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching chat history: {e.response.status_code}")
            raise
        except httpx.RequestError as e:
            logger.error(f"Request error fetching chat history: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error fetching chat history: {e}")
            raise
    
    async def health_check(self) -> bool:
        """Spring Boot 서버 연결 확인"""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/actuator/health")
                return response.status_code == 200
        except:
            return False
    
    async def post(self, endpoint: str, **kwargs):
        """
        Spring Boot 서버에 POST 요청 (범용)
        카테고리 업데이트 콜백 등에 사용
        """
        url = f"{self.base_url}{endpoint}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, **kwargs)
                response.raise_for_status()
                return response.json() if response.text else None
        except httpx.HTTPStatusError as e:
            logger.error(f"Spring Boot POST failed: {e.response.status_code} - {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Spring Boot POST failed: {e}")
            raise
    
    async def put(self, endpoint: str, **kwargs):
        """
        Spring Boot 서버에 PUT 요청 (RESTful 업데이트)
        카테고리 분류 결과 업데이트 등에 사용
        """
        url = f"{self.base_url}{endpoint}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.put(url, **kwargs)
                response.raise_for_status()
                return response.json() if response.text else None
        except httpx.HTTPStatusError as e:
            logger.error(f"Spring Boot PUT failed: {e.response.status_code} - {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Spring Boot PUT failed: {e}")
            raise

# 싱글톤 인스턴스
spring_boot_client = SpringBootClient()

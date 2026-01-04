"""
API 보안 (API Key 인증)
"""
from fastapi import Security, HTTPException, status
from fastapi.security import APIKeyHeader
from app.config import settings
import logging

logger = logging.getLogger(__name__)

# API Key 헤더
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(api_key: str = Security(api_key_header)):
    """
    API Key 검증
    
    Args:
        api_key: 요청 헤더의 X-API-Key 값
        
    Raises:
        HTTPException: API Key가 없거나 잘못된 경우
    """
    logger.info(f"Received API Key: {api_key[:10] if api_key else 'None'}...")
    logger.info(f"Expected API Key: {settings.AI_API_KEY[:10]}...")
    
    if api_key is None:
        logger.error("API Key is missing!")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API Key is missing"
        )
    
    if api_key != settings.AI_API_KEY:
        logger.error(f"API Key mismatch! Received: {api_key[:10]}... Expected: {settings.AI_API_KEY[:10]}...")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid API Key"
        )
    
    logger.info("API Key verified successfully")
    return api_key

"""
임베딩 관리 API 라우터
"""

from fastapi import APIRouter, HTTPException, Depends, Path
from pydantic import BaseModel
from app.services.vector_service import vector_service
from app.security import verify_api_key
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


class EmbeddingResponse(BaseModel):
    """임베딩 생성 응답"""
    success: bool
    attraction_id: int
    message: str


@router.post("/{attraction_id}/embeddings", response_model=EmbeddingResponse)
async def create_embedding(
    attraction_id: int = Path(..., description="Attraction ID"),
    api_key: str = Depends(verify_api_key)
):
    """
    Attraction의 임베딩을 Vector DB에 생성
    Spring Boot에서 비동기로 호출
    """
    logger.info(f"Creating embedding for attraction: {attraction_id}")
    
    success = await vector_service.add_attraction(attraction_id)
    
    if success:
        return EmbeddingResponse(
            success=True,
            attraction_id=attraction_id,
            message="Embedding created successfully"
        )
    else:
        raise HTTPException(
            status_code=404,
            detail=f"Attraction {attraction_id} not found or invalid"
        )

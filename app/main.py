from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import chat, vector
from app.services.rag_service import rag_service
from app.services.db_service import test_connection
from app.models.schemas import HealthResponse
from app.config import settings
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# FastAPI 앱
app = FastAPI(
    title="CoTrip AI Server",
    description="RAG 기반 여행지 추천 API (Spring Boot 연동)",
    version="2.0.0"
)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 라우터 등록
app.include_router(chat.router, prefix="/api", tags=["recommendations"])
app.include_router(vector.router, prefix="/api/attractions", tags=["embeddings"])




@app.on_event("startup")
async def startup_event():
    """서버 시작 시 초기화"""
    logger.info("Starting CoTrip AI Server...")
    
    if test_connection():
        logger.info("MySQL connection OK")
    else:
        logger.error("MySQL connection failed")
    
    try:
        rag_service.init_vector_store()
        logger.info("Vector DB loaded")
    except Exception as e:
        logger.error(f"Vector DB load failed: {e}")
    
    logger.info("Server startup complete")


@app.get("/", response_model=HealthResponse)
async def health_check():
    """헬스 체크"""
    return HealthResponse(
        status="healthy",
        service="CoTrip AI Server v2.0",
        vector_db_loaded=rag_service.is_loaded()
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    """헬스 체크 (별칭)"""
    return await health_check()


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.AI_SERVER_PORT,
        reload=True,
        log_level="info"
    )

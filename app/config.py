from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    
    # SSAFY GMS API
    GMS_API_KEY: str
    GMS_BASE_URL: str = "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
    
    # 모델 설정
    LLM_MODEL: str = "gpt-5-mini"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    LLM_TEMPERATURE: float = 1.0  
    
    # API 보안
    AI_API_KEY: str
    
    # 카카오 API (장소 검색용)
    KAKAO_REST_API_KEY: str = ""
    
    # Vector DB
    CHROMA_PERSIST_DIR: str = "./data/chroma_db"
    COLLECTION_NAME: str = "attractions"
    
    # MySQL (Spring Boot DB 연결)
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str
    MYSQL_DATABASE: str = "cotrip"
    
    # Server
    AI_SERVER_PORT: int = 8001
    SPRING_BOOT_URL: str = "http://localhost:8080"  # Spring Boot 서버 URL
    ALLOWED_ORIGINS: str = "http://localhost:8001"  # Swagger UI용
    
    class Config:
        env_file = ".env"

settings = Settings()

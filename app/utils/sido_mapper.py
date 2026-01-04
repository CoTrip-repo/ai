from sqlalchemy import create_engine, text
from app.config import settings
import logging

logger = logging.getLogger(__name__)

DATABASE_URL = f"mysql+pymysql://{settings.MYSQL_USER}:{settings.MYSQL_PASSWORD}@{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/{settings.MYSQL_DATABASE}?charset=utf8mb4"
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

def get_sido_name(region_input: str):
    """사용자 입력 지역명을 DB의 sido_name으로 변환"""
    if not region_input:
        return None
    
    # 전처리: "울산광역시" → "울산", "경상남도" → "경상남도" (그대로)
    cleaned_input = region_input.replace("광역시", "").replace("특별시", "")
    
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT sido_name
                FROM sidos
                WHERE sido_code LIKE :pattern
                   OR sido_name LIKE :pattern
                LIMIT 1
            """)
            
            # 먼저 전처리된 값으로 검색
            pattern = f"%{cleaned_input}%"
            result = conn.execute(query, {"pattern": pattern})
            row = result.fetchone()
            
            if row:
                sido_name = row[0]
                logger.info(f"Mapped '{region_input}' → '{sido_name}'")
                return sido_name
            else:
                logger.warning(f"No sido mapping found for '{region_input}'")
                return None
                
    except Exception as e:
        logger.error(f"Failed to get sido_name: {e}")
        return None

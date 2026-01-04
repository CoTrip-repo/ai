from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import Chroma
from app.config import settings
from typing import List, Dict, Tuple, Any
import logging

logger = logging.getLogger(__name__)

class RAGService:
    """RAG (Retrieval-Augmented Generation) 검색 서비스 (SSAFY GMS 사용)"""
    
    def __init__(self):
        self.embeddings = OpenAIEmbeddings(
            model=settings.EMBEDDING_MODEL,
            openai_api_key=settings.GMS_API_KEY,
            openai_api_base=settings.GMS_BASE_URL
        )
        self.vector_store = None
    
    def init_vector_store(self):
        """벡터 스토어 초기화 (서버 시작 시 1회 실행)"""
        try:
            self.vector_store = Chroma(
                collection_name=settings.COLLECTION_NAME,
                embedding_function=self.embeddings,
                persist_directory=settings.CHROMA_PERSIST_DIR
            )
            logger.info(f"Vector store loaded from {settings.CHROMA_PERSIST_DIR}")
        except Exception as e:
            logger.error(f"Failed to load vector store: {e}")
            raise
    
    def search(
        self, 
        query: str, 
        k: int = 20,
        filter_dict: Dict[str, Any] = None
    ) -> List[Tuple[Any, float]]:
        """
        벡터 유사도 검색
        
        Args:
            query: 검색 쿼리 (자연어)
            k: 반환할 최대 개수
            filter_dict: 필터 조건 (예: {"category": "관광지"})
        
        Returns:
            [(Document, score), ...] 리스트
            - Document: 메타데이터 포함 (attraction_id, name, category 등)
            - score: 거리 점수 (낮을수록 유사)
        """
        if not self.vector_store:
            raise RuntimeError("Vector store not initialized. Call init_vector_store() first.")
        
        try:
            # [FIX] ChromaDB는 다중 키 필터를 위해 $and 구문 필요
            # {"sido": "서울", "gugun": "종로구"} → {"$and": [{"sido": "서울"}, {"gugun": "종로구"}]}
            chroma_filter = None
            if filter_dict:
                if len(filter_dict) > 1:
                    # 다중 키: $and 형식으로 변환
                    chroma_filter = {"$and": [{k: v} for k, v in filter_dict.items()]}
                    logger.info(f"Multi-key filter converted to $and: {chroma_filter}")
                else:
                    # 단일 키: 그대로 사용
                    chroma_filter = filter_dict
            
            results = self.vector_store.similarity_search_with_score(
                query=query,
                k=k,
                filter=chroma_filter
            )
            logger.info(f"RAG search: query='{query[:50]}...', filter={chroma_filter}, results={len(results)}")
            return results
        except Exception as e:
            logger.error(f"RAG search failed: {e}")
            return []
    
    def is_loaded(self) -> bool:
        """벡터 스토어 로드 여부 확인"""
        return self.vector_store is not None
    
    def add_documents(self, documents: List[str], metadatas: List[Dict[str, Any]]):
        """
        Vector DB에 새로운 문서 추가 (실시간 임베딩)
        
        Args:
            documents: 임베딩할 텍스트 리스트
            metadatas: 메타데이터 리스트
        """
        if not self.vector_store:
            raise RuntimeError("Vector store not initialized. Call init_vector_store() first.")
        
        try:
            self.vector_store.add_texts(
                texts=documents,
                metadatas=metadatas
            )
            logger.info(f"Added {len(documents)} documents to Vector DB")
        except Exception as e:
            logger.error(f"Failed to add documents: {e}")
            raise

    def search_by_ids(
        self, 
        query: str, 
        attraction_ids: List[int],
        k: int = 50
    ) -> List[Tuple[Any, float]]:
        """
        특정 attraction_id 목록 내에서만 의미 검색 수행
        
        Args:
            query: 검색 쿼리 (자연어)
            attraction_ids: 검색 대상 attraction_id 리스트
            k: 반환할 최대 개수
        
        Returns:
            [(Document, score), ...] 리스트
        """
        if not self.vector_store:
            raise RuntimeError("Vector store not initialized")
        
        if not attraction_ids:
            return []
        
        try:
            # ChromaDB where 필터: attraction_id IN [...]
            # ChromaDB는 $in 연산자 지원
            chroma_filter = {"attraction_id": {"$in": attraction_ids}}
            
            results = self.vector_store.similarity_search_with_score(
                query=query,
                k=k,
                filter=chroma_filter
            )
            logger.info(f"RAG search_by_ids: query='{query[:30]}...', ids={len(attraction_ids)}, results={len(results)}")
            return results
        except Exception as e:
            logger.error(f"RAG search_by_ids failed: {e}")
            return []

# 싱글톤 인스턴스
rag_service = RAGService()


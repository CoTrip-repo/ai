from fastapi import APIRouter, HTTPException, Depends
from app.models.schemas import (
    AnalyzeChatRequest,
    AnalyzeChatResponse,
    AttractionResult,
    CategoryGroup
)
from app.services.chat_analyzer import chat_analyzer
from app.services.rag_service import rag_service
from app.services.db_service import get_attractions_by_ids, search_nearby_with_spatial_index
from app.services.kakao_service import kakao_service
from app.routers.category_mapper import _map_category_intents
from app.routers.chat_filters import _filter_by_intent_category
from app.utils.sido_mapper import get_sido_name
from app.security import verify_api_key
from app.config import settings
import logging
import json

logger = logging.getLogger(__name__)
router = APIRouter()

def _get_region_filter(region: str) -> dict:
    """지역명을 DB 필터로 변환 (DB sidos 테이블 사용)"""
    sido_name = get_sido_name(region)
    
    if sido_name:
        return {"sido": sido_name}
    return None

@router.post("/recommendations", response_model=AnalyzeChatResponse)
async def create_recommendations(
    request: AnalyzeChatRequest,
    api_key: str = Depends(verify_api_key)
):
    """
    채팅 기록을 분석하여 여행 추천 제공
    
    Args:
        request: 채팅 분석 요청 (plan_id, chat_history, max_results)
        
    Returns:
        AnalyzeChatResponse: 분석 결과 및 추천 여행지
    """
    # max_results 기본값 20으로 설정
    if not request.max_results or request.max_results < 1:
        request.max_results = 20
    
    logger.info(f"Request received - plan_id: {request.plan_id}, max_results: {request.max_results}")
    logger.info(f"Chat history count: {len(request.chat_history)}")
    if request.chat_history:
        logger.info(f"First chat item: {request.chat_history[0]}")
    
    try:
        # 1. Spring Boot에서 전달받은 채팅 데이터 사용
        chat_messages = request.chat_history
        
        if not chat_messages:
            logger.warning(f"No chat messages provided for plan {request.plan_id}")
            return AnalyzeChatResponse(
                plan_id=request.plan_id,
                chat_message_count=0,
                intent_summary="채팅 내용 없음",
                search_keywords=[],
                category_groups=[],
                suggested_attractions=[],
                total_count=0
            )
        
        # 2. 채팅 의도 분석
        logger.info(f"Analyzing {len(chat_messages)} chat messages from Spring Boot")
        intent = chat_analyzer.analyze_chat_messages(chat_messages)
        
        # 3. 지역별 결과 저장
        all_results_by_region = {}
        regions_data = intent.get("regions", [])
        
        # [FIX] regions_data가 비어있어도 intent의 regions 리스트 확인
        if not regions_data:
            # LLM이 구 형식으로 반환했을 가능성 확인
            legacy_regions = intent.get("regions", [])
            if isinstance(legacy_regions, list) and legacy_regions and isinstance(legacy_regions[0], str):
                # ["서울", "부산"] 형식
                logger.info(f"⚠️ Legacy regions format detected: {legacy_regions}")
                regions_data = [{"name": r, "keywords": [intent.get("intent_summary", "")]} for r in legacy_regions]
        
        logger.info(f"Regions to search: {[r.get('name') for r in regions_data] if regions_data else 'None'}")
        
        if not regions_data:
            # Fallback: 지역 정보 없으면 요약문으로 전체 검색
            search_query = intent["intent_summary"]
            logger.warning(f"No regions specified, using summary for 전체 search: {search_query}")
            results = rag_service.search(
                query=search_query,
                k=request.max_results * 3,
                filter_dict=None
            )
            all_results_by_region["전체"] = results
        else:
            # 지역별로 검색 (각 지역의 keywords 사용)
            for region_obj in regions_data:
                region_name = region_obj.get("name")
                region_keywords = region_obj.get("keywords", [])
                
                if not region_name:
                    continue
                
                # 키워드 추출 (dict 또는 string 형식 모두 지원)
                keywords = []
                for kw in region_keywords:
                    if isinstance(kw, dict):
                        keywords.append(kw.get("value", ""))
                    else:
                        keywords.append(kw)

                # 해당 지역의 키워드로 검색 쿼리 생성
                search_query = " ".join(keywords)
                
                if not search_query.strip():
                    # 키워드 없으면 요약문 사용
                    search_query = intent["intent_summary"]
                    logger.info(f"No keywords for {region_name}, using summary")
                
                # 공간 검색 (landmark 기반)
                spatial_results = None
                center_point = None
                
                landmark = intent.get("landmark")
                
                if landmark:
                    logger.info(f"Spatial search activated: landmark='{landmark}'")
                    
                    kakao_result = await kakao_service.search_place(landmark)
                    if kakao_result:
                        center_point = {
                            "lat": kakao_result["latitude"],
                            "lon": kakao_result["longitude"],
                            "name": kakao_result["name"],
                            "district": kakao_result.get("district", "")
                        }
                        logger.info(f"Kakao API: {landmark} → {kakao_result['district']} ({center_point['lat']}, {center_point['lon']})")
                    
                    if center_point:
                        logger.info(f"Spatial index search: center=({center_point['lat']}, {center_point['lon']})")
                        try:
                            nearby_attractions, nearby_ids = search_nearby_with_spatial_index(
                                latitude=center_point["lat"],
                                longitude=center_point["lon"],
                                radius_km=5.0,
                                keyword=None,
                                limit=200
                            )
                            
                            if nearby_ids:
                                logger.info(f"Spatial index results: {len(nearby_ids)} items (radius 5km)")
                                nearby_id_set = set(nearby_ids)
                                
                                distance_map = {
                                    attr["attraction_id"]: attr.get("distance_km", 7.0) 
                                    for attr in nearby_attractions
                                }
                                
                                search_term = search_query if search_query else ""
                                region_keywords = ['서울', '부산', '인천', '대구', '대전', '광주', '울산', '세종', 
                                                   '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주',
                                                   '강서구', '종로구', '중구', '강남구', '해운대구', '동구', '서구', '남구', '북구',
                                                   '근처', '주변', '가까운', '추천', '해줘', '가자']
                                
                                if landmark:
                                    region_keywords.append(landmark)
                                    region_keywords.append(landmark.replace('역', ''))
                                
                                clean_terms = []
                                for term in search_term.split():
                                    if term not in region_keywords and len(term) > 1:
                                        clean_terms.append(term)
                                
                                final_search_term = " ".join(clean_terms) if clean_terms else "관광지"
                                logger.info(f"Vector DB semantic search: '{final_search_term}', ids={len(nearby_ids)}")
                                semantic_results = rag_service.search_by_ids(
                                    query=final_search_term,
                                    attraction_ids=nearby_ids,
                                    k=50
                                )
                                
                                # 결과에 거리 정보 추가 및 점수 조정
                                spatial_results = []
                                for doc, score in semantic_results:
                                    attraction_id = doc.metadata.get("attraction_id")
                                    if attraction_id:
                                        distance_km = distance_map.get(attraction_id, 5.0)
                                        doc.metadata["distance_km"] = distance_km
                                        adjusted_score = score * (1 + distance_km / 10.0)
                                        spatial_results.append((doc, adjusted_score))
                                
                                spatial_results.sort(key=lambda x: x[1])
                                logger.info(f"Spatial->Semantic search: {len(spatial_results)} matched from {len(nearby_ids)}")
                            else:
                                logger.warning("No spatial index results")
                                
                        except Exception as e:
                            logger.error(f"Spatial index search failed: {e}")
                            region_filter = _get_region_filter(region_name)
                            raw_results = rag_service.search(
                                query=search_query,
                                k=50,
                                filter_dict=region_filter
                            )
                            if raw_results:
                                spatial_results = raw_results
                                logger.info(f"Fallback: {len(raw_results)} results")
                
                if spatial_results:
                    all_results_by_region[region_name] = spatial_results
                else:
                    region_filter = _get_region_filter(region_name)
                    
                    # DB에서 모든 구/군 목록 가져오기
                    from app.services.db_service import get_all_gugun_names
                    gugun_keywords = get_all_gugun_names()
                    
                    detected_gugun = None
                    for gugun in gugun_keywords:
                        if gugun in search_query:
                            detected_gugun = gugun
                            break
                    
                    if detected_gugun and region_filter:
                        region_filter['gugun'] = detected_gugun
                        logger.info(f"District filter applied: {detected_gugun}")
                    
                    if region_filter:
                        logger.info(f"Searching {region_name} with keywords: {search_query}, filter: {region_filter}")
                        results = rag_service.search(
                            query=search_query,
                            k=30,
                            filter_dict=region_filter
                        )
                        all_results_by_region[region_name] = results
                    else:
                        logger.warning(f"Region '{region_name}' not found, using summary search")
                        results = rag_service.search(query=search_query, k=request.max_results * 5)
                        all_results_by_region[region_name] = results
        
        logger.info(f"Search results by region:")
        for region, results in all_results_by_region.items():
            logger.info(f"  - {region}: {len(results)} results")
        
        all_results = []
        num_regions = len(all_results_by_region)
        if num_regions > 0:
            per_region = request.max_results // num_regions
            remainder = request.max_results % num_regions
            
            logger.info(f"Selecting {per_region} results per region (total {num_regions} regions)")
            
            for idx, (region, results) in enumerate(all_results_by_region.items()):
                # 첫 번째 지역에 나머지 할당
                count = per_region + (remainder if idx == 0 else 0)
                selected = results[:count]
                all_results.extend(selected)
                logger.info(f"  - {region}: {len(selected)} results selected")
        
        logger.info(f"Total results after region balancing: {len(all_results)}")
        if len(all_results) > request.max_results:
            all_results = all_results[:request.max_results]
            logger.info(f"Results trimmed: → {len(all_results)}")

        
        if not all_results:
            logger.warning("No RAG results found")
            # 키워드 추출
            fallback_keywords = []
            for region_obj in regions_data:
                for kw in region_obj.get("keywords", []):
                    if isinstance(kw, dict):
                        fallback_keywords.append(kw.get("value", ""))
                    else:
                        fallback_keywords.append(kw)
            return AnalyzeChatResponse(
                plan_id=request.plan_id,
                chat_message_count=len(chat_messages),
                intent_summary=intent["intent_summary"],
                search_keywords=fallback_keywords,
                regions=[r.get("name") for r in regions_data if r.get("name")],
                category_groups=[],
                suggested_attractions=[],
                total_count=0
            )
        
        # 6. attraction_id 추출 (중복 제거)
        seen_ids = set()
        attraction_ids = []
        for doc, score in all_results:
            aid = doc.metadata.get("attraction_id")
            if aid and aid not in seen_ids:
                seen_ids.add(aid)
                attraction_ids.append(aid)
        
        # 7. MySQL에서 상세 정보 조회
        attractions = get_attractions_by_ids(attraction_ids)
        
        # 8. 결과 매칭 및 포맷팅 (하이브리드: 의미 + 거리)
        from app.utils.distance import calculate_distance, calculate_walking_time
        
        results = []
        attraction_map = {a["attraction_id"]: a for a in attractions if a}
        
        # 거리 기준점 파악 (채팅에서 언급된 주요 장소)
        reference_point = _extract_reference_point(intent, attraction_map)
        
        # 결과 매칭 (중복 제거)
        seen_result_ids = set()
        for doc, score in all_results:
            aid = doc.metadata.get("attraction_id")
            if aid and aid in attraction_map and aid not in seen_result_ids:
                seen_result_ids.add(aid)  # 중복 방지
                attraction = attraction_map[aid]
                relevance_score = round(max(0, min(1, 1 / (1 + score))), 3)
                
                results.append(AttractionResult(
                    attraction_id=attraction["attraction_id"],
                    name=attraction["name"],
                    address=attraction["address"],
                    category=attraction["category"],
                    latitude=attraction["latitude"],
                    longitude=attraction["longitude"],
                    image_url=attraction.get("image_url"),
                    relevance_score=round(relevance_score, 3),
                    match_reason="",
                    distance_km=None,
                    walking_time=None
                ))
        
        
        filtered_results = _filter_by_intent_category(results, intent, regions_data)
        if filtered_results:
            results = filtered_results
            logger.info(f"Category filtering applied: {len(results)} results")
        
        
        from collections import defaultdict
        results_by_region = defaultdict(list)
        for result in results:
            region = None
            for r in regions_data:
                region_name = r.get("name", "")
                if region_name and region_name in result.address:
                    region = region_name
                    break
            if not region:
                region = "기타"
            results_by_region[region].append(result)
        for region in results_by_region:
            results_by_region[region].sort(key=lambda x: x.relevance_score, reverse=True)
        balanced_results = []
        max_per_region = max(len(v) for v in results_by_region.values()) if results_by_region else 0
        for i in range(max_per_region):
            for region in sorted(results_by_region.keys()):
                if i < len(results_by_region[region]):
                    balanced_results.append(results_by_region[region][i])
        
        results = balanced_results
        if results:
            max_score = max(r.relevance_score for r in results)
            if max_score > 0:
                for result in results:
                    result.relevance_score = round((result.relevance_score / max_score), 3)
        
        from collections import defaultdict
        
        category_map = defaultdict(list)
        for result in results[:30]:
            category_map[result.category].append(result)
        
        category_intents = _map_category_intents(intent, category_map.keys())
        category_groups = []
        for category, attractions in category_map.items():
            category_groups.append(CategoryGroup(
                category=category,
                intent=category_intents.get(category, f"{category} 추천"),
                attractions=attractions,
                count=len(attractions)
            ))
        
        category_groups.sort(key=lambda x: x.count, reverse=True)
        
        logger.info(f"Returning {len(results[:request.max_results])} attractions in {len(category_groups)} categories")
        all_keywords = []
        for region_obj in regions_data:
            for kw in region_obj.get("keywords", []):
                if isinstance(kw, dict):
                    all_keywords.append(kw.get("value", ""))
                else:
                    all_keywords.append(kw)
        
        region_names = [r.get("name") for r in regions_data if r.get("name")]
        final_results = results[:request.max_results]
        
        return AnalyzeChatResponse(
            plan_id=request.plan_id,
            chat_message_count=len(chat_messages),
            intent_summary=intent["intent_summary"],
            search_keywords=all_keywords,
            regions=region_names,
            category_groups=category_groups,
            suggested_attractions=final_results,
            total_count=len(final_results)
        )
        
    except Exception as e:
        logger.error(f"Error in analyze_plan_chat: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"분석 중 오류 발생: {str(e)}")



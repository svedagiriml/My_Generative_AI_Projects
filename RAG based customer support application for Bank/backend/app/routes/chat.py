"""
routes/chat.py — /api/chat endpoint
"""
import logging
from fastapi import APIRouter, HTTPException

from app.models.schemas import ChatRequest, ChatResponse
from app.services.rag_chain import answer_question
from app.services.vector_store import collection_count

router = APIRouter(prefix="/api", tags=["Chat"])
logger = logging.getLogger(__name__)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Answer a customer question using the RAG pipeline.

    - Embeds the question
    - Retrieves relevant PDF chunks from ChromaDB
    - Generates a grounded answer via LLM
    - Returns the answer with source citations
    """
    if collection_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="Knowledge base is empty. Please ingest PDF documents first via POST /api/ingest.",
        )

    try:
        response = answer_question(
            question=request.question,
            top_k=request.top_k,
        )
        response.session_id = request.session_id
        return response

    except Exception as e:
        logger.exception("Error in RAG chain")
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")

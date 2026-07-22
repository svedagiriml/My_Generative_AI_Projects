"""
rag_chain.py — LangChain RAG pipeline with custom banking-domain prompt
"""
import logging
from typing import Tuple

from langchain.chains import RetrievalQA
from langchain.prompts import PromptTemplate
from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.services.vector_store import get_retriever, similarity_search_with_score
from app.models.schemas import ChatResponse, SourceChunk

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Banking-Domain System Prompt ───────────────────────────────────────────────

BANKING_PROMPT_TEMPLATE = """You are a knowledgeable and empathetic customer support assistant \
for a bank, specialising in retail loan products: home loans, personal loans, car loans, \
education loans, and loan against property.

Use ONLY the context provided below to answer the customer's question.
If the answer is not found in the context, say: \
"I don't have specific information on that in our knowledge base. \
Please contact our branch or call our helpline for assistance."

Do NOT fabricate interest rates, eligibility numbers, or policy details.
Always be concise, friendly, and professional.
If numerical data (e.g. interest rates, tenure) is in the context, quote it accurately.

──────────────────────────────────────────────
CONTEXT:
{context}
──────────────────────────────────────────────

Customer Question: {question}

Your Answer:"""

BANKING_PROMPT = PromptTemplate(
    template=BANKING_PROMPT_TEMPLATE,
    input_variables=["context", "question"],
)


# ── LLM ───────────────────────────────────────────────────────────────────────

def get_llm():
    return ChatOpenAI(
        model=settings.openai_model,
        openai_api_key=settings.openai_api_key,
        temperature=0.1,          # low temp → factual, consistent answers
        max_tokens=settings.max_tokens_response,
    )


# ── Main RAG function ─────────────────────────────────────────────────────────

def answer_question(question: str, top_k: int = None) -> ChatResponse:
    """
    Full RAG pipeline:
      1. Embed the question
      2. Retrieve top-k relevant chunks from ChromaDB
      3. Pass chunks + question to LLM with banking prompt
      4. Return structured ChatResponse
    """
    top_k = top_k or settings.top_k_retrieval

    # Step 1 & 2: Retrieve with scores
    logger.info(f"Retrieving top-{top_k} chunks for: {question!r}")
    results = similarity_search_with_score(question, k=top_k)

    if not results:
        return ChatResponse(
            answer="I couldn't find relevant information in our knowledge base. "
                   "Please contact our support team directly.",
            sources=[],
        )

    # Step 3: Build context string
    context_parts = []
    source_chunks = []

    for doc, score in results:
        context_parts.append(doc.page_content)
        source_chunks.append(
            SourceChunk(
                content=doc.page_content[:300] + "…" if len(doc.page_content) > 300 else doc.page_content,
                source=doc.metadata.get("source", "unknown"),
                page=doc.metadata.get("page"),
                score=round(float(score), 4),
            )
        )

    context = "\n\n---\n\n".join(context_parts)

    # Step 4: Generate answer
    llm = get_llm()
    prompt = BANKING_PROMPT.format(context=context, question=question)

    logger.info("Calling LLM …")
    response = llm.invoke(prompt)
    answer = response.content.strip()

    return ChatResponse(answer=answer, sources=source_chunks)


# ── Optional: LangChain RetrievalQA chain (alternative approach) ──────────────

def build_retrieval_qa_chain(top_k: int = None):
    """
    Returns a LangChain RetrievalQA chain.
    Use this if you want LangChain to manage context assembly.
    """
    retriever = get_retriever(k=top_k or settings.top_k_retrieval)
    llm = get_llm()

    chain = RetrievalQA.from_chain_type(
        llm=llm,
        chain_type="stuff",
        retriever=retriever,
        return_source_documents=True,
        chain_type_kwargs={"prompt": BANKING_PROMPT},
    )
    return chain

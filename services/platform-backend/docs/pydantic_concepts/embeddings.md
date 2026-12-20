# Pydantic AI — Embeddings & RAG

How to generate vector embeddings for semantic search and Retrieval-Augmented Generation.
Supports OpenAI, Google, Cohere, VoyageAI, Bedrock, and local models.

---

## Quick start

```python
from pydantic_ai import Embedder

embedder = Embedder('openai:text-embedding-3-small')

# Embed a search query
result = await embedder.embed_query('What is machine learning?')
print(len(result.embeddings[0]))  # → 1536

# Embed multiple documents
results = await embedder.embed_documents([
    'ML is a subset of AI.',
    'Deep learning uses neural networks.',
])
```

**Rule:** Use `embed_query()` for search queries. Use `embed_documents()` for content you're indexing. Some models optimize differently for each.

## Accessing results

```python
result = await embedder.embed_query('Hello world')

# By index
embedding = result.embeddings[0]
embedding = result[0]            # same

# By original text
embedding = result['Hello world']

# Usage
print(result.usage.input_tokens)  # → 2

# Cost
print(result.cost().total_price)  # → $0.000000
```

## Dimension control

```python
from pydantic_ai.embeddings import EmbeddingSettings

embedder = Embedder(
    'openai:text-embedding-3-small',
    settings=EmbeddingSettings(dimensions=256),  # reduce from 1536
)
```

Supported by OpenAI text-embedding-3-*, Google, Cohere, Bedrock, VoyageAI.

## Providers

| Provider | Model string | Needs API key |
|---|---|---|
| OpenAI | `openai:text-embedding-3-small` | `OPENAI_API_KEY` |
| Google | `google:gemini-embedding-001` | `GOOGLE_API_KEY` |
| Cohere | `cohere:embed-v4.0` | `CO_API_KEY` |
| VoyageAI | `voyageai:voyage-3.5` | `VOYAGE_API_KEY` |
| Bedrock | `bedrock:amazon.titan-embed-text-v2:0` | AWS credentials |
| Local | `sentence-transformers:model-name` | None |

## Local models (Sentence Transformers)

```python
embedder = Embedder('sentence-transformers:sentence-transformers/all-MiniLM-L6-v2')
# Model downloaded from Hugging Face on first use. No API calls.
```

## RAG pipeline

```
1. Chunk source documents
2. embed_documents(chunks) → store in vector DB
3. embed_query(user_question) → search vector DB
4. Pass retrieved context to agent via tool
```

## Two-stage retrieval with rerankers

```python
from sentence_transformers import CrossEncoder

reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L6-v2')

# 1. Embedding search → broad top-100
candidates = vector_db.search(embed_query(query))

# 2. Reranker → precise top-5
ranked = reranker.rank(query, candidates, top_k=5)
context = [item['text'] for item in ranked]

# 3. Pass to agent
result = await agent.run(f'Context: {context}\n\nQuestion: {query}')
```

## Testing

```python
from pydantic_ai.embeddings import TestEmbeddingModel

with embedder.override(model=TestEmbeddingModel()):
    result = await embedder.embed_query('test')
    assert result.embeddings[0] == [1.0] * 8  # deterministic output
```

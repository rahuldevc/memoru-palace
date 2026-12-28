# Retrieval-Augmented Generation Reference

## Core Pipeline
Retrieval-augmented generation first retrieves relevant source chunks and then supplies them as context to a language model. The goal is to ground generated answers in external evidence rather than relying only on model parameters.

Chunk overlap preserves context across chunk boundaries, but excessive overlap creates redundant retrieval results and increases storage. Metadata such as filename and page number must remain attached to every chunk so answers can provide traceable citations.

## Retrieval
Dense retrieval uses embedding similarity to find semantically related text. BM25 is a sparse keyword method based on term frequency, inverse document frequency, and document-length normalization. Hybrid retrieval combines dense and sparse evidence to handle both semantic paraphrases and exact terminology.

Increasing top-k improves the chance of retrieving supporting evidence, but too much irrelevant context can reduce context precision. A reranker can reorder initial candidates using a more expensive relevance model.

## Grounding and Evaluation
A grounded system should refuse when retrieved context does not contain the answer. Citation validation should ensure that every returned citation resolves to a retrieved chunk.

Faithfulness measures whether an answer's claims are supported by the supplied context. Answer relevancy measures how directly the answer addresses the question. Context precision measures how much of the retrieved context is relevant.

## Components in Memory Palace
Memory Palace uses the all-MiniLM-L6-v2 sentence-transformer, which produces 384-dimensional embeddings. It stores vectors in a persistent ChromaDB collection per vault. Chat retrieval fuses normalized BM25 with vector similarity using weights of 0.4 and 0.6 respectively, and returns the top five chunks.

The language model must return exactly "Not found in source documents." when the answer is absent from retrieved context.

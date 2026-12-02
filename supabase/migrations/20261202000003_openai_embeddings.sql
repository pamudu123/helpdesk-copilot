-- Switch embeddings from local bge-small (384 dims) to OpenAI text-embedding-3-small (1536 dims).
-- Existing chunk embeddings are discarded; re-run the indexer after applying.

drop index if exists intel.chunk_vec;
update intel.chunk set embedding = null;
alter table intel.chunk alter column embedding type extensions.vector(1536) using null;
create index chunk_vec on intel.chunk using hnsw (embedding extensions.vector_cosine_ops);
comment on column intel.chunk.embedding is 'OpenAI text-embedding-3-small, 1536 dims, cosine';

-- intel.hybrid_search keeps its signature: Postgres ignores the vector(384) type modifier on
-- function arguments, so 1536-dim query vectors are accepted unchanged.

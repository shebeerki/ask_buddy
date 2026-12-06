# Database service: Postgres 18 with ParadeDB's pg_search (BM25) and pgvector (ADR 0002).
# Railway: root directory /db. Attach one volume at /var/lib/postgresql (the image keeps
# PGDATA in /var/lib/postgresql/18/docker, a subdirectory, so the volume's own root is fine).
# The backend's first migration creates the extensions; nothing to initialise here.
# The image already listens on all IPv4 and IPv6 addresses (listen_addresses = '*').
FROM paradedb/paradedb:pg18

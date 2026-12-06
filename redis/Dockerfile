# Notifications store (ADR 0006): a Redis stream per user, kept on disk with AOF.
# Railway: root directory /redis. Attach one volume at /data.
#   REDIS_PASSWORD   required on Railway (set it, and use it in the backend's REDIS_URL)
#   REDIS_MAXMEMORY  default 64mb; notifications are small and capped per user
FROM redis:7-alpine

# Listen on IPv4 and IPv6. Protected mode is off because access is controlled by the
# private network and the password, not by the bind address.
CMD ["sh", "-c", "exec redis-server --bind '* -::*' --protected-mode no --appendonly yes --dir /data --maxmemory \"${REDIS_MAXMEMORY:-64mb}\" --maxmemory-policy noeviction ${REDIS_PASSWORD:+--requirepass \"$REDIS_PASSWORD\"}"]

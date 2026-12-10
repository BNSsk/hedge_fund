# The Fund Accounting Portal database, with its data baked in.
# The entrypoint loads db/init/*.sql on first start (empty data directory).
FROM mysql:8.4
COPY db/init/ /docker-entrypoint-initdb.d/

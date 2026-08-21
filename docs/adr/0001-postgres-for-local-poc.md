# Use PostgreSQL for the local POC

The POC uses PostgreSQL in Docker rather than SQLite because the intended hosted application will also use PostgreSQL and the developer explicitly prefers keeping that persistence architecture. The application remains one service; Temporal and a separate worker are deferred until distributed execution is needed.

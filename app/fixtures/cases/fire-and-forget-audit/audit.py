class AuditLog:
    def __init__(self, pool):
        self.pool = pool

    async def write(self, entry: str) -> None:
        async with self.pool.connection() as connection:
            await connection.execute("INSERT INTO audit (entry) VALUES ($1)", entry)

import os
from dataclasses import dataclass
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))


@dataclass(frozen=True)
class Settings:
    cassandra_base_url: str = os.getenv(
        "CASSANDRA_BASE_URL", "https://api-cassandra.lite-invest.com"
    )
    cassandra_email: str = os.getenv("CASSANDRA_EMAIL", "")
    cassandra_password: str = os.getenv("CASSANDRA_PASSWORD", "")
    cassandra_trade_account: str = os.getenv("CASSANDRA_TRADE_ACCOUNT", "")


settings = Settings()

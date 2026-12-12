"""Single place for runtime settings. Never print database credentials."""
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')

@dataclass(frozen=True)
class Config:
    mysql_host: str = os.getenv('MYSQL_HOST', '127.0.0.1')
    mysql_port: int = int(os.getenv('MYSQL_PORT', '3306'))
    mysql_user: str = os.getenv('MYSQL_USER', 'root')
    mysql_password: str = os.getenv('MYSQL_PASSWORD', '')
    mysql_database: str = os.getenv('MYSQL_DATABASE', 'shipping_ops')
    mongo_uri: str = os.getenv('MONGODB_URI', 'mongodb://localhost:27017/')
    mongo_database: str = os.getenv('MONGODB_DATABASE', 'shipping_events')
    pg_dsn: str = os.getenv('PG_DSN', 'dbname=shipping_dw')
    pg_readonly_dsn: str = os.getenv('PG_READONLY_DSN', '')
    ollama_base_url: str = os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')
    chat_model: str = os.getenv('OLLAMA_CHAT_MODEL', 'llama3.2')
    embed_model: str = os.getenv('OLLAMA_EMBED_MODEL', 'nomic-embed-text')
    log_dir: str = os.getenv('LOG_DIR', 'logs')

    def mysql_kwargs(self):
        return {'host': self.mysql_host, 'port': self.mysql_port, 'user': self.mysql_user,
                'password': self.mysql_password, 'database': self.mysql_database}

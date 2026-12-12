"""CLI entry point for source-to-warehouse ETL, including incremental repeat runs."""
from src.etl import run_etl
if __name__=='__main__': run_etl()

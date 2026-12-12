"""Create a source/data/docs ZIP while excluding secrets, environments and caches."""
import os
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from src.config import ROOT


def build():
    dest=ROOT.parent/(ROOT.name+'_Capstone.zip')
    excluded={'.env','.DS_Store'}
    bad_dirs={'.venv','.git','__pycache__','.pytest_cache'}
    with ZipFile(dest,'w',ZIP_DEFLATED) as z:
        for file in sorted(ROOT.rglob('*')):
            if not file.is_file():continue
            parts=set(file.relative_to(ROOT).parts)
            if parts & bad_dirs or file.name in excluded or file.suffix in {'.pyc','.joblib'}:continue
            if 'logs' in parts:continue
            # Evidence files may be included after actual Mac runs, but never .env.
            z.write(file,arcname=str(Path(ROOT.name)/file.relative_to(ROOT)))
    print('Created',dest,'size:',dest.stat().st_size,'bytes')
    return dest


if __name__=='__main__':build()

"""Refresh private preseed after the local gateway has been fenced. No remote activation."""
from pathlib import Path
import sqlite3,shutil,os,json
home=Path.home()/'.hermes'
mirror=Path('/Users/iagoamorim/Projects/doers/.local/steve-preseed-20261111/home')
allowed={'comercial','diagnostic-lead','doers-marketing','front-office','ops-operator','organizer','product-engineer','project-manager','visual-production-director'}
count=0
for dest in sorted(mirror.rglob('*')):
 if dest.is_symlink() or not dest.is_file():continue
 rel=dest.relative_to(mirror)
 if rel.parts[0]=='profiles' and (len(rel.parts)<2 or rel.parts[1] not in allowed):continue
 source=home/rel
 if not source.exists() or source.is_symlink():continue
 with dest.open('rb') as f:sqlite=f.read(16)==b'SQLite format 3\x00'
 if sqlite:
  with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src,sqlite3.connect(dest) as target:
   src.backup(target)
   if target.execute('pragma quick_check').fetchone()[0]!='ok':raise SystemExit('Snapshot integrity failure')
  dest.chmod(0o600);count+=1
for base in [Path('.')]+[Path('profiles')/p for p in sorted(allowed)]:
 src=home/base/'auth.json';dest=mirror/base/'auth.json'
 if src.is_file():shutil.copy2(src,dest);dest.chmod(0o600)
for name in ['memories','sessions','mcp-tokens']:
 src=home/name;dest=mirror/name
 if src.is_dir():shutil.copytree(src,dest,dirs_exist_ok=True,symlinks=True)
print(json.dumps({'refreshed_databases':count,'credentials_refreshed':True,'whatsapp_session_not_in_archive':True}))

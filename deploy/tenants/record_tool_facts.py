"""Build-time PM records for this image's verified Node bytes, never a tenant home.

No previous runtime facts are imported. The native lockfile supplies the pinned
version/artifact identity; native Facts and tree_digest record the realized tree.
"""
import json
import os
from pathlib import Path
import subprocess


def record_node():
    if os.geteuid()!=0 or os.environ.get('DOERS_IMAGE_BUILD')!='1':raise RuntimeError('image_build_only')
    source=Path('/opt/hermes');store=Path('/opt/tools');entry=store/'node'
    if os.environ.get('HERMES_RUNTIME_DIR')!=str(store) or entry.is_symlink() or not entry.is_dir():
        raise RuntimeError('unexpected_image_tool_store')
    from pm.lock import Facts,Lockfile
    from pm.registry import get_package
    from pm.store import current_target,tree_digest
    lock=Lockfile(source/'pm/lock.json');package=get_package('node');target=current_target()
    version=lock.version('node');binary=package.binary(entry,target)
    artifacts=lock.artifacts('node',target)
    if not version or not binary or not artifacts or package.verify(entry,target):
        raise RuntimeError('node_pin_or_binary_unavailable')
    if subprocess.check_output([str(binary),'--version'],text=True,timeout=5).strip()!='v'+version:
        raise RuntimeError('node_version_differs_from_native_pin')
    path=store/'facts.json'
    if path.exists():
        original=json.loads(path.read_text())
        if set(original.get('packages',{}))-{'node'}:raise RuntimeError('unexpected_existing_tool_facts')
    facts=Facts(path,strict=True)
    facts.record('node',version,entry.name,package.env(entry,target),store,
        target=target,artifacts=[item['sha256'] for item in artifacts],digest=tree_digest(entry))
    path.chmod(0o444)
    from hermes_constants import find_node_executable
    from plugins.platforms.whatsapp.adapter import check_whatsapp_requirements
    if find_node_executable('node')!=str(binary) or not check_whatsapp_requirements():
        raise RuntimeError('native_node_or_whatsapp_probe_failed')
    if '/srv/doers/' in path.read_text():raise RuntimeError('foreign_tool_path_rejected')
    print('own_node_pm_facts_verified')

if __name__=='__main__':record_node()

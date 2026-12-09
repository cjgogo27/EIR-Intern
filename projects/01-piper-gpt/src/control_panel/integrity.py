"""Version checks cover policy source, hardware boundary, configs and math."""
import pathlib,hashlib,json
def validate_deployment(d):
    root=pathlib.Path(d['project_root']).resolve()
    for field in ['adapter_hashes','hardware_hashes']:
        if not d.get(field):raise ValueError('Missing '+field)
        for name,expected in d[field].items():
            path=(root/name).resolve()
            if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Version mismatch: '+name)
    ref=pathlib.Path(d['collection_reference_root'])/'manifest.json'
    if hashlib.sha256(ref.read_bytes()).hexdigest()!=d['reference_manifest_sha256']:raise ValueError('Collector manifest changed')
    from collection_source import verify_reference
    verify_reference(d['collection_reference_root'])

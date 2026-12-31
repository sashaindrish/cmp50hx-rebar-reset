#!/usr/bin/env python3
import json, os, shutil, tempfile
from pathlib import Path
from urllib.request import urlopen

src = Path(__file__).resolve().parent
folder = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'opencode'
folder.mkdir(mode=0o700, parents=True, exist_ok=True)
p = folder/'opencode.json'
if p.is_symlink() or (folder/'opencode.jsonc').exists():
    raise SystemExit('Merge manually: link or JSONC present')
config = json.loads(p.read_bytes()) if p.exists() else {'$schema':'https://opencode.ai/config.json'}
url = 'http://127.0.0.1:11450/v1'
with urlopen(url+'/models', timeout=8) as response:
    info = json.load(response)['data'][0]
name, limit = info['id'], info['context_length']
provider = json.loads((src/'provider.json').read_bytes())
provider.update(settings={'baseURL':url,'apiKey':'local'}, models={name:{'name':'Local','limit':{'context':limit,'output':min(4096,limit//4)}}})
config.setdefault('providers',{})['strata'] = provider
config.setdefault('agents',{}).update(json.loads((src/'agents.json').read_bytes())['agents'])
config['model'] = 'strata/'+name
if p.exists():
    backup = Path(tempfile.mkdtemp(dir=folder,prefix='before-strata-'))
    shutil.copy2(p,backup/p.name)
    print('Backup:',backup)
with tempfile.NamedTemporaryFile(mode='w',dir=folder,delete=False) as f:
    json.dump(config,f,ensure_ascii=False,indent=2)
    f.write('\n')
os.replace(f.name,p)
print(p,'context:',limit)

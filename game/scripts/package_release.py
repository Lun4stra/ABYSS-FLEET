#!/usr/bin/env python3
"""Package the built client/server, complete source, and documentation."""
import hashlib,json,os,pathlib,shutil,tarfile,zipfile
root=pathlib.Path(__file__).resolve().parents[1]
out=root.parent/'deliverables';out.mkdir(exist_ok=True)
win=root/'packaging/windows';linux=root/'packaging/linux'
exe=root/'desktop/target/x86_64-pc-windows-gnu/release/abyss-fleet.exe'
if not exe.exists():exe=root/'desktop/target/release/abyss-fleet.exe'
shutil.copy2(exe,win/'abyss-fleet.exe')
shutil.copy2(root/'target/release/abyss-server',linux/'abyss-server')
# For a GNU Windows build, put the SDK's x64 WebView2Loader.dll beside the EXE
# before invoking this script. An MSVC build normally links that loader statically.
for dest in (win,linux):
 for old_report in dest.glob('validation-*.json'):
  old_report.unlink(missing_ok=True)
 for name in ['LICENSE']:
  shutil.copy2(root/name,dest/name)
 for name in ['RULES.md','RATING-RU.md','VALIDATION.md','validation-report.json','THIRD_PARTY.md','VPS-INSTALL-RU.txt','ANDROID-RU.md','LOCAL-MULTIPLAYER-RU.md','AUDIO-RU.md'] + [p.name for p in (root/'docs').glob('validation-*-v061.json')]:
  shutil.copy2(root/'docs'/name,dest/name)
 if (dest/'licenses').exists():shutil.rmtree(dest/'licenses')
 shutil.copytree(root/'docs/licenses',dest/'licenses')
shutil.copy2(root/'docs/VPS-INSTALL-RU.txt',out/'ABYSS-FLEET-VPS-Install-RU.txt')
shutil.copy2(root/'artifacts/android/ABYSS-FLEET-Android-arm64.apk',out/'ABYSS-FLEET-Android-arm64.apk')
manifest={}
for dest in (win,linux):
 hashes={p.relative_to(dest).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in dest.iterdir() if p.is_file() and p.suffix in ('.exe','.dll') or p==dest/'abyss-server'}
 (dest/'SHA256.json').write_text(json.dumps(hashes,indent=2))
with zipfile.ZipFile(out/'ABYSS-FLEET-Windows-x64.zip','w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
 for p in sorted(win.rglob('*')):
  if p.is_file():z.write(p,'ABYSS-FLEET-Windows-x64/'+p.relative_to(win).as_posix())
with tarfile.open(out/'ABYSS-FLEET-Server-Linux-x64.tar.gz','w:gz') as t:t.add(linux,arcname='ABYSS-FLEET-Server-Linux-x64')
skip={'target','artifacts','.git','node_modules','__pycache__','.gradle','.kotlin','.idea','.tauri','build','jniLibs','generated'}
generated={'local.properties','keystore.properties','tauri.settings.gradle','tauri.build.gradle.kts','tauri.properties','proguard-tauri.pro'}
with zipfile.ZipFile(out/'ABYSS-FLEET-Source.zip','w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
 for current,dirs,names in os.walk(root):
  dirs[:]=sorted(d for d in dirs if d not in skip and not (pathlib.Path(current)==root and d=='data'))
  for name in sorted(names):
   p=pathlib.Path(current)/name;rel=p.relative_to(root)
   if name in generated or p.suffix in {'.jks','.keystore','.apk','.aab','.log','.tmp'} or name=='ratings.json':continue
   if rel.as_posix()=='desktop/gen/android/app/src/main/assets/tauri.conf.json':continue
   if rel.parts[0]=='packaging':
    if len(rel.parts)>2 and rel.parts[2]=='licenses':continue
    if p.suffix in ('.exe','.dll') or p.name=='abyss-server' or p.name=='SHA256.json':continue
   z.write(p,'ABYSS-FLEET-Source/'+rel.as_posix())
release_files=['ABYSS-FLEET-Source.zip','ABYSS-FLEET-Windows-x64.zip','ABYSS-FLEET-Server-Linux-x64.tar.gz','ABYSS-FLEET-Android-arm64.apk','ABYSS-FLEET-VPS-Install-RU.txt','ABYSS-FLEET-Validation-RU.md']
for name in sorted(release_files):
 p=out/name
 assert p.is_file(),name
 manifest[name]={'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
(root/'artifacts/release-manifest.json').write_text(json.dumps(manifest,indent=2))
for name,metadata in manifest.items():print(name,metadata['bytes'],'bytes')
# Validate the actual ZIP central directories and required portable loader.
for name in ['ABYSS-FLEET-Windows-x64.zip','ABYSS-FLEET-Source.zip']:
 with zipfile.ZipFile(out/name) as z:
  assert z.testzip() is None,name
  if 'Windows' in name:
   assert any(n.endswith('/abyss-fleet.exe') for n in z.namelist())
   assert any(n.endswith('/WebView2Loader.dll') for n in z.namelist())
  else:
   for required in ['Cargo.toml','Cargo.lock','desktop/Cargo.lock','desktop/src/lib.rs','desktop/package-lock.json','desktop/gen/android/app/src/main/AndroidManifest.xml','web/app.js','web/audio.js','web/profile.js','web/scene.js','web/audio/music.ogg','web/audio/ocean.ogg','web/audio/torpedo.ogg','web/models3d.js','web/models3d-objects.js','web/deployment.js','web/deployment.css','web/rating.js','web/matchflow.js','web/v05.css','crates/core/src/lib.rs','crates/core/src/actions.rs','crates/core/src/planning.rs','crates/core/src/tests/v060.rs','crates/core/src/tests.rs','crates/server/src/rating.rs','crates/server/src/presence.rs','crates/server/tests/teams.rs','crates/server/src/action_lock_tests/review.rs','crates/server/src/action_timing.rs','crates/server/src/action_lock_tests.rs','crates/server/src/network.rs','crates/server/src/local_host.rs','crates/server/tests/http.rs','crates/server/tests/action_lock.rs','crates/server/tests/rating.rs','crates/server/tests/latency.rs','tests/scene_v060.py','tests/ui_v060.py','tests/profile_v060.cjs','tests/team_ui_v060.py','tests/arsenal_renderer_v060.py','tests/scene_regression_v060.py','tests/scene_mine_regression_v060.py','tests/scene_timing_regression_v060.py','docs/LOCAL-MULTIPLAYER-RU.md','docs/VALIDATION.md','docs/VPS-INSTALL-RU.txt','docs/ANDROID-RU.md','deploy/compose.ip.yaml']:
    assert 'ABYSS-FLEET-Source/'+required in z.namelist(),required
   for required in ['web/audio/music_preparation.ogg', 'web/audio/music_ffa.ogg', 'web/audio/music_teams.ogg',
                    'tests/audio_music_v060.py', 'tests/fixtures/audio-original-sha256.json',
                    'tests/readability_v060.py', 'tests/scene_readability_v060.py',
                    'tests/rating_badges_v060.py', 'docs/AUDIO-RU.md',
                    'web/cursors.js', 'web/cursors/bibata/left_ptr.svg', 'web/cursors/bibata/hand2.svg',
                    'web/cursors/bibata/LICENSE.txt', 'web/cursors/bibata/SOURCE.json',
                    'crates/core/src/tests/v061.rs', 'tests/ui_v061.py', 'tests/profile_v061.cjs',
                    'tests/deployment_v061.py', 'tests/scene_cursor_v061.py', 'tests/salvo_ui_v061.py',
                    'docs/licenses/Bibata-GPL-3.0.txt']:
    assert 'ABYSS-FLEET-Source/'+required in z.namelist(),required
   assert not any(n.endswith(('.jks','.keystore','.apk')) or '/node_modules/' in n or '/.gradle/' in n for n in z.namelist())
print('ARCHIVES VERIFIED')

#!/usr/bin/env python3
"""Edit only real desktop footage into the requested v0.4.1 PC demonstration."""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import statistics

ROOT = pathlib.Path(__file__).resolve().parents[1]
PREVIEW = os.environ.get('ABYSS_PREVIEW_ALLOW_STALE') == '1'
ART = ROOT / 'artifacts' / ('recording-v041-preview' if PREVIEW else 'recording-v041')
report = json.loads((ART / 'report.json').read_text())
assert bool(report.get('preview_only')) == PREVIEW, 'Do not publish preview footage as a release demonstration'
video_clock = report['metrics'].get('video_clock_alignment', {})
video_lead = float(video_clock.get('video_ahead_seconds', 0))
OUT = ART if PREVIEW else ROOT.parent / 'deliverables'
OUT.mkdir(exist_ok=True)
CAPTIONS = ART / 'captions'
CAPTIONS.mkdir(exist_ok=True)
# Keep the genuine action sequence in the full report, and make the delivered
# edit concentrate on this revision's sound, trajectories and manual camera.
# No retained interval is sped up, and no UI is painted over the game frame.
retained = {
    'game-menu': 1.4, 'sound-mixer': 2.8, 'all-fields': 2.3,
    'sound-miss': None, 'sound-hit': None, 'burning-hull': 2.1,
    'manual-camera': None, 'bomber-preview': None, 'bomber': None,
    'elimination-combo': None, 'torpedo': None, 'fighter': None,
    'incoming-flight': None, 'mine': None, 'aa-deployment': None, 'interception': None,
    'nuke-preview': None, 'nuclear-strike': None,
    'last-fleet': None, 'results': None, 'profile-reload': None,
}
segments = []
for index, scene in enumerate(report['scenes']):
    if scene['name'] not in retained:
        continue
    begin = scene['t']
    finish = report['scenes'][index + 1]['t'] if index + 1 < len(report['scenes']) else report['segments'][-1]['end']
    maximum = retained[scene['name']]
    if maximum is not None:
        finish = min(finish, begin + maximum)
    for source in report['segments']:
        a, b = max(begin, source['start']), min(finish, source['end'])
        if b > a:
            segments.append({'name': scene['name'], 'start': a, 'end': b})
assert segments and all(s['end'] > s['start'] for s in segments)
# The source capture is CFR 25. Quantize both media timelines to the same
# frame boundaries so independent audio/video concatenation cannot drift.
FPS = 25
video_lead_frames = round(video_lead * FPS)
assert abs(video_lead_frames / FPS - video_lead) < 0.00001
for segment in segments:
    segment['start_frame'] = round(segment['start'] * FPS)
    segment['end_frame'] = round(segment['end'] * FPS)
    segment['start'] = segment['start_frame'] / FPS
    segment['end'] = segment['end_frame'] / FPS
    assert segment['end_frame'] > segment['start_frame']
timeline_frames = sum(s['end_frame'] - s['start_frame'] for s in segments)
(ART / 'edited-segments.json').write_text(json.dumps(segments, ensure_ascii=False, indent=2))
filters, labels = [], []
actual_audio = report['metrics']['actual_audio_segments']
audio_command_inputs, mixed_audio = [], []
capture_streams = []
for index, captured in enumerate(actual_audio, 1):
    audio_info = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
        'format=duration:stream=codec_name,sample_rate,channels', '-of', 'json', captured['path']], text=True))
    assert audio_info['streams'] and int(audio_info['streams'][0]['sample_rate']) > 0
    capture_streams.append({'path': captured['path'], 'context_sample_rate': captured['sampleRate'],
                            'container': audio_info, 'raw_video_start_seconds': captured['raw_video_start_seconds']})
    audio_command_inputs.extend(['-i', captured['path']])
    delay_ms = round(max(0, captured['raw_video_start_seconds']) * 1000)
    filters.append(f'[{index}:a]adelay={delay_ms}:all=1[actual_audio_{index}]')
    mixed_audio.append(f'[actual_audio_{index}]')
audio_inputs = ''.join(f'[audio_input_{index}]' for index in range(len(segments)))
filters.append(''.join(mixed_audio) + f'amix=inputs={len(mixed_audio)}:normalize=0:duration=longest,apad,asplit={len(segments)}' + audio_inputs)
audio_labels = []
caption_intervals = []
output_offset = 0.0
for index, segment in enumerate(segments):
    start, end = segment['start'], segment['end']
    assert end > start
    label = f'v{index}'
    # Chromium's video starts at its first captured frame, whereas action and
    # AudioContext timestamps use the page clock. A measured capture offset is
    # applied only to the source timeline, without changing effect speed.
    pad = f'tpad=start_mode=clone:start={video_lead_frames},' if video_lead_frames else ''
    filters.append(f'[0:v]{pad}trim=start_frame={segment["start_frame"]}:end_frame={segment["end_frame"]},settb=expr=1/{FPS},setpts=N,setsar=1[{label}]')
    labels.append(f'[{label}]')
    exact_samples = (segment['end_frame'] - segment['start_frame']) * (48000 // FPS)
    filters.append(f'[audio_input_{index}]atrim=start={start}:end={end},asetpts=N/SR/TB,apad=whole_len={exact_samples},atrim=end_sample={exact_samples}[a{index}]')
    audio_labels.append(f'[a{index}]')
    for i, scene in enumerate(report['scenes']):
        scene_start = scene['t']
        scene_end = report['scenes'][i + 1]['t'] if i + 1 < len(report['scenes']) else end
        a, b = max(start, scene_start), min(end, scene_end)
        if b <= a:
            continue
        text_path = CAPTIONS / f'{len(caption_intervals):02d}.txt'
        text_path.write_text(scene['caption'])
        caption_intervals.append({'name': scene['name'], 'start': output_offset + a - start,
                                  'end': output_offset + b - start, 'path': str(text_path),
                                  'text': scene['caption']})
    output_offset += end - start
filters.append(''.join(video + sound for video, sound in zip(labels, audio_labels))
               + f'concat=n={len(labels)}:v=1:a=1[joined_video][joined_audio]')
filters.append('[joined_video]fps=25,pad=1600:1064:0:0:color=0x0b141a[combined]')
filters.append('[joined_audio]asetpts=N/SR/TB[a]')
font = ROOT / 'web/assets/interface-regular.ttf'
caption_filters = ['drawbox=x=0:y=1000:w=1600:h=1:color=0x334952:t=fill']
for caption in caption_intervals:
    caption_filters.append(
        f"drawtext=fontfile={font}:textfile={caption['path']}:expansion=none:"
        f"x=(w-text_w)/2:y=1022:fontsize=19:fontcolor=0xe6edf0:"
        f"enable='between(t,{caption['start']:.3f},{caption['end']:.3f})'")
filters.append('[combined]' + ','.join(caption_filters) + ',format=yuv420p[v]')
video = OUT / 'ABYSS-FLEET-Demo.mp4'
filter_file = ART / 'video-filters.txt'
filter_file.write_text(';'.join(filters))
command = [
    'ffmpeg', '-hide_banner', '-loglevel', 'warning', '-y',
    '-i', report['main_video'], *audio_command_inputs, '-filter_complex_script', str(filter_file),
    '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
    '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-shortest',
    '-movflags', '+faststart',
    '-metadata', 'title=ABYSS FLEET 0.4.1 - real PC gameplay demonstration',
    '-metadata', 'comment=Desktop-only recording of the real Rust server and seven authenticated sessions. Real earned points, paid attacks and server statistics. Actual game WebAudio captured. Repetitive setup, closing salvo and reload wait omitted; effects shown at normal speed.',
    '-threads', '4', str(video),
]
subprocess.run(command, check=True)
info = json.loads(subprocess.check_output([
    'ffprobe', '-v', 'error', '-show_entries',
    'format=duration,size:stream=codec_name,width,height,r_frame_rate,nb_frames,duration,sample_rate',
    '-of', 'json', str(video),
], text=True))
(ART / 'mp4-info.json').write_text(json.dumps(info, indent=2))
video_stream = next(stream for stream in info['streams'] if stream['codec_name'] == 'h264')
assert int(video_stream['nb_frames']) == timeline_frames, 'Every retained video frame must match the common edit timeline'
assert abs(float(video_stream['duration']) - timeline_frames / FPS) < 0.001
(ART / 'edited-caption-timeline.json').write_text(json.dumps(caption_intervals, ensure_ascii=False, indent=2))
subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', str(video), '-f', 'null', '-'], check=True)
volume_run = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(video), '-vn', '-af', 'volumedetect',
                             '-f', 'null', '-'], text=True, capture_output=True, check=True)
(ART / 'audio-volume.log').write_text(volume_run.stderr)
volume = {name: float(value) for name, value in re.findall(r'(mean_volume|max_volume): (-?[\d.]+) dB', volume_run.stderr)}
assert volume.get('max_volume', -100) > -80, 'Recorded game audio must contain actual audible effects'
assert volume['max_volume'] <= -1, 'The exported game audio must retain peak headroom'
summary = {
    'version': report['version'], 'recording_assertions': len(report['assertions']),
    'javascript_errors': report['errors'], 'player_count': len(report['players']),
    'video_seconds': float(info['format']['duration']), 'video_bytes': int(info['format']['size']),
    'video_sha256': hashlib.sha256(video.read_bytes()).hexdigest(),
    'complete_h264_decode': 'passed',
    'gameplay_dimensions': [1600, 1000], 'export_dimensions': [1600, 1064],
    'desktop_only': True, 'effects_playback_speed': 1,
    'audio_source': 'Captured actual game AudioContext output, including original ocean ambience, music and combat effects; no replacement sounds',
    'audio_edit_gain_db': 0,
    'video_clock_alignment': video_clock,
    'common_edit_timeline': {'fps': FPS, 'frames': timeline_frames, 'seconds': timeline_frames / FPS,
                             'audio_and_video_share_frame_boundaries': True},
    'audio_captures': capture_streams,
    'audio_resampling': 'Each WebM input is decoded at its declared container rate and resampled to 48000 Hz AAC; no rate reinterpretation or tempo change',
    'audio_volume_db': volume,
    'manual_camera': report['metrics'].get('manual_camera'),
    'cell_audio': report['metrics'].get('cell_audio'),
    'captions_added_only_during_edit': True,
    'economy': report['metrics']['economy'],
    'embedded_asset_sha256': report['metrics']['embedded_assets'],
    'server_binary_sha256': report['metrics'].get('server_binary_sha256'),
    'profile': report['metrics']['profile_after_reload'],
    'notes': report['notes'],
}
fps = [sample['scene']['fps'] for sample in report['metrics']['effect_samples'] if sample['scene']['fps']]
summary['sampled_recording_fps'] = {'min': min(fps), 'median': statistics.median(fps), 'max': max(fps)}
summary['recording_peak_particles'] = max(sample['scene']['particles'] for sample in report['metrics']['effect_samples'])
probe = ART / 'browser-probe.json'
if probe.exists():
    probe_report = json.loads(probe.read_text())
    if not PREVIEW:
        assert not probe_report.get('preview_only'), 'Release validation cannot use a preview probe'
        assert probe_report['metrics']['asset_sha256'] == report['metrics']['embedded_assets'], 'Probe and recording must use identical final assets'
        assert probe_report['metrics']['server_binary_sha256'] == report['metrics']['server_binary_sha256'], 'Probe and recording must run the same Rust server binary'
    summary['browser_checks'] = len(probe_report['checks'])
    summary['browser_errors'] = probe_report['errors']
    summary['hitbox_samples'] = probe_report['metrics']['hitboxes']['checked']
    summary['peak_particles'] = probe_report['metrics']['peak_particles']
smoke = ART / 'http-smoke.json'
if smoke.exists():
    smoke_report = json.loads(smoke.read_text())
    if not PREVIEW:
        assert smoke_report['server_binary_sha256'] == report['metrics']['server_binary_sha256']
    summary['http_smoke_checks'] = smoke_report['check_count']
    summary['http_smoke_server_binary_sha256'] = smoke_report['server_binary_sha256']
(ART / 'validation-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
print(json.dumps(info, indent=2))

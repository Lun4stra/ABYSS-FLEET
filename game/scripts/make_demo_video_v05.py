#!/usr/bin/env python3
"""Frame-locked edit of the real v0.5.0 desktop capture and its actual audio."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import re
import statistics
import subprocess

import numpy as np

ROOT=pathlib.Path(__file__).resolve().parents[1]
FPS=25


def align_video(report, artifact):
    """Compare rendered aircraft positions with the actual game animation clock.

    Discarded marker frames remain diagnostic evidence. Static modal compositing
    and the page reload have different delays, so their clocks are not averaged
    into the combat alignment. The exported movie ends before the reload.
    """
    source=report['main_video']
    timestamp_text=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_entries','frame=best_effort_timestamp_time','-of','csv=p=0',source],text=True)
    timestamps=[float(line.split(',')[0]) for line in timestamp_text.splitlines() if line.strip()]
    process=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-i',source,
        '-vf','crop=528:64:8:8','-vsync','0','-pix_fmt','rgb24','-f','rawvideo','-'],stdout=subprocess.PIPE)
    frame_bytes=528*64*3
    measurements=[]
    frame_number=0
    while True:
        buffer=bytearray()
        while len(buffer)<frame_bytes:
            data=process.stdout.read(frame_bytes-len(buffer))
            if not data:
                break
            buffer.extend(data)
        if not buffer:
            break
        assert len(buffer)==frame_bytes
        pixels=np.frombuffer(buffer,dtype=np.uint8).reshape((64,528,3))
        sentinel=pixels[0:4,0:4,:].mean(axis=(0,1))
        if sentinel[0]>170 and sentinel[1]<85 and sentinel[2]>170:
            value=0
            for bit in range(24):
                if pixels[22:42,20+20*bit:28+20*bit,:].mean()>128:
                    value|=1<<bit
            perf=value/1000
            for interval in report['metrics']['calibration_intervals']:
                if interval['page_start']-.08<=perf<=interval['page_start']+(interval['end']-interval['start'])+.08:
                    expected=interval['page_clock_offset']+perf
                    delta=expected-timestamps[frame_number]
                    if -5<delta<8:
                        measurements.append({'frame':frame_number,'pts':timestamps[frame_number],
                            'page_clock':perf,'wall_clock':expected,'video_ahead_seconds':delta,
                            'calibration':interval['label']})
                        break
        frame_number+=1
    assert process.wait()==0
    assert len(measurements)>=40, 'Insufficient visible calibration samples'
    center=statistics.median(m['video_ahead_seconds'] for m in measurements)
    offset=round(center*FPS)/FPS
    residuals=[abs(m['video_ahead_seconds']-offset) for m in measurements]
    groups={label:[m['video_ahead_seconds'] for m in measurements if m['calibration']==label]
            for label in {m['calibration'] for m in measurements}}
    group_medians={label:statistics.median(values) for label,values in groups.items()}
    (artifact/'clock-calibration-candidate.json').write_text(json.dumps({
        'median':center,'rounded_offset':offset,'group_medians':group_medians,'frames':measurements},indent=2))
    assert len(groups)>=3 and min(map(len,groups.values()))>=20, 'All three diagnostic clock markers must be decoded'
    pairs=[(sample,effect) for sample in report['metrics']['effect_samples']
           for effect in (sample.get('scene') or {}).get('effects',[]) if effect['weapon']=='bomber']
    assert pairs
    sample,effect=pairs[0]
    aircraft=effect['aircraft']
    # These are the exact orthographic nose coordinates of the unchanged
    # volumetric bomber mesh: x=43,z=4 and projection x += 0.16*z.
    scale=aircraft['renderScale']*sample['scene']['camera']['scale']
    nose_offset=(43+.16*4)*scale
    speed=310.0
    game_start=effect['startedAt']/1000+report['metrics']['initial_page_clock_offset']
    start_x=aircraft['start']['x']
    span_start=math.ceil((game_start+(450-start_x)/speed)*FPS)/FPS
    span_end=math.floor((game_start+(1450-start_x)/speed)*FPS)/FPS
    crop_y=int(aircraft['position']['y'])-9
    pixels=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-ss',str(span_start),
        '-i',source,'-t',str(span_end-span_start),'-vf',f'crop=1600:20:0:{crop_y}',
        '-vsync','0','-pix_fmt','rgb24','-f','rawvideo','-'])
    decoded=np.frombuffer(pixels,dtype=np.uint8).reshape((-1,20,1600,3))
    nose_y=round(aircraft['position']['y']-.42*4*scale)-crop_y
    flight_frames=[]
    seen_positions=set()
    for frame_index,pixels in enumerate(decoded):
        pts=span_start+frame_index/FPS
        predicted=start_x+speed*(pts-game_start)
        lo=max(0,int(predicted-50));hi=min(1600,int(predicted+85))
        part=pixels[nose_y-2:nose_y+2,lo:hi,:].astype(float)
        # The gray metal nose is distinct from water, cyan turn outlines and
        # orange fire. Only its last visible pixel is used, not wake or shadow.
        mask=(part[:,:,0]>110)&(part[:,:,1]>125)&(part[:,:,2]>95)&(part[:,:,0]>.78*part[:,:,1])&(part[:,:,2]>.65*part[:,:,0])
        positions=np.where(mask)[1]+lo
        if not len(positions):
            continue
        nose=float(max(positions))+.5
        if nose in seen_positions:
            continue
        seen_positions.add(nose)
        anchor=nose-nose_offset
        render_clock=game_start+(anchor-start_x)/speed
        flight_frames.append({'source_frame_pts':pts,'nose_pixel_x':nose,'inferred_anchor_x':anchor,
            'game_render_clock':render_clock,'video_ahead_seconds':render_clock-pts})
    assert len(flight_frames)>=50, 'Insufficient independent aircraft positions for AV calibration'
    center=statistics.median(item['video_ahead_seconds'] for item in flight_frames)
    offset=round(center*FPS)/FPS
    residuals=[abs(item['video_ahead_seconds']-offset) for item in flight_frames]
    p95=sorted(residuals)[int(len(residuals)*.95)]
    assert p95<.09 and max(residuals)<.13, 'Actual combat frames exceed the capture jitter bound'
    alignment={'method':'Actual bomber nose pixels versus the recorded 3D model projection and animation clock',
               'video_ahead_seconds':offset,'median_measured_seconds':center,'samples':len(flight_frames),
               'maximum_residual_ms':max(residuals)*1000,'p95_residual_ms':p95*1000,
               'median_residual_ms':statistics.median(residuals)*1000,
               'diagnostic_marker_medians_not_used_for_combat':group_medians,
               'reload_in_export':False,'effects_speed':1,
               'capture_jitter_note':'CFR capture includes duplicated compositor frames. Residuals are reported, not hidden by changing effect speed.'}
    (artifact/'clock-calibration.json').write_text(json.dumps({'alignment':alignment,
        'aircraft_geometry':{'nose_x':43,'nose_z':4,'projection_x_per_z':.16,'scale':scale,'speed_pixels_per_second':speed},
        'aircraft_frames':flight_frames,'diagnostic_marker_frames':measurements},indent=2))
    report['metrics']['video_clock_alignment']=alignment
    (artifact/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return alignment


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',action='store_true')
    parser.add_argument('--calibrate-only',action='store_true')
    arguments=parser.parse_args()
    artifact=ROOT/'artifacts'/('recording-v05-preview' if arguments.preview else 'recording-v05')
    report=json.loads((artifact/'report.json').read_text())
    assert bool(report['preview_only'])==arguments.preview
    assert report['version']=='0.5.0' and report['recording']
    assert all(check['ok'] for check in report['assertions']) and not report['errors']
    if not arguments.preview:
        assert report['metrics'].get('embedded_assets_sha256'), 'Final export requires exact embedded assets'
    alignment=align_video(report,artifact)
    print(json.dumps(alignment,indent=2),flush=True)
    if arguments.calibrate_only:
        return
    out=artifact if arguments.preview else ROOT.parent/'deliverables'
    out.mkdir(exist_ok=True)
    captions=artifact/'captions'
    captions.mkdir(exist_ok=True)
    segments=[]
    for source in report['segments']:
        if source['name']=='rating-after-reload':
            continue
        segment={**source,'start_frame':round(source['start']*FPS),'end_frame':round(source['end']*FPS)}
        segment.update(start=segment['start_frame']/FPS,end=segment['end_frame']/FPS)
        assert segment['end_frame']>segment['start_frame']
        for marker in report['metrics']['calibration_intervals']:
            assert segment['end']<marker['start'] or segment['start']>marker['end'], 'Calibration may not enter the final movie'
        segments.append(segment)
    total_frames=sum(s['end_frame']-s['start_frame'] for s in segments)
    assert 90<=total_frames/FPS<=130, f'Unexpected edited length {total_frames/FPS:.2f} seconds'
    final_segment=next(s for s in segments if s['name']=='final-reveal-and-results')
    trace=report['metrics']['final_review_trace']
    review=[p for p in trace if p['review']['stage']=='revealing']
    assert review and all(p['visible'] for p in review)
    offset=report['metrics']['initial_page_clock_offset']
    review_start=review[0]['reveal']['startedAt']/1000+offset
    assert final_segment['start']<review_start and final_segment['end']>review_start+10
    output_before_final=sum(s['end']-s['start'] for s in segments[:segments.index(final_segment)])
    output_review_start=output_before_final+review_start-final_segment['start']
    observed_seconds=next(a['evidence'] for a in report['assertions'] if a['name']=='Results appear only after ten uninterrupted visible review seconds')
    review_proof={
        'required_visible_seconds':10,'observed_ui_review_seconds':observed_seconds,
        'source_review_start_seconds':review_start,'source_required_end_seconds':review_start+10,
        'output_review_start_seconds':output_review_start,'output_required_end_seconds':output_review_start+10,
        'single_retained_segment':final_segment['name'],'source_segment_start':final_segment['start'],
        'source_segment_end':final_segment['end'],'cuts_inside_review':0,'playback_speed':1,
        'fps':FPS,'consecutive_output_frames_covering_review':{
            'start':math.floor(output_review_start*FPS),'end_exclusive':math.ceil((output_review_start+10)*FPS),
            'count':math.ceil((output_review_start+10)*FPS)-math.floor(output_review_start*FPS)},
        'visible_trace_samples':len(review),'all_trace_samples_visible':all(p['visible'] for p in review),
        'all_players_ten_hulls':all(len(player['hulls'])==10 for p in review for player in p['hulls']),
        'no_reveal_while_waiting':all(not p['reveal']['enabled'] for p in trace if p['review']['stage']=='waiting' and p['reveal']),
        'source_evidence':'report.json: metrics.final_review_trace and the ten-second assertion',
        'clock_alignment':alignment,
    }
    assert review_proof['all_players_ten_hulls'] and review_proof['no_reveal_while_waiting']
    (artifact/'final-review-proof.json').write_text(json.dumps(review_proof,ensure_ascii=False,indent=2))
    (artifact/'edited-segments.json').write_text(json.dumps(segments,ensure_ascii=False,indent=2))
    filters, audio_inputs, audio_labels=[],[],[]
    captures=[capture for capture in report['metrics']['actual_audio_segments']
              if capture['raw_video_start_seconds']<segments[-1]['end']]
    capture_metadata=[]
    for i,capture in enumerate(captures,1):
        audio_info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
            'stream=codec_name,sample_rate,channels','-of','json',capture['path']],text=True))
        capture_metadata.append({'path':capture['path'],'context_sample_rate':capture['sampleRate'],
                                 'container_streams':audio_info['streams']})
        audio_inputs.extend(['-i',capture['path']])
        delay=round(max(0,capture['raw_video_start_seconds'])*1000)
        filters.append(f'[{i}:a]adelay={delay}:all=1[real_audio_{i}]')
        audio_labels.append(f'[real_audio_{i}]')
    audio_splits=''.join(f'[audio_input_{i}]' for i in range(len(segments)))
    filters.append(''.join(audio_labels)+f'amix=inputs={len(audio_labels)}:normalize=0:duration=longest,aresample=48000,apad,asplit={len(segments)}'+audio_splits)
    video_lead_frames=round(alignment['video_ahead_seconds']*FPS)
    video_labels,joined_audio_labels,caption_intervals=[],[],[]
    output_offset=0
    for i,segment in enumerate(segments):
        start,end=segment['start'],segment['end']
        align=(f'tpad=start_mode=clone:start={video_lead_frames},' if video_lead_frames>0
               else f'trim=start_frame={-video_lead_frames},setpts=PTS-STARTPTS,' if video_lead_frames<0 else '')
        filters.append(f'[0:v]{align}trim=start_frame={segment["start_frame"]}:end_frame={segment["end_frame"]},settb=expr=1/{FPS},setpts=N,setsar=1[v{i}]')
        samples=(segment['end_frame']-segment['start_frame'])*(48000//FPS)
        filters.append(f'[audio_input_{i}]atrim=start={start}:end={end},asetpts=N/SR/TB,apad=whole_len={samples},atrim=end_sample={samples}[a{i}]')
        video_labels.append(f'[v{i}]')
        joined_audio_labels.append(f'[a{i}]')
        for j,scene in enumerate(report['scenes']):
            next_time=report['scenes'][j+1]['t'] if j+1<len(report['scenes']) else end
            a,b=max(start,scene['t']),min(end,next_time)
            if b<=a:
                continue
            path=captions/f'{len(caption_intervals):02d}.txt'
            path.write_text(scene['caption'])
            caption_intervals.append({'name':scene['name'],'start':output_offset+a-start,'end':output_offset+b-start,
                                      'path':str(path),'text':scene['caption']})
        output_offset+=end-start
    filters.append(''.join(v+a for v,a in zip(video_labels,joined_audio_labels))+f'concat=n={len(segments)}:v=1:a=1[joined_video][joined_audio]')
    filters.append('[joined_video]fps=25,pad=1600:1064:0:0:color=0x0b141a[combined]')
    filters.append('[joined_audio]asetpts=N/SR/TB[a]')
    caption_filters=['drawbox=x=0:y=1000:w=1600:h=1:color=0x334952:t=fill']
    font=ROOT/'web/assets/interface-regular.ttf'
    for caption in caption_intervals:
        caption_filters.append(f"drawtext=fontfile={font}:textfile={caption['path']}:expansion=none:x=(w-text_w)/2:y=1022:fontsize=19:fontcolor=0xe6edf0:enable='between(t,{caption['start']:.3f},{caption['end']:.3f})'")
    filters.append('[combined]'+','.join(caption_filters)+',format=yuv420p[v]')
    script=artifact/'video-filters.txt'
    script.write_text(';'.join(filters))
    video=out/'ABYSS-FLEET-Demo.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','warning','-y','-i',report['main_video'],*audio_inputs,
        '-filter_complex_script',str(script),'-map','[v]','-map','[a]','-c:v','libx264','-preset','medium','-crf','18',
        '-c:a','aac','-b:a','128k','-ar','48000','-shortest','-movflags','+faststart',
        '-metadata','title=ABYSS FLEET 0.5.0 - real desktop multiplayer demonstration',
        '-metadata','comment=Three real human profiles. Original game AudioContext. Full ten-second final reveal. Effects at normal speed. Calibration and repeated accumulation omitted.',
        '-threads','4',str(video)],check=True)
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'format=duration,size:stream=codec_name,width,height,r_frame_rate,nb_frames,duration,sample_rate','-of','json',str(video)],text=True))
    stream=next(s for s in info['streams'] if s['codec_name']=='h264')
    assert int(stream['nb_frames'])==total_frames
    assert abs(float(stream['duration'])-total_frames/FPS)<.001
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(video),'-f','null','-'],check=True)
    levels=subprocess.run(['ffmpeg','-hide_banner','-i',str(video),'-vn','-af','volumedetect','-f','null','-'],text=True,capture_output=True,check=True)
    (artifact/'audio-volume.log').write_text(levels.stderr)
    volume={name:float(value) for name,value in re.findall(r'(mean_volume|max_volume): (-?[\d.]+) dB',levels.stderr)}
    assert -80<volume['max_volume']<=-1, 'Export audio must be audible and retain peak headroom'
    samples=[s['scene'] for s in report['metrics']['effect_samples'] if s['scene']]
    summary={'version':report['version'],'preview_only':arguments.preview,'recording_assertions':len(report['assertions']),
        'javascript_errors':report['errors'],'player_count':len(report['players']),
        'video_seconds':float(info['format']['duration']),'video_bytes':int(info['format']['size']),
        'video_sha256':hashlib.sha256(video.read_bytes()).hexdigest(),'complete_h264_decode':'passed',
        'gameplay_dimensions':[1600,1000],'export_dimensions':[1600,1064],'desktop_only':True,
        'effects_playback_speed':1,'audio_source':'Actual game AudioContext output with original music and combat effects',
        'audio_edit_gain_db':0,'audio_volume_db':volume,'video_clock_alignment':alignment,
        'audio_captures':capture_metadata,
        'audio_resampling':'Decode each input at its declared container rate, then resample to 48000 Hz AAC. No sample-rate reinterpretation or tempo change.',
        'reload_in_export':False,'reload_verified_in_report':True,
        'common_edit_timeline':{'fps':FPS,'frames':total_frames,'seconds':total_frames/FPS,'joint_av_concat':True},
        'final_review':{'continuous_seconds':10,'retained_segment':final_segment,'proof':review_proof},
        'captions_outside_game_frame':True,'server_binary_sha256':report['metrics']['binary_sha256'],
        'embedded_assets_sha256':report['metrics'].get('embedded_assets_sha256'),
        'sampled_fps':{'min':min(s['fps'] for s in samples),'median':statistics.median(s['fps'] for s in samples),'max':max(s['fps'] for s in samples)},
        'rating_before_reload':report['metrics']['rating_before_reload'],
        'rating_after_reload':report['metrics']['rating_after_reload'],'notes':report['notes']}
    (artifact/'mp4-info.json').write_text(json.dumps(info,indent=2))
    (artifact/'edited-caption-timeline.json').write_text(json.dumps(caption_intervals,ensure_ascii=False,indent=2))
    (artifact/'validation-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    print(json.dumps(info,indent=2))


if __name__=='__main__':
    main()

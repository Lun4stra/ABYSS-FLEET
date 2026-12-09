ABYSS FLEET 0.6.0 - original sound design, 17 local Ogg/Vorbis files

All files in this directory are original material created for this game.
There are no third-party recordings, downloaded samples, reused melodies or
external audio services. The same project license applies to these assets.

The reproducible source is scripts/generate_audio.py. It uses seeded noise,
damped resonators and explicitly written original scores.
Python, NumPy, SciPy and ffmpeg are required only to regenerate the files.
The Windows/Android game plays the rendered local Ogg/Vorbis files directly.

music.ogg - 73.85-second original warm string / felt-pluck score, looped.
            The existing menu file is preserved byte for byte in 0.6.0.
music_preparation.ogg - Dockyard lights: 64 seconds, 60 BPM, 16 bars in 4/4;
                        calm rising felt phrases with a lower answering voice.
music_ffa.ogg - Open water: 80 seconds, 72 BPM, 24 bars in 4/4; soft low
                pulses, a descending motif, sparse bridge and varied return.
music_teams.ogg - One bearing: 72 seconds, quarter-note 60 BPM, 24 bars in
                  6/8; two panned felt voices exchange and then join motifs.
ocean.ogg - 48-second original gentle surf and deep water ambience, looped.
air.ogg - looped propeller and air-pressure layer; the mixer controls the
          flight's duration, stereo movement and fade-in/fade-out.
torpedo.ogg - looped submerged propeller, cavitation and bubbles; its duration
              and stereo motion follow the travelling torpedo across the row.
hit.ogg - short metallic hull strike with damped steel resonances.
miss.ogg - airy water splash with a soft bubble entry, without a steel ring.
Other files are soft one-shot UI, combat, sonar and victory cues.

The original synthesizer's sharp alert tones are not used. All one-shot files
have rounded attacks and quiet tails. The runtime has separate master,
effects, ambience and music controls; smooth scene transitions; background
attenuation during strong impacts; voice limits; a low-cut/high-cut filter,
gentle compressor and final smooth output ceiling.

web/audio.js exposes window.AbyssAudio. Preferences are saved on this device.
Ocean defaults to 5%. Settings schema 2 upgrades an older saved ocean setting
once to 5%, preserving master/effects/music/mute. Later manual ocean changes
survive reload. The source has no additional hidden volume multiplier.
Audio starts after the first user gesture. Muting or hiding the game fades
and suspends its AudioContext. Retired music and old effect tails are stopped
before suspension; one music source and the ocean remain, without stacking
sources on resume. The selected scene is remembered even while muted.

setScene(scene, format) selects menu/results, preparation (lobby/deployment),
battle/free_for_all or battle/teams. Music changes with a 2.5-second crossfade;
repeating the same scene does not restart or reschedule a track. A rapid third
selection fades obsolete quiet tails over 120 ms while the dominant outgoing
track completes the normal crossfade. Windows and tabs do not select music.
All themes use the existing shared music slider and effects ducking.

playImpact(hit, metadata) handles one audible contact per affected cell,
including bomb clusters, nuclear waves, mines and torpedoes. It bypasses the
ordinary UI/single-effect cooldown and rejects duplicate event/cell pairs.
Closely grouped contacts have at most 52 ms of onset spread and restrained
individual gain. The 40-voice budget accommodates a 25-cell nuclear wave.
The base nuclear explosion remains one separate sound per attack.

ui_hover and ui_leave use quiet, differently pitched variants of click.ogg.
Their individual rate limits are 85 and 110 ms. Click has an 85 ms limit to
avoid duplicate delegated/inline feedback. A leave cue within 140 ms after a
click is suppressed. Hover never unlocks or resumes the background audio.

Validation: scripts/test_audio.py runs the real mixer in Chromium and records
its actual output, including a deliberately dense all-sliders-maximum mix.
Asset metadata and SHA-256 values are in manifest.json.
tests/audio_music_v060.py verifies the four themes, original asset hashes,
decoding, headroom, loop joins and actual Chromium audio lifecycle/crossfades.
It captures the real mixer output; objective checks do not replace listening
on the user's speakers/headphones. See docs/AUDIO-RU.md for scope and controls.

To regenerate only the three new arrangements, leaving all older files intact:
python3 scripts/generate_audio.py --only music_preparation music_ffa music_teams

#!/bin/bash
# Hero video: crop square around tooth, lift grey studio backdrop to white, seamless loop via short crossfade.
SRC=${SRC:-IMG_6992-enhanced-_problembo_com_.mp4}
OUT=${1:-public/video/hero-tooth.mp4}
CRF=${2:-26}
SZ=${3:-960}
S=0.9583; E=6.75; X=0.6          # loop segment (poses nearly match) and crossfade length
L=$(python3 -c "print(round($E-$S,4))")
M=$(python3 -c "print(round($E-$S-$X,4))")
ffmpeg -v error -y -ss $S -to $E -i $SRC -filter_complex "
[0:v]setpts=PTS-STARTPTS,fps=24,crop=1080:1080:417:0,scale=${SZ}:${SZ}:flags=lanczos:in_color_matrix=bt601:out_color_matrix=bt601,
curves=all='0/0 0.55/0.57 0.85/1 1/1',format=yuv420p,lutyuv=y='if(gte(val,232),235,val)':u='if(between(val,126,130),128,val)':v='if(between(val,126,130),128,val)',split=3[a][b][c];
[a]trim=start=0:end=$X,setpts=PTS-STARTPTS[head];
[b]trim=start=$M:end=$L,setpts=PTS-STARTPTS[tail];
[c]trim=start=$X:end=$M,setpts=PTS-STARTPTS[mid];
[tail][head]xfade=transition=fade:duration=$X:offset=0[xf];
[xf][mid]concat=n=2:v=1:a=0[out]" -map "[out]" -an \
 -c:v libx264 -preset slow -crf $CRF -pix_fmt yuv420p -profile:v high -colorspace smpte170m -color_primaries bt709 -color_trc iec61966-2-1 -movflags +faststart $OUT
ls -la $OUT
ffprobe -v error -show_entries stream=width,height,r_frame_rate,nb_frames,duration -of default=nw=1 $OUT

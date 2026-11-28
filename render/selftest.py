"""Dev check of the speaker glide filter graph for every full/left/right pair on the render container's ffmpeg (4.4).
Run (no network, read-only):  docker run --rm --network none --read-only --cap-drop ALL -v "$PWD/render/selftest.py:/t.py:ro" --entrypoint python3 clipcut-render:local /t.py
Keep this fragment in sync with render_scene() in worker.py; every line must print OK."""
import subprocess,sys
W,H,fps,L,RAD,bg=1280,720,30,1.5,18,"0xf4f4ef"
def test(a0,b0,a1,b1):
    T=0.7;P=f"clip(t/{T},0,1)";EZ=f"{P}*{P}*(3-2*{P})"
    A=f"({a0}+({a1}-{a0})*{EZ})";B=f"({b0}+({b1}-{b0})*{EZ})"
    needL=a1>0 or a0>0; needR=b1<1 or b0<1
    fc=[f"testsrc=s={W}x{H}:r={fps}:d={L}[sv]",f"color=c={bg}:s={W}x{H}:r={fps}:d={L}[bgv]",
        f"[bgv][sv]overlay=x='(({A})+({B}))/2*{W}-0.5*{W}':y=0:eof_action=pass[b0]"];cur="b0"
    if needL: fc+= [f"color=c={bg}:s={W}x{H}:r={fps}:d={L}[pl]",f"[{cur}][pl]overlay=x='({A})*{W}-{W}':y=0:eof_action=pass[b1p]"];cur="b1p"
    if needR: fc+= [f"color=c={bg}:s={W}x{H}:r={fps}:d={L}[pr]",f"[{cur}][pr]overlay=x='({B})*{W}':y=0:eof_action=pass[b2p]"];cur="b2p"
    fc.append(f"color=c={bg}:s={RAD}x{RAD}:r={fps}:d={L},format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(gt(hypot(X,Y-{RAD}),{RAD}),255,0)',split=4[c1][c2][c3][c4]")
    fc.append("[c2]vflip[cbr];[c3]hflip[ctl];[c4]hflip,vflip[cbl]")
    if needR:
        fc+= [f"[{cur}][c1]overlay=x='({B})*{W}-{RAD}':y=0:enable='lt({B},0.995)':eof_action=pass[k1]",f"[k1][cbr]overlay=x='({B})*{W}-{RAD}':y={H-RAD}:enable='lt({B},0.995)':eof_action=pass[k2]"];cur="k2"
    else: fc.append("[c1]nullsink;[cbr]nullsink")
    if needL:
        fc+= [f"[{cur}][ctl]overlay=x='({A})*{W}':y=0:enable='gt({A},0.005)':eof_action=pass[k3]",f"[k3][cbl]overlay=x='({A})*{W}':y={H-RAD}:enable='gt({A},0.005)':eof_action=pass[k4]"];cur="k4"
    else: fc.append("[ctl]nullsink;[cbl]nullsink")
    fc.append(f"[{cur}]null[o]")
    r=subprocess.run(["ffmpeg","-v","error","-filter_complex",";".join(fc),"-map","[o]","-f","null","-"],capture_output=True,text=True)
    print((a0,b0,a1,b1),"OK" if r.returncode==0 else r.stderr[-300:])
test(0,1,0,.45); test(0,.45,0,1); test(0,1,.55,1); test(.55,1,0,1); test(0,.45,.55,1); test(.55,1,0,.45); test(0,1,0,1)
